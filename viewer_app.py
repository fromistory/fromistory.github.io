"""
================================================================================
           TWITTER POST & REMOTE MEDIA VIEWER (WITH INFINITE SCROLL)
================================================================================

DESCRIPTION:
    A local Streamlit web interface designed to browse posts from a SQLite
    database (posts.db). It streams remote media (images and highest-bitrate MP4s)
    directly from Twitter CDN servers on-demand, or falls back to local disk
    storage for deleted authors.

FEATURES:
    1. Independent Filtering Modes:
       - Single Author Mode: Pick any author in the DB to view all their posts.
       - Media Threshold Mode: Set an integer threshold X to find all authors
         who have strictly FEWER than X posts containing media (< X).
       - Status Filtering: Filter authors by download, deleted, and ignored flags.

    2. Infinite Scroll (Auto-Loading):
       - Uses a browser-native IntersectionObserver via an invisible JS bridge.
       - As you scroll down, it automatically fetches and mounts the next batch.

    3. Local & Remote Media Rendering:
       - Supports loading media from disk for deleted authors (matching download_media.py).
       - Selects highest-bitrate MP4 video or original image from Twitter CDN.

HOW TO RUN:
    $ streamlit run viewer_app.py
================================================================================
"""

import glob
import json
import os
import sqlite3
import streamlit as st
import streamlit.components.v1 as components
import scripts.twitter.twitter_utils as utils

# --- APP CONFIGURATION ---
st.set_page_config(page_title="Twitter Media Viewer", layout="wide")

DB_PATH = "json/parsed/posts.db"
DEFAULT_BATCH_SIZE = 5  # Number of authors to load per scroll
POST_BATCH_SIZE = 10  # Number of posts to load per scroll


# --- DATABASE CONNECTION ---
@st.cache_resource
def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


conn = get_connection()


# --- AUTHOR METADATA & STATUS ---
@st.cache_data(ttl=60)
def get_author_status_map() -> dict:
    """Loads author data and normalizes 'Download', 'Deleted', and 'Ignored' flags.

    Rule: If empty/missing -> {download: True, deleted: False, ignored: False}.
    """
    try:
        raw_dict = utils.get_authors_dict() or {}
    except Exception as e:
        st.sidebar.error(f"Failed to load authors dict: {e}")
        raw_dict = {}

    status_map = {}
    for author, data in raw_dict.items():
        if not isinstance(data, dict):
            continue

        # Extract values case-insensitively
        d_val = str(data.get("Download", data.get("download", ""))).strip().lower()
        del_val = str(data.get("Deleted", data.get("deleted", ""))).strip().lower()
        ign_val = str(data.get("Ignored", data.get("ignored", ""))).strip().lower()

        # Check conditions
        # download: default True; False only if explicitly 'n', 'no', 'false'
        download = False if d_val in ["n", "no", "false", "0"] else True
        # deleted: default False; True if explicitly 'y', 'yes', 'true'
        deleted = True if del_val in ["y", "yes", "true", "1"] else False
        # ignored: default False; True if explicitly 'y', 'yes', 'true'
        ignored = True if ign_val in ["y", "yes", "true", "1"] else False

        status_map[author] = {
            "download": download,
            "deleted": deleted,
            "ignored": ignored,
            "name": data.get("Name", data.get("name", author)),
        }
    return status_map


def get_author_info(author: str, status_map: dict) -> dict:
    """Returns normalized author status, falling back to defaults if not in dictionary."""
    return status_map.get(
        author,
        {
            "download": True,
            "deleted": False,
            "ignored": False,
            "name": author,
        },
    )


# --- LOCAL MEDIA RESOLVER ---
def resolve_local_media_path(
    author: str, post_id: str | int, index: int, event_date: str | None = None
) -> str | None:
    """Finds media on disk saved by download_media.py matching:

    media/events/{event_date}/{author}-{post_id}-{index}.{ext}
    """
    # 1. Check known event_date directory
    if event_date:
        matches = glob.glob(
            f"media/events/{event_date}/{author}-{post_id}-{index}.*"
        )
        if matches and os.path.exists(matches[0]):
            return matches[0]

    # 2. Search any event directory under media/events/
    matches = glob.glob(f"media/events/*/{author}-{post_id}-{index}.*")
    if matches and os.path.exists(matches[0]):
        return matches[0]

    # 3. Fallback search anywhere in media/
    matches = glob.glob(f"media/**/{author}-{post_id}-{index}.*", recursive=True)
    if matches and os.path.exists(matches[0]):
        return matches[0]

    return None


# --- JS INFINITE SCROLL TRIGGER ---
def inject_infinite_scroll_trigger():
    """Injects an IntersectionObserver that clicks the loading trigger button

    automatically when the user scrolls near the bottom of the page.
    """
    js_code = """
    <script>
    (function() {
        function setupObserver() {
            try {
                const parentDoc = window.parent.document;
                const buttons = Array.from(parentDoc.querySelectorAll('button'));
                const targetBtn = buttons.find(b => b.innerText.includes("Loading more..."));

                if (targetBtn) {
                    const observer = new IntersectionObserver((entries) => {
                        entries.forEach(entry => {
                            if (entry.isIntersecting) {
                                targetBtn.click();
                                observer.disconnect();
                            }
                        });
                    }, {
                        root: null,
                        rootMargin: "200px",
                        threshold: 0.1
                    });

                    observer.observe(targetBtn);
                }
            } catch (err) {
                console.debug("Infinite scroll observer waiting...", err);
            }
        }
        setTimeout(setupObserver, 250);
    })();
    </script>
    """
    components.html(js_code, height=0, width=0)


# --- HELPER FUNCTIONS ---
def get_best_video_url(video_info: dict | None) -> str | None:
    """Extract the MP4 video URL with the highest bitrate from Twitter video_info."""
    if not video_info:
        return None
    best_url = None
    largest_bitrate = -1
    for variant in video_info.get("variants", []):
        if variant.get("content_type") == "video/mp4":
            bitrate = int(variant.get("bitrate", 0))
            if bitrate > largest_bitrate:
                largest_bitrate = bitrate
                best_url = variant.get("url")
    return best_url


def render_post_card(
    post: sqlite3.Row, is_deleted: bool = False, load_from_disk: bool = False
):
    """Renders an individual tweet card and mounts media either locally or from remote."""
    with st.container(border=True):
        badge_html = ""
        if is_deleted:
            badge_html += " <span style='background-color:#ff4b4b;color:white;padding:2px 6px;border-radius:4px;font-size:11px;'>DELETED</span>"

        st.markdown(
            f"**@{post['author']}**{badge_html} · <span style='color:gray;'>{post['date']}</span> "
            f"· ID: `{post['post_id']}`",
            unsafe_allow_html=True,
        )
        st.write(post["full_text"])

        # Display images/videos if present
        if post["has_media"] and post["media_json"]:
            try:
                media_list = json.loads(post["media_json"])
            except json.JSONDecodeError:
                media_list = []

            if media_list:
                cols = st.columns(min(len(media_list), 2))
                event_date = (
                    post["event_date"] if "event_date" in post.keys() else None
                )

                for i, media_data in enumerate(media_list):
                    col = cols[i % 2]
                    m_type = media_data.get("type", "")

                    # Check for local media on disk if author is deleted and option enabled
                    local_path = None
                    if is_deleted and load_from_disk:
                        local_path = resolve_local_media_path(
                            author=post["author"],
                            post_id=post["post_id"],
                            index=i,
                            event_date=event_date,
                        )

                    if local_path and os.path.exists(local_path):
                        ext = os.path.splitext(local_path)[1].lower()
                        if ext in [".mp4", ".mov", ".mkv", ".webm"] or m_type in [
                            "video",
                            "animated_gif",
                        ]:
                            col.video(local_path)
                        else:
                            col.image(local_path, use_container_width=True)
                        col.caption(f"📁 Local: `{os.path.basename(local_path)}`")
                    else:
                        # Fallback to streaming from Twitter CDN
                        video_url = get_best_video_url(
                            media_data.get("video_info")
                        )
                        if m_type in ["video", "animated_gif"] and video_url:
                            col.video(video_url)
                        else:
                            img_url = media_data.get("media_url_https")
                            if img_url:
                                col.image(img_url, use_container_width=True)


# --- DATABASE QUERIES ---
@st.cache_data(ttl=60)
def get_all_authors() -> list[str]:
    """Fetch every unique author from the DB."""
    cursor = conn.execute("""
        SELECT DISTINCT author 
        FROM posts 
        WHERE author IS NOT NULL AND author != '' 
        ORDER BY author COLLATE NOCASE ASC
    """)
    return [row["author"] for row in cursor.fetchall()]


@st.cache_data(ttl=60)
def get_authors_by_media_threshold(threshold: int) -> list[str]:
    """Fetch authors who have strictly fewer than `threshold` posts with media."""
    query = """
        SELECT author, 
               SUM(CASE WHEN has_media = 1 THEN 1 ELSE 0 END) AS media_posts
        FROM posts
        WHERE author IS NOT NULL AND author != ''
        GROUP BY author
        HAVING media_posts < ?
        ORDER BY author COLLATE NOCASE ASC
    """
    cursor = conn.execute(query, (threshold,))
    return [row["author"] for row in cursor.fetchall()]


def get_posts_for_author(author: str) -> list[sqlite3.Row]:
    """Fetch all posts for a given author ordered chronologically."""
    cursor = conn.execute(
        "SELECT * FROM posts WHERE author = ? ORDER BY date ASC", (author,)
    )
    return cursor.fetchall()


# --- SIDEBAR & FILTER LOGIC ---
st.sidebar.title("Navigation & Filters")

filter_mode = st.sidebar.radio(
    "Choose Mode:",
    options=["Single Author", "Media Threshold (< X Media)"],
    index=0,
)

status_map = get_author_status_map()

# Author Status Filters
with st.sidebar.expander("Author Status Filters", expanded=True):
    filter_deleted = st.selectbox(
        "Deleted Status:",
        options=["All", "Deleted Only (y)", "Active Only (not y)"],
        index=0,
    )
    filter_download = st.selectbox(
        "Download Status:",
        options=["All", "Download: True (not n)", "Download: False (n)"],
        index=0,
    )
    filter_ignored = st.selectbox(
        "Ignored Status:",
        options=["All", "Ignored Only (y)", "Not Ignored (not y)"],
        index=0,
    )

    load_from_disk_option = st.checkbox(
        "Load media from disk for deleted authors",
        value=True,
        help="Searches media/events/ directory for downloaded assets when author is marked as Deleted.",
    )


def apply_author_filters(author_list: list[str]) -> list[str]:
    """Filters a list of author names according to the selected sidebar options."""
    filtered = []
    for author in author_list:
        info = get_author_info(author, status_map)

        if filter_deleted == "Deleted Only (y)" and not info["deleted"]:
            continue
        if filter_deleted == "Active Only (not y)" and info["deleted"]:
            continue

        if filter_download == "Download: True (not n)" and not info["download"]:
            continue
        if filter_download == "Download: False (n)" and info["download"]:
            continue

        if filter_ignored == "Ignored Only (y)" and not info["ignored"]:
            continue
        if filter_ignored == "Not Ignored (not y)" and info["ignored"]:
            continue

        filtered.append(author)
    return filtered


# Manage state resets when mode changes
if "last_filter_mode" not in st.session_state:
    st.session_state.last_filter_mode = filter_mode
if st.session_state.last_filter_mode != filter_mode:
    st.session_state.author_limit = DEFAULT_BATCH_SIZE
    st.session_state.post_limit = POST_BATCH_SIZE
    st.session_state.last_filter_mode = filter_mode

if "author_limit" not in st.session_state:
    st.session_state.author_limit = DEFAULT_BATCH_SIZE
if "post_limit" not in st.session_state:
    st.session_state.post_limit = POST_BATCH_SIZE


# --- MODE 1: SINGLE AUTHOR ---
if filter_mode == "Single Author":
    raw_authors = get_all_authors()
    all_authors = apply_author_filters(raw_authors)

    if all_authors:
        selected_author = st.sidebar.selectbox("Select Author:", all_authors)

        # Reset post limit when changing author
        if st.session_state.get("current_author") != selected_author:
            st.session_state.post_limit = POST_BATCH_SIZE
            st.session_state.current_author = selected_author

        author_meta = get_author_info(selected_author, status_map)
        is_del = author_meta["deleted"]

        title_suffix = " (DELETED)" if is_del else ""
        st.title(f"👤 @{selected_author.upper()}{title_suffix}")

        st.caption(
            f"Flags: `download={author_meta['download']}` | "
            f"`deleted={author_meta['deleted']}` | "
            f"`ignored={author_meta['ignored']}`"
        )

        posts = get_posts_for_author(selected_author)
        total_posts = len(posts)

        st.caption(
            f"Showing {min(st.session_state.post_limit, total_posts)} of {total_posts} posts"
        )

        visible_posts = posts[: st.session_state.post_limit]
        for post in visible_posts:
            render_post_card(
                post, is_deleted=is_del, load_from_disk=load_from_disk_option
            )

        if st.session_state.post_limit < total_posts:
            if st.button(
                "⏳ Loading more...",
                key="load_more_posts_btn",
                use_container_width=True,
            ):
                st.session_state.post_limit += POST_BATCH_SIZE
                st.rerun()

            inject_infinite_scroll_trigger()
    else:
        st.warning("No authors match the selected filters.")


# --- MODE 2: MEDIA THRESHOLD ---
elif filter_mode == "Media Threshold (< X Media)":
    threshold = st.sidebar.number_input(
        "Max Media Posts Threshold (X):",
        min_value=1,
        max_value=1000,
        value=5,
        step=1,
        help="Finds all authors with strictly less than X posts with media.",
    )

    if st.session_state.get("current_threshold") != threshold:
        st.session_state.author_limit = DEFAULT_BATCH_SIZE
        st.session_state.current_threshold = threshold

    raw_matching_authors = get_authors_by_media_threshold(threshold)
    matching_authors = apply_author_filters(raw_matching_authors)
    total_matching = len(matching_authors)

    st.sidebar.info(f"Found **{total_matching}** qualifying authors.")
    st.title("Feed (Grouped by Author)")

    if not matching_authors:
        st.info("No authors match this threshold and filter criteria.")
    else:
        visible_authors = matching_authors[: st.session_state.author_limit]

        for author_name in visible_authors:
            author_meta = get_author_info(author_name, status_map)
            is_del = author_meta["deleted"]

            header_text = f"👤 {author_name.upper()}"
            if is_del:
                header_text += " [DELETED]"

            st.header(header_text)
            posts = get_posts_for_author(author_name)

            for post in posts:
                render_post_card(
                    post,
                    is_deleted=is_del,
                    load_from_disk=load_from_disk_option,
                )

            st.divider()

        if st.session_state.author_limit < total_matching:
            if st.button(
                "⏳ Loading more...",
                key="load_more_authors_btn",
                use_container_width=True,
            ):
                st.session_state.author_limit += DEFAULT_BATCH_SIZE
                st.rerun()

            inject_infinite_scroll_trigger()
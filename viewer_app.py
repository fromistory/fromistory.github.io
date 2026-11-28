"""
================================================================================
           TWITTER POST & REMOTE MEDIA VIEWER (WITH INFINITE SCROLL)
================================================================================

DESCRIPTION:
    A local Streamlit web interface designed to browse posts from a SQLite
    database (posts.db). It streams remote media (images and highest-bitrate MP4s)
    directly from Twitter CDN servers on-demand.

FEATURES:
    1. Independent Filtering Modes:
       - Single Author Mode: Pick any author in the DB to view all their posts.
         (The media count threshold is completely bypassed).
       - Media Threshold Mode: Set an integer threshold X to find all authors
         who have strictly FEWER than X posts containing media (< X). Displays
         all qualifying authors and their full tweet streams grouped by author.

    2. Infinite Scroll (Auto-Loading):
       - Uses a browser-native IntersectionObserver via an invisible JS bridge.
       - As you scroll down, it automatically fetches and mounts the next batch
         (200px before the bottom) without requiring any button clicks.
       - Prevents browser lag and network throttling by not fetching all media
         at once.

    3. Remote Media Streaming:
       - Automatically parses media JSON structures.
       - Selects the best MP4 video variant by bitrate.
       - Streams images directly via HTTPS without saving them locally.

PREREQUISITES:
    pip install streamlit pandas

HOW TO RUN:
    $ streamlit run viewer_app.py
================================================================================
"""

import json
import sqlite3
import streamlit as st
import streamlit.components.v1 as components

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
                // Look for the sentinel button by its text label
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
                        rootMargin: "200px",  // Triggers 200px before hitting the bottom
                        threshold: 0.1
                    });

                    observer.observe(targetBtn);
                }
            } catch (err) {
                console.debug("Infinite scroll observer waiting...", err);
            }
        }
        // Small delay to ensure Streamlit finishes DOM rendering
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


def render_post_card(post: sqlite3.Row):
    """Renders an individual tweet card and lazily mounts its remote media."""
    with st.container(border=True):
        st.markdown(
            f"**@{post['author']}** · <span style='color:gray;'>{post['date']}</span> "
            f"· ID: `{post['post_id']}`",
            unsafe_allow_html=True,
        )
        st.write(post["full_text"])

        # Stream remote images/videos if present
        if post["has_media"] and post["media_json"]:
            try:
                media_list = json.loads(post["media_json"])
            except json.JSONDecodeError:
                media_list = []

            if media_list:
                cols = st.columns(min(len(media_list), 2))
                for i, media_data in enumerate(media_list):
                    col = cols[i % 2]
                    m_type = media_data.get("type", "")
                    video_url = get_best_video_url(media_data.get("video_info"))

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

# Manage state resets when mode changes
if "last_filter_mode" not in st.session_state:
    st.session_state.last_filter_mode = filter_mode
if st.session_state.last_filter_mode != filter_mode:
    st.session_state.author_limit = DEFAULT_BATCH_SIZE
    st.session_state.post_limit = POST_BATCH_SIZE
    st.session_state.last_filter_mode = filter_mode

# Initialize batch limits in session_state
if "author_limit" not in st.session_state:
    st.session_state.author_limit = DEFAULT_BATCH_SIZE
if "post_limit" not in st.session_state:
    st.session_state.post_limit = POST_BATCH_SIZE


# --- MODE 1: SINGLE AUTHOR ---
if filter_mode == "Single Author":
    all_authors = get_all_authors()

    if all_authors:
        selected_author = st.sidebar.selectbox("Select Author:", all_authors)

        # Reset post limit when changing author
        if st.session_state.get("current_author") != selected_author:
            st.session_state.post_limit = POST_BATCH_SIZE
            st.session_state.current_author = selected_author

        st.title(f"👤 @{selected_author.upper()}")
        posts = get_posts_for_author(selected_author)
        total_posts = len(posts)

        st.caption(
            f"Showing {min(st.session_state.post_limit, total_posts)} of {total_posts} posts"
        )

        # Render posts up to the post_limit
        visible_posts = posts[: st.session_state.post_limit]
        for post in visible_posts:
            render_post_card(post)

        # Infinite Scroll Trigger
        if st.session_state.post_limit < total_posts:
            # Fallback button (also targeted by the JS IntersectionObserver)
            if st.button(
                "⏳ Loading more...",
                key="load_more_posts_btn",
                use_container_width=True,
            ):
                st.session_state.post_limit += POST_BATCH_SIZE
                st.rerun()

            inject_infinite_scroll_trigger()
    else:
        st.warning("No authors found in the database.")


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

    # Reset author limit when threshold changes
    if st.session_state.get("current_threshold") != threshold:
        st.session_state.author_limit = DEFAULT_BATCH_SIZE
        st.session_state.current_threshold = threshold

    matching_authors = get_authors_by_media_threshold(threshold)
    total_matching = len(matching_authors)

    st.sidebar.info(f"Found **{total_matching}** qualifying authors.")
    st.title("Feed (Grouped by Author)")

    if not matching_authors:
        st.info("No authors match this threshold.")
    else:
        # Render authors up to author_limit
        visible_authors = matching_authors[: st.session_state.author_limit]

        for author_name in visible_authors:
            st.header(f"👤 {author_name.upper()}")
            posts = get_posts_for_author(author_name)

            for post in posts:
                render_post_card(post)

            st.divider()

        # Infinite Scroll Trigger
        if st.session_state.author_limit < total_matching:
            # Fallback button (also targeted by the JS IntersectionObserver)
            if st.button(
                "⏳ Loading more...",
                key="load_more_authors_btn",
                use_container_width=True,
            ):
                st.session_state.author_limit += DEFAULT_BATCH_SIZE
                st.rerun()

            inject_infinite_scroll_trigger()
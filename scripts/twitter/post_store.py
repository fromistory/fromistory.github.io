import json
import sqlite3
from pathlib import Path
from typing import Callable, Iterator
from pydantic import ValidationError

from scripts.twitter.post2 import Post2, PostType


def is_tweet(data: dict) -> bool:
    content = data.get("content", {})
    if content.get("__typename") != "TimelineTimelineItem":
        return False
    return bool(content.get("itemContent", {}).get("tweet_results"))


class PostStore:
    def __init__(
        self,
        db_path: str | Path = "json/parsed/posts.db",
        catbox_path: str | Path | None = "catbox.json",
    ):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

        # Catbox archive reference for hydrating URLs
        self.catbox_path = Path(catbox_path) if catbox_path else None
        self._catbox_cache: dict[str, dict] | None = None

    def __enter__(self) -> "PostStore":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        self.conn.close()

    def _init_schema(self) -> None:
        self.conn.execute("PRAGMA journal_mode=WAL;")

        # 1. Base table definition with author flags included
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS posts (
                post_id        TEXT PRIMARY KEY,
                post_type      INTEGER,
                author         TEXT,
                author_deleted INTEGER DEFAULT 0,
                author_private INTEGER DEFAULT 0,
                author_ignored INTEGER DEFAULT 0,
                date           TEXT NOT NULL,
                event_date     TEXT,
                full_text      TEXT NOT NULL,
                replies        INTEGER,
                reply_to       TEXT,
                has_media      INTEGER NOT NULL,
                media_json     TEXT NOT NULL,
                urls_json      TEXT NOT NULL
            )
        """)

        # 3. Indexes
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_posts_event_date ON posts(event_date)"
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_posts_author ON posts(author)"
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_posts_date ON posts(date)"
        )
        self.conn.commit()


    # -----------------------------------------------------------------------
    # Catbox Hydration Helpers
    # -----------------------------------------------------------------------

    def get_catbox_archive(self, force_reload: bool = False) -> dict[str, dict]:
        """Loads and caches the catbox mapping dictionary from disk."""
        if self._catbox_cache is not None and not force_reload:
            return self._catbox_cache

        if not self.catbox_path or not self.catbox_path.exists():
            self._catbox_cache = {}
            return self._catbox_cache

        try:
            with open(self.catbox_path, "r", encoding="utf-8") as f:
                raw_data = json.load(f)

            normalized = {}
            for media_id, val in raw_data.items():
                if isinstance(val, str):
                    normalized[media_id] = {"online_url": val, "small_url": None}
                elif isinstance(val, dict):
                    normalized[media_id] = {
                        "online_url": val.get("online_url") or val.get("url"),
                        "small_url": val.get("small_url"),
                    }
            self._catbox_cache = normalized
        except Exception:
            self._catbox_cache = {}

        return self._catbox_cache

    def _hydrate_post_media(self, post: Post2) -> Post2:
        """Injects online_url and small_url into MediaItem instances if available."""
        archive = self.get_catbox_archive()
        if not archive:
            return post

        use_online = post.author_deleted or post.author_private

        for m in post.media:
            if not m.media_id:
                continue

            m.use_online = use_online
            if entry := archive.get(m.media_id):
                m.use_online = True

                if not m.online_url:
                    m.online_url = entry.get("online_url")
                if not m.small_url:
                    m.small_url = entry.get("small_url")

        return post

    def sync_catbox_urls(
        self, catbox_source: str = 'catbox.json'
    ) -> int:
        """Permanently writes Catbox URLs into the database's media_json column.

        Returns the number of rows updated in SQLite.
        """
        if isinstance(catbox_source, dict):
            archive = catbox_source
        elif catbox_source:
            self.catbox_path = Path(catbox_source)
            archive = self.get_catbox_archive(force_reload=True)
        else:
            archive = self.get_catbox_archive()

        if not archive:
            print("No Catbox URLs to sync.")
            return 0

        cursor = self.conn.execute(
            "SELECT post_id, media_json FROM posts WHERE has_media = 1"
        )
        rows = cursor.fetchall()
        updates = []

        for row in rows:
            post_id = row["post_id"]
            media_list = json.loads(row["media_json"])
            changed = False

            for m in media_list:
                media_id = m.get("media_id")
                if not media_id or media_id not in archive:
                    continue

                entry = archive[media_id]
                online_url = (
                    entry.get("online_url") or entry.get("url")
                    if isinstance(entry, dict)
                    else entry
                )
                small_url = (
                    entry.get("small_url") if isinstance(entry, dict) else None
                )

                if m.get("online_url") != online_url:
                    m["online_url"] = online_url
                    changed = True
                if m.get("small_url") != small_url:
                    m["small_url"] = small_url
                    changed = True

            if changed:
                updates.append((json.dumps(media_list, ensure_ascii=False), post_id))

        if updates:
            self.conn.executemany(
                "UPDATE posts SET media_json = ? WHERE post_id = ?", updates
            )
            self.conn.commit()
            # Invalidate cached rows
            self._catbox_cache = None

        return len(updates)


    def sync_authors(self, author_dict: dict) -> int:
        """Updates author metadata (deleted, private, ignored) across all posts.

        Matches by author name (using the 'idx_posts_author' index).
        Returns the number of rows updated in SQLite.
        """
        if not author_dict:
            return 0

        updates = []
        for key, data in author_dict.items():
            # Fall back to dictionary key if 'Name' is not explicitly present
            name = data.get("Name") or data.get("name") or key
            deleted = int(data.get("Deleted") == 'y')
            private = int(data.get("Private") == 'y')
            ignored = int(data.get("Ignored") == 'y')
            print(name, deleted, private, ignored)
            updates.append((deleted, private, ignored, name))

        if not updates:
            return 0

        sql = """
            UPDATE posts 
            SET author_deleted = ?,
                author_private = ?,
                author_ignored = ?
            WHERE author = ?
        """

        before = self.conn.total_changes
        self.conn.executemany(sql, updates)
        self.conn.commit()

        return self.conn.total_changes - before


    # -----------------------------------------------------------------------
    # Saving & Ingesting
    # -----------------------------------------------------------------------

    def save_posts(self, posts: list[Post2], upsert: bool = False) -> int:
        """Save a list of Post2 objects. Returns the number of rows inserted/updated."""
        if not posts:
            return 0

        rows = [
            (
                p.post_id,
                p.post_type.value if hasattr(p.post_type, "value") else p.post_type,
                p.author,
                int(p.author_deleted),
                int(p.author_private),
                int(p.author_ignored),
                p.date.isoformat(),
                p.event_date,
                p.full_text,
                p.replies,
                p.reply_to,
                int(p.has_media()),
                json.dumps([m.model_dump() for m in p.media], ensure_ascii=False),
                json.dumps([u.model_dump() for u in p.urls], ensure_ascii=False),
            )
            for p in posts
        ]

        verb = "INSERT OR REPLACE" if upsert else "INSERT OR IGNORE"
        sql = f"""
            {verb} INTO posts (
                post_id, post_type, author,
                author_deleted, author_private, author_ignored,
                date, event_date, full_text, replies, reply_to,
                has_media, media_json, urls_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """

        before = self.conn.total_changes
        self.conn.executemany(sql, rows)
        self.conn.commit()
        return self.conn.total_changes - before

    def reset_db(self) -> None:
        """Drop and recreate the posts table (resets data AND schema)."""
        self.conn.execute("DROP TABLE IF EXISTS posts")
        self.conn.commit()
        self._init_schema()

    def ingest_raw_dirs(
        self,
        dirs: list[str | Path],
        transform_fn: Callable[[dict, str], Post2 | None],
        filter_fn: Callable[[Post2], bool] | None = None,
        upsert: bool = False,
        dry_run: bool = False,
        debug: bool = False,
    ) -> dict[str, int]:
        stats = {"files": 0, "parsed": 0, "matched": 0, "saved": 0, "errors": 0}
        seen_in_run: set[str] = set()

        for d in dirs:
            for file in sorted(Path(d).iterdir()):
                if not file.is_file() or file.suffix.lower() != ".json":
                    continue

                stats["files"] += 1
                event_date = file.name.split(".", 1)[0]
                batch: list[Post2] = []

                with file.open("r", encoding="utf-8") as f:
                    json_data = json.load(f)

                for item in json_data:
                    if not is_tweet(item):
                        continue

                    try:
                        post = transform_fn(item, event_date)
                    except (KeyError, ValueError, ValidationError) as e:
                        stats["errors"] += 1
                        if debug:
                            print(f"Skipping invalid post in {file.name}: {e}")
                        continue

                    stats["parsed"] += 1

                    if not post:
                        continue

                    if post.post_id in seen_in_run:
                        continue
                    seen_in_run.add(post.post_id)

                    if filter_fn and not filter_fn(post):
                        continue

                    stats["matched"] += 1
                    batch.append(post)

                    if debug:
                        print(post.to_dict())

                if not dry_run and batch:
                    stats["saved"] += self.save_posts(batch, upsert=upsert)

        return stats

    # -----------------------------------------------------------------------
    # Loading & Querying
    # -----------------------------------------------------------------------

    def _row_to_post(self, row: sqlite3.Row, hydrate: bool = True) -> Post2:
        post = Post2(
            post_id=row["post_id"],
            post_type=PostType(row["post_type"]),
            author=row["author"],
            author_deleted=row["author_deleted"],
            author_private=row["author_private"],
            author_ignored=row["author_ignored"],
            date=row["date"],
            event_date=row["event_date"],
            full_text=row["full_text"],
            replies=row["replies"],
            reply_to=row["reply_to"],
            media=json.loads(row["media_json"]),
            urls=json.loads(row["urls_json"]),
        )
        if hydrate:
            self._hydrate_post_media(post)
        return post

    def get_post(self, post_id: str, hydrate: bool = True) -> Post2 | None:
        row = self.conn.execute(
            "SELECT * FROM posts WHERE post_id = ?", (post_id,)
        ).fetchone()
        return self._row_to_post(row, hydrate=hydrate) if row else None

    def has_post(self, post_id: str) -> bool:
        return (
            self.conn.execute(
                "SELECT 1 FROM posts WHERE post_id = ?", (post_id,)
            ).fetchone()
            is not None
        )

    def iter_posts(
        self,
        event_date: str | None = None,
        author: str | None = None,
        only_with_media: bool = False,
        hydrate: bool = True,
    ) -> Iterator[Post2]:
        """Stream matching posts. Automatically hydrates online_url and small_url."""
        clauses: list[str] = []
        params: list = []

        if event_date is not None:
            clauses.append("event_date = ?")
            params.append(event_date)
        if author is not None:
            clauses.append("author = ?")
            params.append(author)
        if only_with_media:
            clauses.append("has_media = 1")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        cursor = self.conn.execute(
            f"SELECT * FROM posts {where_sql} ORDER BY date ASC", params
        )
        for row in cursor:
            yield self._row_to_post(row, hydrate=hydrate)

    def load_posts(
        self,
        event_date: str | None = None,
        author: str | None = None,
        only_with_media: bool = True,
        hydrate: bool = True,
    ) -> list[Post2]:
        return list(
            self.iter_posts(
                event_date=event_date,
                author=author,
                only_with_media=only_with_media,
                hydrate=hydrate,
            )
        )

    def load_posts_by_event_date(
        self,
        event_date: str | None = None,
        author: str | None = None,
        hydrate: bool = True,
        allow_deleted=False,
        allow_private=False,
    ) -> dict[str, list[Post2]]:
        grouped: dict[str, list[Post2]] = {}
        for post in self.iter_posts(author=author, hydrate=hydrate):
            if post.event_date is None:
                continue

            if event_date and post.event_date != event_date:
                continue

            if not post.is_valid_author(allow_deleted, allow_private):
                continue

            grouped.setdefault(post.event_date, []).append(post)

        return dict(
            sorted(grouped.items(), key=lambda kv: (kv[0] is None, kv[0] or ""))
        )

    def get_all_post_ids(self) -> set[str]:
        cursor = self.conn.execute("SELECT post_id FROM posts")
        return {row[0] for row in cursor}

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]

    def debug_log_stats(self, top_authors: int = 5) -> None:
        row = self.conn.execute("""
            SELECT
                COUNT(*),
                COUNT(DISTINCT author),
                SUM(CASE WHEN author IS NULL THEN 1 ELSE 0 END),
                MIN(date),
                MAX(date),
                COUNT(event_date),
                MIN(event_date),
                MAX(event_date),
                COUNT(reply_to),
                SUM(CASE WHEN has_media != 0 THEN 1 ELSE 0 END),
                COALESCE(SUM(replies), 0)
            FROM posts
        """).fetchone()

        (
            total_posts,
            unique_authors,
            missing_author,
            min_date,
            max_date,
            with_event_date,
            min_event_date,
            max_event_date,
            reply_posts,
            with_media,
            total_replies,
        ) = row

        if not total_posts:
            print("Table 'posts' stats: 0 rows (empty)")
            return

        authors_rows = self.conn.execute(
            """
            SELECT COALESCE(author, '<NULL>'), COUNT(*) AS cnt
            FROM posts
            GROUP BY author
            ORDER BY cnt DESC
            LIMIT ?
            """,
            (top_authors,),
        ).fetchall()
        top_authors_str = ", ".join(
            f"{author}: {cnt}" for author, cnt in authors_rows
        )

        print(
            f"Table 'posts' stats:\n"
            f"  Total posts:     {total_posts}\n"
            f"  Unique authors:  {unique_authors} (missing author: {missing_author})\n"
            f"  Date range:      {min_date} -> {max_date}\n"
            f"  With event_date: {with_event_date} ({with_event_date / total_posts:.1%}) [{min_event_date} -> {max_event_date}]\n"
            f"  Replies to post: {reply_posts} ({reply_posts / total_posts:.1%}), sum(replies): {total_replies}\n"
            f"  With media:      {with_media} ({with_media / total_posts:.1%})\n"
            f"  Top {top_authors} authors:  {top_authors_str}"
        )
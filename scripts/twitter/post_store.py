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
    def __init__(self, db_path: str | Path = "json/parsed/posts.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def __enter__(self) -> "PostStore":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        self.conn.close()

    def _init_schema(self) -> None:
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS posts (
                post_id    TEXT PRIMARY KEY,
                post_type  INTEGER,
                author     TEXT,
                date       TEXT NOT NULL,
                event_date TEXT,
                full_text  TEXT NOT NULL,
                replies    INTEGER,
                reply_to   TEXT,
                has_media  INTEGER NOT NULL,
                media_json TEXT NOT NULL,
                urls_json  TEXT NOT NULL
            )
        """)
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_posts_event_date ON posts(event_date)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_posts_author ON posts(author)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_posts_date ON posts(date)")
        self.conn.commit()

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
                p.post_type,
                p.author,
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
                        post_id, post_type, author, date, event_date,
                        full_text, replies, reply_to, has_media, media_json, urls_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """

        # sql = (
        #     "INSERT OR REPLACE INTO posts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        #     if upsert
        #     else "INSERT OR IGNORE INTO posts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        # )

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
        """
        Read raw JSON files from `dirs`, parse into Post2, optionally filter,
        and save directly to SQLite file-by-file.
        """
        stats = {"files": 0, "parsed": 0, "matched": 0, "saved": 0, "errors": 0}
        seen_in_run: set[str] = set()

        for d in dirs:
            for file in sorted(Path(d).iterdir()):
                if not file.is_file() or file.suffix.lower() != ".json":
                    continue

                stats["files"] += 1
                event_date = file.name.split('.', 1)[0]
                batch: list[Post2] = []

                with file.open("r", encoding="utf-8") as f:
                    json_data = json.load(f)

                for item in json_data:
                    if not is_tweet(item):
                        continue

                    try:
                        # post = Post2.from_raw_json(item, event_date=event_date)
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

    @staticmethod
    def _row_to_post(row: sqlite3.Row) -> Post2:
        return Post2(
            post_id=row["post_id"],
            post_type=PostType(row["post_type"]),
            author=row["author"],
            date=row["date"],
            event_date=row["event_date"],
            full_text=row["full_text"],
            replies=row["replies"],
            reply_to=row["reply_to"],
            media=json.loads(row["media_json"]),
            urls=json.loads(row["urls_json"]),
        )

    def get_post(self, post_id: str) -> Post2 | None:
        row = self.conn.execute(
            "SELECT * FROM posts WHERE post_id = ?", (post_id,)
        ).fetchone()
        return self._row_to_post(row) if row else None

    def has_post(self, post_id: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM posts WHERE post_id = ?", (post_id,)
        ).fetchone() is not None

    def iter_posts(
        self,
        event_date: str | None = None,
        author: str | None = None,
        only_with_media: bool = False,
    ) -> Iterator[Post2]:
        """Stream matching posts without loading everything into memory at once."""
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
            yield self._row_to_post(row)

    def load_posts(
        self,
        event_date: str | None = None,
        author: str | None = None,
        only_with_media: bool = True,
    ) -> list[Post2]:
        return list(
            self.iter_posts(
                event_date=event_date,
                author=author,
                only_with_media=only_with_media,
            )
        )

    def load_posts_by_event_date(
            self,
            event_date: str | None = None,
            author: str | None = None,
            author_dict: dict | None = None,
    ) -> dict[str, list[Post2]]:
        """Return posts grouped by `event_date` (each group ordered by `date` ASC)."""
        grouped: dict[str, list[Post2]] = {}
        for post in self.iter_posts(author=author):
            if post.event_date is None:
                continue

            if event_date and post.event_date != event_date:
                continue

            if author_dict:
                if not post.is_valid_author(author_dict):
                    continue

            grouped.setdefault(post.event_date, []).append(post)

        return dict(
            sorted(grouped.items(), key=lambda kv: (kv[0] is None, kv[0] or ""))
        )

    def get_all_post_ids(self) -> set[str]:
        """Return all post_ids currently stored in the database as a set."""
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
        top_authors_str = ", ".join(f"{author}: {cnt}" for author, cnt in authors_rows)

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
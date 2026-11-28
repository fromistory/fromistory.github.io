from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from scripts.twitter.post2 import Post2
from scripts.twitter.post_store import PostStore
import scripts.twitter.twitter_utils as utils


@dataclass
class AuthorStats:
    total_posts: int = 0
    media_posts: int = 0
    date_posts: int = 0
    fromis_posts: int = 0
    earliest: Optional[datetime] = None
    latest: Optional[datetime] = None

    def add_post(self, post: Post2) -> None:
        self.total_posts += 1
        if post.get_images() or post.get_videos():
            self.media_posts += 1
            if self.earliest is None or post.date < self.earliest:
                self.earliest = post.date
            if self.latest is None or post.date > self.latest:
                self.latest = post.date

        if post.has_date_in_text():
            self.date_posts += 1

        if 'fromis' in post.full_text.lower():
            self.fromis_posts += 1


def log_authors2(posts: list[Post2], min_media_posts: int = 1) -> None:
    ignored_authors = set(Path('invalid.txt').read_text(encoding='utf-8').split())
    auth_dict = {data['Name']: data for data in utils.get_authors()}

    stats_by_author: dict[str, AuthorStats] = defaultdict(AuthorStats)
    for post in posts:
        stats_by_author[post.author].add_post(post)

    sorted_authors = sorted(
        (
            (name, stats)
            for name, stats in stats_by_author.items()
        ),
        key=lambda item: item[1].media_posts,
        reverse=True,
    )

    rows = []
    for name, stats in sorted_authors:
        author_data = auth_dict.get(name, {})
        download = author_data.get('Download', '')
        deleted = author_data.get('Deleted', '')
        ignored = 'y' if name in ignored_authors else author_data.get('Ignored', '')

        if not author_data:
            if stats.media_posts < min_media_posts:
                continue

        row = '\t'.join([
            name,
            str(stats.total_posts),
            str(stats.media_posts),
            str(stats.date_posts),
            str(stats.fromis_posts),
            stats.earliest.strftime('%Y-%m-%d') if stats.earliest else '',
            stats.latest.strftime('%Y-%m-%d') if stats.latest else '',
            str(download),
            str(deleted),
            ignored,
        ])
        print(row)
        rows.append(row)

    Path('authors2.txt').write_text('\n'.join(rows), encoding='utf-8')


if __name__ == '__main__':
    with PostStore() as store:
        log_authors2(store.load_posts())
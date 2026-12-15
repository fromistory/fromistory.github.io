import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterator
from pydantic import ValidationError

import twitter_utils as utils
from post2 import Post2
from post_store import PostStore
from scripts.twitter import twitter_utils
from scripts.twitter.post2 import PostType

SKIP_WRITE = False
DEBUG = False
SKIP_EVENTS = False
SKIP_REPLIES = False
SKIP_TWEETS = False
SKIP_FXTWITTER = False

BASE_DIRS = ['json/events']
# BASE_DIRS = ['json-test']
REPLIES_DIR = 'json/replies'
TWEETS_DIR = 'json/tweets'


def get_posts_from_dirs(dirs: list[str | Path], post_type: PostType) -> list[Post2]:
    stats = {"files": 0, "parsed": 0, "matched": 0, "saved": 0, "errors": 0}
    seen_in_run: set[str] = set()

    posts: list[Post2] = []

    for d in dirs:
        for file in sorted(Path(d).iterdir()):
            if not file.is_file() or file.suffix.lower() != ".json":
                continue

            event_date = file.name.split('.', 1)[0]

            with file.open("r", encoding="utf-8") as f:
                json_data = json.load(f)
                # posts = Post2.from_json_list(json_data, event_date=event_date)
            # print(event_date, len(json_data))
            for item in json_data:
                try:
                    post = Post2.from_raw_json(item, post_type, event_date=event_date)
                except (KeyError, ValueError, ValidationError) as e:
                    stats["errors"] += 1
                    if DEBUG:
                        print(f"Skipping invalid post in {file.name}: {e}")
                    continue

                stats["parsed"] += 1

                if not post:
                    # print('Invalid post:')
                    # print(item)
                    continue

                if post.post_id in seen_in_run:
                    continue

                seen_in_run.add(post.post_id)

                stats["matched"] += 1
                posts.append(post)

                if DEBUG:
                    # print(post.to_json())
                    print(post.post_id)
    print(stats)
    return posts


def get_tweets() -> list[Post2]:
    posts = []
    dates = set(twitter_utils.get_events_dict().keys())

    for p in Path(TWEETS_DIR).iterdir():
        with open(p, 'r', encoding='utf-8') as f:
            json_data = json.load(f)

            for d in json_data:
                post = Post2.from_raw_json(d, PostType.TWEET)
                if post:
                    post.event_date = next((d for d in dates if d in post.full_text), None)
                    if post.event_date:
                        # pass
                        # print('Found date for post', post.post_id, post.event_date)
                        posts.append(post)
                    else:
                        print(f'Skip tweet {post.post_id}: failed to find event date {post.link}')
                        # print(post.full_text)

    return posts


def get_replies(post_map: dict[str, Post2], event_dates) -> list[Post2]:
    out_posts = []

    for path in Path(REPLIES_DIR).iterdir():
        replies = []
        root_post_id = path.name.split('.', 1)[0]
        if root_post := post_map.get(root_post_id):
            if not root_post.has_date_in_text():
                continue

            if event_date := root_post.event_date:
                with open(path, 'r', encoding='utf-8') as f:
                    json_data = json.load(f)
                    reply_posts = Post2.from_json_list(json_data, PostType.REPLY, event_date)
                    for reply in reply_posts:
                        if reply.author != root_post.author:
                            continue

                        # if there is an event date in the text, then this is the new event date for all following replies
                        for date in event_dates:
                            if reply.has_text(date):
                                event_date = date
                                break

                        reply.event_date = event_date

                        # if not reply.has_media():
                        #     continue

                        if reply.author == root_post.author:
                            out_posts.append(reply)
                            replies.append(reply)

                        # else:
                        #     print(f'Skip reply {reply.link}, wrong author {reply.author} {root_post.author}')
                    # posts += reply_posts
            else:
                print('Failed to find event date for root post', root_post_id)

        # if len(replies) >= 10:
        #     print('Found long reply chain', path)
        #     for post in replies:
        #         print(post.link, post.event_date, post.reply_to)

    return out_posts

def extract_event_date(text: str) -> str | None:
    """
    Searches for dates in formats:
      - YYYY.MM.DD or YY.MM.DD (also supports '-' or '/')
      - YYYYMMDD
      - YYMMDD
    Validates calendar validity and returns date formatted as 'YYMMDD'.
    """
    if not text:
        return None

    def _validate(y: str, m: str, d: str) -> str | None:
        """Ensure 2-digit year, valid calendar date, and return YYMMDD."""
        yy = y[-2:]
        # Use 2000-prefix for calendar check (or 1900 if year was 19xx)
        century = y[:2] if len(y) == 4 else ("19" if int(yy) > 80 else "20")
        try:
            datetime.strptime(f"{century}{yy}{m}{d}", "%Y%m%d")
            return f"{yy}{m}{d}"
        except ValueError:
            return None

    # 1. Separated dates: YYYY.MM.DD or YY.MM.DD (e.g., 2026.08.28 or 26.08.28)
    sep_pattern = re.compile(
        r"(?<!\d)(?P<year>(?:19|20)?\d{2})[.\-/](?P<month>0[1-9]|1[0-2])[.\-/](?P<day>0[1-9]|[12]\d|3[01])(?!\d)"
    )
    for match in sep_pattern.finditer(text):
        yymmdd = _validate(match.group("year"), match.group("month"), match.group("day"))
        if yymmdd:
            return yymmdd

    # 2. 8-digit dates: YYYYMMDD (e.g., 20260828)
    eight_digit = re.compile(
        r"(?<!\d)(?P<year>(?:19|20)\d{2})(?P<month>0[1-9]|1[0-2])(?P<day>0[1-9]|[12]\d|3[01])(?!\d)"
    )
    for match in eight_digit.finditer(text):
        yymmdd = _validate(match.group("year"), match.group("month"), match.group("day"))
        if yymmdd:
            return yymmdd

    # 3. 6-digit dates: YYMMDD (e.g., 260828)
    six_digit = re.compile(
        r"(?<!\d)(?P<year>\d{2})(?P<month>0[1-9]|1[0-2])(?P<day>0[1-9]|[12]\d|3[01])(?!\d)"
    )
    for match in six_digit.finditer(text):
        yymmdd = _validate(match.group("year"), match.group("month"), match.group("day"))
        if yymmdd:
            return yymmdd

    return None

def get_fxtwitter(
    post_type: PostType,
) -> list[Post2]:
    root_path = 'json/fxtwitter/media'
    posts: list[Post2] = []

    for file in sorted(Path(root_path).iterdir()):
        if not file.is_file() or file.suffix.lower() != ".json":
            continue

        """Load and parse all items from a {target}_all.json archive."""
        with open(file, "r", encoding="utf-8") as f:
            data = json.load(f)

        items = data.get("items", []) if isinstance(data, dict) else data

        for item in items:
            post = Post2.from_fxtwitter(item, post_type=post_type)
            if post is not None:
                if date_as_yymmdd := extract_event_date(post.full_text):
                    post.event_date = date_as_yymmdd
                    print(post.event_date)
                    posts.append(post)
                else:
                    print('Failed to find date for post', post.link)
                    print(post.full_text)

    return posts


def gather_all_posts() -> list[Post2]:
    posts: dict[str, Post2] = {}
    stats: dict[str, int] = {'base': 0, 'tweets': 0, 'replies': 0, 'retweets': 0, 'invalid_auth': 0, 'fxtwitter': 0}
    event_dates = utils.get_events_dict().keys()
    retweets = dict()

    def should_keep(post: Post2, check_full_text=True) -> bool:
        if not post.event_date:
            print(f'Skip post {post.post_id}: event date is None {post.link}')
            breakpoint()
            return False

        if not post.has_media():
            # print(f'Skip post {post.post_id}: no media {post.link}')
            return False

        if post.is_retweet():
            # print('Skip retweet post', post.link)
            retweets.setdefault(post.author, [])
            retweets[post.author].append(post.link)
            stats['retweets'] += 1
            return False

        if check_full_text:
            if not post.has_date_in_text():
                print(f'Skip post {post.post_id}: missing event date {post.event_date} {post.link}')
                # print(normalized_full_text)
                return False

        # skip everglow park jiwon
        if post.has_text('박지원') and post.has_text('에버글로우'):
            return False


        return True

    def add_post(p: Post2, check_full_text=True) -> bool:
        if p.post_id not in posts:
            if should_keep(p, check_full_text):
                posts[p.post_id] = p
                return True
        # else:
        #     print(f'Skip post {p.post_id}: duplicate post')

        return False

    print('Gathering base posts')
    base_posts = []

    if not SKIP_FXTWITTER:
        fxposts = get_fxtwitter(PostType.TWEET)
        for p in fxposts:
            if add_post(p, check_full_text=False):
                stats['fxtwitter'] += 1

    if not SKIP_EVENTS:
        base_posts = get_posts_from_dirs(BASE_DIRS, PostType.ORIGINAL)

    for p in base_posts:
        if add_post(p):
            stats['base'] += 1

    if not SKIP_TWEETS:
        tweet_posts = get_tweets()
        for p in tweet_posts:
            if add_post(p):
                # print('Added tweet', p.post_id, p.link)
                stats['tweets'] += 1

    if not SKIP_REPLIES:
        print('Gathering replies')
        replies = get_replies(posts, event_dates)
        for p in replies:
            if add_post(p, check_full_text=False):
                # print('Added reply', p.post_id, p.link)
                stats['replies'] += 1

    print(stats)

    # for user, rts in retweets.items():
    #     print(f'{user}: {len(rts)}')
    #     print(rts)

    return list(posts.values())


def write_to_db() -> None:
    posts = gather_all_posts()
    with PostStore() as store:
        store.reset_db()
        store.save_posts(posts)

        store.sync_authors(utils.get_authors_dict())
        store.sync_catbox_urls()


def test():
    fxposts = get_fxtwitter(PostType.TWEET)
    for p in fxposts:
        print(p)

    # tweet_posts = get_tweets()
    # for p in tweet_posts:
    #     print(p)


if __name__ == '__main__':
    write_to_db()
    # test()

import csv
from io import StringIO

import pandas as pd

import json
import os
import time
import re
import random
import jmespath

import filedate
import requests
from datetime import datetime

from pathlib import Path
import json
from pydantic import ValidationError

import math
import re
from typing import Union
import requests

weird_types = set()


def get_img_ext(url: str):
    return url.rsplit('?')[0].rsplit('.')[-1]


def get_video_ext(url: str):
    return url.rsplit('?')[0].rsplit('.')[-1]


def get_video_id(url: str):
    clean_url = url.removeprefix('https://video.twimg.com/amplify_video/').removeprefix('https://video.twimg.com/ext_tw_video/')
    return clean_url.split('/')[0]


def get_tags(p):
    pattern = r'(#[\w\uAC00-\uD7A3]+)'
    full_text = p.full_text # get_legacy(data)['full_text']
    matches = re.findall(pattern, full_text)
    return [m for m in matches if not m.removeprefix('#').isdigit()]


def write_all_tags(posts_by_event, path):
    print('write all tags?')
    out = set()
    for e, ps in posts_by_event.items():
        for p in ps:
            for t in get_tags(p):
                out.add(t.removeprefix('#'))

    with open(path, 'w', encoding='utf-8') as tag_file:
        tag_file.write('''# Tags

[TAGS]
''')
        tag_file.write('\n'.join(out))


def get_full_text(data):
    full_text = get_legacy(data)['full_text']

    if media := get_media(data):
        for m in media:
            # print('searching for ', m['url'])
            full_text = full_text.replace(m['url'], '')

    if urls := get_urls(data):
        for url in urls:
            full_text = full_text.replace(url['url'], f'[{url['expanded_url']}]({url['expanded_url']})')

    # pattern = r'(#[\w\uAC00-\uD7A3]+)'
    pattern = r'(?<![\w/])#[\u20DD]*([\w\uAC00-\uD7A3]+)'
    # full_text = re.sub(pattern, r'[\1](tags/\1)', full_text)
    full_text = re.sub(pattern, r'[\#\1](https://x.com/hashtag/\1)', full_text)

    full_text = re.sub(r'(?<!\\)#', r'\\#', full_text)

    at_pattern = r'(?<![\w/])(@[\w\uAC00-\uD7A3]+)'
    full_text = re.sub(at_pattern, r'[\1](https://x.com/\1)', full_text)

    # full_text.replace('#', '\\#')

    return full_text.replace('\n', '<br>\n').strip()


def get_media(data):
    if result := get_legacy(data)['entities'].get('media'):
        return result

    return []


def get_urls(data):
    out_urls = get_legacy(data)['entities'].get('urls')
    if out_urls:
        return out_urls
    elif url := get_legacy(data)['entities'].get('url'):
        return url.get('urls')

    return None

def get_urls_legacy(legacy):
    out_urls = legacy['entities'].get('urls')
    if out_urls:
        return out_urls
    elif url := legacy['entities'].get('url'):
        return url.get('urls')

    return None


def get_result(data):
    # if is_retweet(data):
    #     return data['content']['itemContent']['tweet_results']['result']['legacy']['retweeted_status_result']['result']

    tweet_results = data['content']['itemContent']['tweet_results']
    # if 'result' in tweet_results:
    return tweet_results['result']
    # return tweet_results['core']['user_results']['result']

    # return data['content']['itemContent']['tweet_results']['result']


def get_post_id(data):
    return data['entryId'].split('-')[1]


def is_retweet(data):
    result = data['content']['itemContent']['tweet_results']['result']
    if tweet := result.get('tweet'):
        return 'retweeted_status_result' in tweet['legacy']
    else:
        return 'retweeted_status_result' in result['legacy']


def get_legacy(data):
    result = get_result(data)
    if tweet := result.get('tweet'):
        return tweet['legacy']
    else:
        return result['legacy']

    # return get_result(data)['legacy']


def get_datetime(data):
    created_at = get_legacy(data)['created_at']
    date_format = "%a %b %d %H:%M:%S %z %Y"
    return datetime.strptime(created_at, date_format)

def get_core(data):
    result = get_result(data)
    if core := result.get('core'):
        return core

    return result['tweet']['core']

def get_author(data):
    core = get_core(data)
    # if results := core.get('user_results'):
    #     return results['result']['core']['screen_name']

    if screen_name := jmespath.search("user_results.result.core.screen_name", core):
        return screen_name

    if legacy := get_legacy(data):
        if expanded_url := jmespath.search("extended_entities.media[0].expanded_url", legacy):
            return expanded_url.split('/')[3]

    print('Error found no author')
    print(data)
    return None
    # p.media = d.get('extended_entities.media.expanded_url', {}).get('media', [])

    # return core['user_results']['result']['core']['screen_name']

def get_replies(data):
    return get_legacy(data)['reply_count']

def get_reply_to(data):
    reply_to = get_legacy(data).get('in_reply_to_status_id_str')
    # if reply_to:
    #     print('Found reply to', reply_to)
    return reply_to

def get_video_url(media):
    out_url = None
    if video_info := media.get('video_info'):
        variants = video_info['variants']
        largest = 0
        for v in variants:
            if v['content_type'] == 'video/mp4':
                bitrate = int(v['bitrate'])
                if bitrate > largest:
                    largest = bitrate
                    out_url = v['url']
    return out_url

# def is_tweet(data):
#     if data['content']['__typename'] != 'TimelineTimelineItem':
#         return False
#
#     if len(data['content']['itemContent']['tweet_results']) == 0:
#         return False
#
#     return True

def is_tweet(data: dict) -> bool:
    content = data.get("content", {})
    if content.get("__typename") != "TimelineTimelineItem":
        return False
    return bool(content.get("itemContent", {}).get("tweet_results"))

class Post:
    def __init__(self, data):
        print(data)
        self.data = data
        self.full_text = get_full_text(data)
        self.media = get_media(data)
        self.post_id = get_post_id(data)
        self.date = get_datetime(data)
        self.event_date = None
        self.author = get_author(data)
        self.link = f'https://x.com/{self.author}/status/{self.post_id}'
        self.replies = get_replies(data)
        self.reply_to = get_reply_to(data)

    def get_images(self):
        if self.media:
            return [m for m in self.media if m['type'] == 'photo']
        return []

    def get_images_url(self):
        return [m['media_url_https'] for m in self.get_images()]

    def get_img_ids(self):
        ps = []
        for i, img in enumerate(self.get_images()):
            image_url = img['media_url_https']
            image_ext = get_img_ext(image_url)
            image_id = f'{self.author}-{self.post_id}-{i}.{image_ext}'
            ps.append(image_id)
        return ps

    def get_videos(self):
        if self.media:
            return [m for m in self.media if m['type'] == 'video']  # return [result for m in self.media if (result := get_video_url(m)) is not None]
        return []

    def get_videos_url(self):
        return [m['media_url_https'] for m in self.get_videos()]

    def has_media(self):
        return len(self.get_images()) > 0 or len(self.get_videos()) > 0

    def to_dict(self):
        return {
            'full_text': self.full_text,
            'media': self.media,
            'post_id': self.post_id,
            'date': self.date.isoformat() if self.date else None,
            'event_date': self.event_date,
            'author': self.author,
            'link': self.link,
            'replies': self.replies,
            'reply_to': self.reply_to,
        }

    def clean_fulltext(self, full_text, urls, media):
        for m in media:
            full_text = full_text.replace(m['url'], '')

        if urls:
            for url in urls:
                full_text = full_text.replace(url['url'], f'[{url['expanded_url']}]({url['expanded_url']})')

        pattern = r'(?<![\w/])#[\u20DD]*([\w\uAC00-\uD7A3]+)'
        full_text = re.sub(pattern, r'[\#\1](https://x.com/hashtag/\1)', full_text)

        full_text = re.sub(r'(?<!\\)#', r'\\#', full_text)

        at_pattern = r'(?<![\w/])(@[\w\uAC00-\uD7A3]+)'
        full_text = re.sub(at_pattern, r'[\1](https://x.com/\1)', full_text)

        return full_text.replace('\n', '<br>\n').strip()

def make_post_from_legacy(d: dict, event_date=None):
    print(d)
    p = object.__new__(Post)
    p.data = d
    p.full_text = d['full_text']
    # p.full_text = get_full_text(d)
    p.media = d.get('extended_entities', {}).get('media', [])
    p.post_id = d.get('id_str')
    p.date = datetime.strptime(d.get('created_at'), "%a %b %d %H:%M:%S %z %Y")
    p.author = d.get('author')
    p.event_date = event_date
    p.link = d.get('link')
    p.replies = d.get('replies')
    p.reply_to = d.get('reply_to')
    return p

def make_post_from_result(d: dict, event_date):
    # print(d)
    p = object.__new__(Post)
    # print(d)

    tweet_ids = d.get('edit_control', {}).get('edit_tweet_ids', {})

    # This means there is a new version of the post (just ignore it for now)
    # if not tweet_ids:
    #     tweet_ids = d.get('edit_control', {}).get('edit_control_initial', {}).get('edit_tweet_ids', {})
    #     print('Found new version of post', tweet_ids)

    if not tweet_ids:
        print('Failed to find post id!')
        print(d)
        return None

    p.post_id = tweet_ids[0]
    # p.post_id = d['edit_control']['edit_tweet_ids'][0]

    l = d['legacy']

    p.data = d
    p.full_text = l['full_text']

    user = d['core']['user_results']['result']['core']
    p.author = user['screen_name']

    p.media = l.get('extended_entities', {}).get('media', [])

    p.full_text = p.clean_fulltext(p.full_text, get_urls_legacy(l), p.media)

    # p.post_id = d.get('id_str')
    p.date = datetime.strptime(l.get('created_at'), "%a %b %d %H:%M:%S %z %Y")
    p.event_date = event_date
    p.link = f'https://x.com/{p.author}/status/{p.post_id}'
    p.replies = l.get('reply_count')
    p.reply_to = l.get('in_reply_to_status_id_str')
    return p

def make_post(d: dict):
    p = object.__new__(Post)
    p.full_text = d['full_text']
    p.media = d['media']
    p.post_id = d['post_id']
    p.date = datetime.fromisoformat(d['date'])
    p.event_date = d['event_date']
    p.author = d['author']
    p.link = d['link']
    p.replies = d['replies']
    p.reply_to = d['reply_to']
    return p

def download_file(url, file_path, date, timeout=10, skip_exists=True):
    if skip_exists and os.path.exists(file_path):
        print('FILE EXISTS', file_path)
        return 0

    try:
        # Send a GET request to the URL
        print(f"Downloading {file_path} {url}")
        response = requests.get(url, timeout=timeout)

        # Check if the request was successful
        if response.status_code == 200:
            # Open a file in binary write mode to save the image
            with open(file_path, "wb") as file:
                file.write(response.content)

                if date:
                    edit_creation_date(file_path, date)
            return 1  # Exit the loop if download is successful
        else:
            print(f"Failed to download file. Status code: {response.status_code}")  # time.sleep(10)  # Optional: Wait before retrying
            return response.status_code
    except Exception as e:
        print(f"An error occurred: {e}")  # time.sleep(10)  # Optional: Wait before retrying

    return -1


def edit_creation_date(file_path, new_date: datetime):
    # print('Set ', full_path, ' to ', file_date)
    file = filedate.File(file_path)
    file.created = new_date
    file.modified = new_date
    file.accessed = new_date


def filter_data(json_data):
    out = []

    for data in json_data:
        if data['content']['entryType'] != 'TimelineTimelineItem':
            weird_types.add(data['content']['entryType'])
            continue

        # if get_post_id(data) != '935786439920332800':
        #     continue


        # if not get_media(data):
        #     continue

        # print(data)
        out.append(data)

    return out

def filter_posts(posts: list[Post]):
    out = []

    for p in posts:
        # if not is_retweet(p.data):
        #     continue

        out.append(p)

    return out

def gather_events(root_dir):
    files = os.scandir(root_dir)
    out = []
    for file in files:
        if file.is_file():
            event_date = file.name.split('.')[0]
            out.append(event_date)
    return out

def gather_all_posts(dirs):
    posts = []
    files = []

    for d in dirs:
        files += os.scandir(d)

    seen = set()
    for file in files:
        if file.is_file():
            event_date = file.name.split('.')[0]
            with open(file.path, 'r', encoding='utf-8') as f:
                json_data = json.load(f)

            for d in json_data:
                if not is_tweet(d):
                    continue

                post = Post(d)
                post.event_date = event_date
                if post.post_id in seen:
                    continue

                seen.add(post.post_id)
                posts.append(post)
    return posts

def gather_all_posts_fast(skip_replies=False) -> list[Post]:
    post_ids = dict()
    # out_posts = []
    all_data = []

    if not skip_replies:
        with open('json/parsed/tweets.json', 'r', encoding='utf-8') as f:
            data = json.load(f)
            print('tweets', len(data))
            all_data += data
            # for d in data:
            #     print(d)

    with open('json/parsed/posts.json', 'r', encoding='utf-8') as f:
        data = json.load(f)
        print('posts', len(data))
        all_data += data

    if not skip_replies:
        with open('json/parsed/replies.json', 'r', encoding='utf-8') as f:
            data = json.load(f)
            print('tweets', len(data))
            all_data += data

    for d in all_data:
        post = make_post(d)
        if curr_post := post_ids.get(post.post_id):
            # if len(post.media) > 0:
            #     post_ids[post.post_id] = post

            if len(post.media) > len(curr_post.media):
                post_ids[post.post_id] = post
                print('\nUsing new values?')
                print(post.to_dict())
        else:
            post_ids[post.post_id] = post

        # out_posts.append(post)

    print('total', len(post_ids), len(all_data))
    return list(post_ids.values())

def gather_posts(dirs, events_dict, slow=False):
    with open('invalid.txt', 'r') as file:
        ignored_auth = set(file.read().split())

    print('getting invalid auths')
    ignored_auth |= get_invalid_authors()

    def is_valid_post(p):
        if p.event_date not in events_dict:
            # print('WARNING skipping event not found in database', event_date)
            return False

        # if p.event_date != '220624':
        #     return False

        if p.event_date == '180124':
            if p.date.year >= 2019:
                return False

        if p.author in ignored_auth:
            # print('Ignored', post.author)
            return False

        return True

    if slow:
        posts = list(filter(is_valid_post, gather_all_posts(dirs)))
    else:
        posts = list(filter(is_valid_post, gather_all_posts_fast()))

    by_author = dict()
    for p in posts:
        by_author.setdefault(p.author, [])
        by_author[p.author].append(p)

    filtered_posts = []
    for a, ps in by_author.items():
        if len(ps) < 4:
            continue

        filtered_posts += ps

    return posts

def gather_posts_by_event(dirs, events_dict, slow=False):
    posts = gather_posts(dirs, events_dict, slow)
    by_event = dict()
    for p in posts:
        by_event.setdefault(p.event_date, [])
        by_event[p.event_date].append(p)

    return by_event

    # out_dict = dict()
    # files = []
    #
    # for d in dirs:
    #     files += os.scandir(d)
    #
    # # for f in files:
    # #     print(f.name)
    # # return out_dict
    #
    # with open('invalid.txt', 'r') as file:
    #     ignored_auth = set(file.read().split())
    #
    # ignored_auth |= get_invalid_authors()
    # print('Ignored authors:', ignored_auth)
    #
    # seen = set()
    # for file in files:
    #     if file.is_file():
    #         event_date = file.name.split('.')[0]
    #
    #         if event_date not in events_dict:
    #             print('WARNING skipping event not found in database', event_date)
    #             continue
    #
    #         # event_data = events_dict[event_date]
    #
    #         with open(file.path, 'r', encoding='utf-8') as f:
    #             json_data = json.load(f)
    #
    #         out_dict.setdefault(event_date, [])
    #
    #         for d in json_data:
    #             if not is_tweet(d):
    #                 continue
    #
    #             post = Post(d)
    #             post.event_date = event_date
    #             if post.author in ignored_auth:
    #                 # print('Ignored', post.author)
    #                 continue
    #
    #             if post.post_id in seen:
    #                 # print('FOUND DUPE', post.post_id)
    #                 continue
    #
    #             seen.add(post.post_id)
    #             out_dict[event_date].append(post)
    #
    # return out_dict


def gather_json_data(root_dir):
    files = os.listdir(root_dir)

    post_dict = dict()

    for f in files:
        if f.endswith('.json'):
            path = f'{root_dir}/{f}'
            with open(path, 'r', encoding='utf-8') as file:
                json_data = json.load(file)

                json_data = filter_data(json_data)

                for d in json_data:
                    post = Post(d)

                    if post.post_id in post_dict:
                        print('FOUND DUPE', post.post_id)
                        continue

                    post_dict[post.post_id] = post

                all_posts = list(sorted(post_dict.values(), key=lambda p: p.date))

                all_posts = filter_posts(all_posts)

            # return json_data, all_posts


                # for data in json_data:  #     if data['content']['entryType'] != 'TimelineTimelineItem':  #         weird_types.add(data['content']['entryType'])  #         continue  #  #     print(data)  #  #     # break  #  # print(list(weird_types))  # return

    # print('Total posts', len(all_posts))

def get_authors():
    url = 'https://docs.google.com/spreadsheets/d/e/2PACX-1vTzAlbj0uO_SIv9EldAc-5UbTdmXHS0PE35aTGjLuegNXPZIc6Nkfovaz6q0HnW08N7letYiiwrPqCe/pub?gid=1535123990&single=true&output=tsv'

    df = pd.read_csv(url, sep='\t', header=0)
    df = df.where(pd.notnull(df), '')

    return df.to_dict(orient="records")

def get_authors_dict():
    url = 'https://docs.google.com/spreadsheets/d/e/2PACX-1vTzAlbj0uO_SIv9EldAc-5UbTdmXHS0PE35aTGjLuegNXPZIc6Nkfovaz6q0HnW08N7letYiiwrPqCe/pub?gid=1535123990&single=true&output=tsv'

    df = pd.read_csv(url, sep='\t', header=0)
    df = df.dropna(subset=['Name'])

    return df.set_index('Name', drop=False).to_dict(orient="index")

def is_valid_author(author_dict, auth):
    if r := author_dict.get(auth):
        if r['Ignored'] != 'y':
            return True

    return False

def get_invalid_authors():
    invalid_auth = set()
    for r in get_authors():
        if r['Ignored'] == 'y':
            # print('Invalid auth', r['Name'])
            invalid_auth.add(r['Name'])
    return invalid_auth

def get_events_dict(skip_ignored=True):
    auth_sheet = 'https://docs.google.com/spreadsheets/d/e/2PACX-1vRPT5wfb1Eh7r7RqGXJNtXeUhbAlokMvIiZdB6PdAQZoRb4JkwCy5Lw4XylvAwnsr7lmVbqPdPrVsMO/pub?gid=1556948653&single=true&output=tsv'

    df = pd.read_csv(auth_sheet, sep='\t', header=0)
    df = df.where(pd.notnull(df), None)

    event_dict = dict()

    for r in df.to_dict(orient="records"):
        if r['Ignored'] and skip_ignored:
            # print('Skipping event ', r['Eng Name'])
            continue

        event_dict.setdefault(str(r['Date']), [])
        event_dict[str(r['Date'])].append(r)

    return event_dict


def _extract_tweet_id(tweet: Union[str, int]) -> str:
    """Extract numeric tweet ID from a URL or raw ID string/int."""
    tweet_str = str(tweet).strip()

    # 1. Direct numeric ID
    if tweet_str.isdigit():
        return tweet_str

    # 2. Extract from URL (e.g. https://x.com/jack/status/20)
    match = re.search(r"/status/(\d+)", tweet_str)
    if match:
        return match.group(1)

    raise ValueError(f"Could not extract a valid tweet ID from: '{tweet}'")


def _generate_syndication_token(tweet_id: int) -> str:
    """
    Computes the token required by Twitter's syndication CDN:
    Formula: ((id / 1e15) * Math.PI).toString(36).replace(/[0.]+/g, '')
    """
    val = (float(tweet_id) / 1e15) * math.pi
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"

    int_part = int(val)
    frac_part = val - int_part

    # Convert integer part to base36
    chars = []
    if int_part == 0:
        chars.append("0")
    else:
        temp = int_part
        buf = []
        while temp > 0:
            buf.append(digits[temp % 36])
            temp //= 36
        chars.extend(reversed(buf))

    # Convert fractional part to base36
    chars.append(".")
    for _ in range(16):
        frac_part *= 36
        d = int(frac_part)
        chars.append(digits[d])
        frac_part -= d
        if frac_part == 0:
            break

    # Strip '0' and '.' characters as required by the formula
    return re.sub(r"[0.]+", "", "".join(chars))


def get_tweet_info(tweet: Union[str, int], timeout: int = 10) -> dict:
    """
    Fetch raw tweet JSON without authentication using Twitter's Syndication CDN.

    :param tweet: Tweet URL (x.com or twitter.com) or numeric ID.
    :param timeout: Request timeout in seconds.
    :return: Dictionary containing the tweet details, media, and author.
    """
    tweet_id = _extract_tweet_id(tweet)
    token = _generate_syndication_token(int(tweet_id))

    url = "https://cdn.syndication.twimg.com/tweet-result"
    params = {
        "id": tweet_id,
        "lang": "en",
        "token": token,
    }
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "*/*",
        "Referer": "https://platform.twitter.com/",
    }

    response = requests.get(url, params=params, headers=headers, timeout=timeout)

    if response.status_code == 404:
        raise ValueError(f"Tweet {tweet_id} not found, private, or deleted.")

    response.raise_for_status()

    data = response.json()
    if not data:
        raise ValueError(f"Tweet {tweet_id} returned an empty result.")

    return data


from typing import Union
import requests


class TweetNotFoundError(ValueError):
    """Raised when Twitter successfully responds that a tweet is deleted, private, or does not exist."""
    pass


def get_tweet_info(tweet: Union[str, int], timeout: int = 10) -> dict:
    """
    Fetch raw tweet JSON without authentication using Twitter's Syndication CDN.

    Raises:
      - TweetNotFoundError: When Twitter explicitly confirms the tweet is deleted, private, or 404.
      - requests.HTTPError: When Twitter responds with 5xx server errors or 429 rate limits.
      - requests.RequestException: On connection failures, DNS errors, or timeouts.
      - ValueError: If the input tweet string cannot be parsed into an ID.
    """
    tweet_id = _extract_tweet_id(tweet)
    token = _generate_syndication_token(int(tweet_id))

    url = "https://cdn.syndication.twimg.com/tweet-result"
    params = {
        "id": tweet_id,
        "lang": "en",
        "token": token,
    }
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "*/*",
        "Referer": "https://platform.twitter.com/",
    }

    # 1. Network / Timeout issues raise requests.RequestException directly
    response = requests.get(url, params=params, headers=headers, timeout=timeout)

    # 2. Twitter definitively says the tweet does not exist
    if response.status_code == 404:
        raise TweetNotFoundError(f"Tweet {tweet_id} not found, private, or deleted.")

    # 3. Server errors (500, 502, 503) or rate limits (429) raise requests.HTTPError
    response.raise_for_status()

    data = response.json()

    # 4. Empty payload confirmed by Twitter
    if not data:
        raise TweetNotFoundError(f"Tweet {tweet_id} returned an empty result.")

    return data


def is_tweet_alive(tweet: Union[str, int], timeout: int = 10) -> bool:
    """
    Check if a tweet is still publicly accessible.

    - Returns True: Twitter confirmed the tweet exists and is public.
    - Returns False: Twitter was queried successfully and confirmed it is deleted, private, or missing.
    - Raises requests.RequestException / HTTPError: If the API could not be queried (e.g. network down, timeout, 5xx server error).
    """
    data = get_tweet_info(tweet, timeout=timeout)
    print(data)

    # Twitter API responded with 200 OK, but returned a tombstone object
    return data.get("__typename") != "TweetTombstone"

import json
from pathlib import Path

from scripts.twitter.post2 import Post2, PostType
from scripts.twitter.post_store import PostStore
import scripts.twitter.twitter_utils as utils


def test_event():
    print("test")
    path = "json/events/260823.json"
    # path = "json/events/260515.json"
    with open(path, 'r', encoding='utf-8') as f:
        json_data = json.load(f)
        posts = Post2.from_json_list(json_data, post_type=PostType.ORIGINAL)
        print(len(posts))
        for p in posts:
            print(p.to_dict())


def log_store():
    with PostStore() as store:
        store.debug_log_stats(25)

def log_reply():
    # path = "json/replies/977519863265574912.json"
    path = "json/replies/2083825559734501619.json"
    with open(path, 'r', encoding='utf-8') as f:
        json_data = json.load(f)
        posts = Post2.from_json_list(json_data, PostType.REPLY)
        for p in posts:
            print(p.to_dict())

def log_author(author):
    with PostStore() as store:
        for p in store.iter_posts(author=author):
            print(p.to_dict())

def log_posts():

    stats = dict()

    with PostStore() as store:
        for p in store.iter_posts():
            # print(p.link)
            stats.setdefault(p.post_type, 0)
            stats[p.post_type] += 1

    print(stats)


def get_posts_to_download():
    auth_dict = utils.get_authors_dict()

    pending = []

    with PostStore() as store:
        post_ids = store.get_all_post_ids()

        for p in store.iter_posts():
            if p.post_type == PostType.REPLY:
                continue

            if p.replies == 0:
                continue

            if not p.has_media():
                continue

            if p.reply_to in post_ids:
                continue

            if not p.is_valid_author():
                continue

            out_path = Path(f'json/replies/{p.post_id}.json')
            if out_path.exists():
                print('Skip exists')
                continue

            pending.append(p)
    print(len(pending))
    return pending

def log_by_event():
    with PostStore() as store:
        by_event = store.load_posts_by_event_date()
        for d, p in by_event.items():
            print(d, ':', len(p))

if __name__ == '__main__':
    # test_event()
    # log_store()
    # log_by_event()
    # log_reply()
    # log_author('bbossbi')
    log_author('Bene_0601')
    # log_author('s1eep1n9')
    # log_author('luvjourney_10k')
    # log_posts()
    # get_posts_to_download()
    # with PostStore() as store:
    #     posts_by_event = store.load_posts_by_event_date()
    #     print(posts_by_event.keys())


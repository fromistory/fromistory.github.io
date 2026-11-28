import os
import random
import time

import json
from collections import defaultdict

import twitter_utils as utils
from scripts.twitter.post2 import Post2
from scripts.twitter.post_store import PostStore

DOWNLOAD_IMAGES = True
DOWNLOAD_VIDEOS = True
LOG_ONLY = False

def log_downloaded_url(url, log_file="downloaded.txt"):
    with open(log_file, "a") as f:
        f.write(url + "\n")

def get_downloaded(log_file="downloaded.txt"):
    if not os.path.exists(log_file):
        return set()

    with open(log_file, "r") as f:
        return set(line.strip() for line in f)


def download_posts(posts: list[Post2], author_dict):
    """
    Groups posts by event_date, sorts them by newest, and downloads images
    while showing progress.
    """
    # --- 1. Load initial state ---
    downloaded_set = get_downloaded()
    failed_ids = get_failed_ids()

    # --- 2. Filter and Group Posts ---
    print("Filtering and grouping posts...")
    posts_by_date = defaultdict[str, list[Post2]](list)
    for post in posts:
        # Apply initial filters
        if not post.is_valid_author(author_dict):
            continue
        # if post.event_date not in post.full_text:
        #     continue
        if not post.get_images():
            continue

        posts_by_date[post.event_date].append(post)

    # --- 3. Sort the Groups and Posts within them ---
    # Sort event dates from newest to oldest (e.g., 2023-10-27 before 2023-10-26)
    sorted_event_dates = sorted(posts_by_date.keys(), reverse=True)

    # Sort posts within each event date from newest to oldest
    for event_date in posts_by_date:
        # Assuming post.date is a comparable attribute (like a datetime object or ISO string)
        posts_by_date[event_date].sort(key=lambda p: p.date, reverse=True)

    images_to_download = []

    if DOWNLOAD_IMAGES:
        # --- 4. Pre-calculate total images to download for progress tracking ---
        print("Calculating remaining images to download...")
        for event_date in sorted_event_dates:
            for post in posts_by_date[event_date]:
                # if post.event_date != '180207':
                #     continue

                for i, img in enumerate(post.get_images()):
                    image_url = img.media_url_https
                    image_ext = img.get_img_ext()
                    final_image_url = f"{image_url}?format={image_ext}&name=orig"

                    if final_image_url not in downloaded_set and final_image_url not in failed_ids:
                        out_dir = f'media/events/{post.event_date}'
                        image_path = f'{out_dir}/{post.author}-{post.post_id}-{i}.{image_ext}'

                        if os.path.exists(image_path):
                            continue

                        # print(image_path, final_image_url, image_url, image_ext)
                        print(image_path, post.link)

                        # Add all necessary info to a queue
                        images_to_download.append({
                            'url': final_image_url,
                            'path': image_path,
                            'post_date': post.date,
                            'event_date': post.event_date,
                            'author': post.author,
                            'post_id': post.post_id,
                            'index': i
                        })

    if DOWNLOAD_VIDEOS:
        # VIDEOS
        print("Calculating remaining videos to download...")
        # images_to_download = []
        for event_date in sorted_event_dates:
            for post in posts_by_date[event_date]:
                for i, vid in enumerate(post.get_videos()):
                    # print(vid)

                    if 'yout' in post.full_text:
                        print('Found youtube video preview', post.link)
                        continue

                    vid_url = vid.get_best_video_url()

                    if vid_url and vid_url not in downloaded_set and vid_url not in failed_ids:
                        out_dir = f'media/events/{post.event_date}'
                        video_ext = utils.get_video_ext(vid_url)
                        vid_path = f'{out_dir}/{post.author}-{post.post_id}-{i}.{video_ext}'

                        if os.path.exists(vid_path):
                            continue

                        # Add all necessary info to a queue
                        images_to_download.append({
                            'url': vid_url,
                            'path': vid_path,
                            'post_date': post.date,
                            'event_date': post.event_date,
                            'author': post.author,
                            'post_id': post.post_id,
                            'index': i
                        })

    total_remaining = len(images_to_download)
    if total_remaining > 0:
        print(f"Found {total_remaining} new images to download.\n")

        log_test = dict()
        for item in images_to_download:
            log_test.setdefault(item['event_date'], 0)
            log_test[item['event_date']] += 1

        for item, val in log_test.items():
            print(item, ': ', val)

        # --- 5. Process the download queue ---
        if not LOG_ONLY:
            for i, image_data in enumerate(images_to_download):
                current_count = i + 1
                image_url = image_data['url']
                image_path = image_data['path']
                out_dir = os.path.dirname(image_path)  # Get directory from the path

                # Create directory if it doesn't exist
                os.makedirs(out_dir, exist_ok=True)

                if os.path.exists(image_path):
                    continue

                print(f"[{current_count}/{total_remaining}] Downloading image for post {image_data['post_id']}")
                print(f"  URL: {image_url}")
                print(f"  Path: {image_path}")

                # continue
                result = utils.download_file(image_url, image_path, image_data['post_date'])

                if result != -1:
                    log_downloaded_url(image_url)
                else:
                    print(f"  -> FAILED to download. Logging to failed.txt")
                    with open('failed.txt', 'a', encoding='utf-8') as f:
                        f.write(
                            f"{image_data['event_date']}\t{image_data['author']}\t{image_data['post_id']}\t{image_data['index']}\t{image_url}\n")

                    break

            # Add a delay, especially if the download was fast or failed
            # if i < total_remaining - 1:  # No need to sleep after the last one
            #     # time.sleep(random.randrange(5, 12))
            #     time.sleep(random.uniform(0.1, 1))

                # image_url = img['media_url_https']
                # image_ext = utils.get_img_ext(image_url)
                # final_image_url = f"{image_url}?format={image_ext}&name=orig"
                #
                # if final_image_url not in downloaded_set and final_image_url not in failed_ids:
                #     out_dir = f'media/events/{post.event_date}'
                #     image_path = f'{out_dir}/{post.author}-{post.post_id}-{i}.{image_ext}'
                #
                #     # Add all necessary info to a queue
                #     videos_to_dl.append({
                #         'url': final_image_url,
                #         'path': image_path,
                #         'post_date': post.date,
                #         'event_date': post.event_date,
                #         'author': post.author,
                #         'post_id': post.post_id,
                #         'index': i
                #     })

        # total_remaining = len(videos_to_dl)
        # if total_remaining > 0:
        #     print(f"Found {total_remaining} new images to download.\n")
        #
        #     # --- 5. Process the download queue ---
        #     for i, image_data in enumerate(videos_to_dl):
        #
        #         current_count = i + 1
        #         image_url = image_data['url']
        #         image_path = image_data['path']
        #         out_dir = os.path.dirname(image_path)  # Get directory from the path
        #
        #         # Create directory if it doesn't exist
        #         os.makedirs(out_dir, exist_ok=True)
        #
        #         print(f"[{current_count}/{total_remaining}] Downloading image for post {image_data['post_id']}")
        #         print(f"  URL: {image_url}")
        #         print(f"  Path: {image_path}")
        #
        #         result = utils.download_file(image_url, image_path, image_data['post_date'])
        #
        #         if result != -1:
        #             log_downloaded_url(image_url)
        #         else:
        #             print(f"  -> FAILED to download. Logging to failed.txt")
        #             with open('failed.txt', 'a', encoding='utf-8') as f:
        #                 f.write(
        #                     f"{image_data['event_date']}\t{image_data['author']}\t{image_data['post_id']}\t{image_data['index']}\t{image_url}\n")
        #
        #         # Add a delay, especially if the download was fast or failed
        #         if i < total_remaining - 1:  # No need to sleep after the last one
        #             time.sleep(random.randrange(5, 12))

def get_failed_ids():
    failed = set()
    with open('failed.txt', 'r', encoding='utf-8') as failed_file:
        failed_lines = failed_file.read().split('\n')
        for line in failed_lines:
            if line:
                rows = line.split('\t')
                print(rows)
                failed.add(rows[4])
    return failed
        # failed_file.split()


def main():
    author_dict = utils.get_authors_dict()
    # print(author_dict['YoojinaThai'])

    with PostStore() as store:
        posts = store.load_posts()
        download_posts(posts, author_dict)

if __name__ == '__main__':
    main()
import csv
import os
from io import StringIO
from pathlib import Path

import jmespath
import requests
from selenium.webdriver.common.options import PageLoadStrategy

import json
import time

from selenium import webdriver
from selenium.webdriver import FirefoxProfile
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.firefox.service import Service as FirefoxService
from selenium.webdriver.firefox.options import Options as FirefoxOptions
from webdriver_manager.firefox import GeckoDriverManager
import twitter_utils as utils
from twitter_utils import Post

# --- Configuration ---
SEARCH_QUERY = "\"171129\" fromis_9"  # The text you want to search for

SCROLL_PAUSE_TIME = 2  # How long to wait for new content to load after scroll
MAX_CONSECUTIVE_SCROLLS_WITHOUT_NEW_MATCHES = 2  # Stop if N scrolls yield no new matching tweets
HEADLESS_MODE = False  # Run Chrome in headless mode (True) or with UI (False)

# --- Helper Functions ---
def setup_driver():
    """Sets up the Selenium WebDriver."""
    options = webdriver.FirefoxOptions()
    if HEADLESS_MODE:
        options.add_argument("--headless")
    # options.add_argument("--disable-gpu")
    # options.add_argument("--window-size=1920,1080")
    # options.add_argument("--no-sandbox")
    # options.add_argument("--disable-dev-shm-usage")
    # options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36")

    profile_path = rf'{os.getenv("APPDATA")}\Mozilla\Firefox\Profiles\3uj5owbw.default-release'
    options.add_argument("-profile")
    options.add_argument(profile_path)
    service = FirefoxService(GeckoDriverManager().install())

    options.set_capability("pageLoadStrategy", PageLoadStrategy.eager)
    driver = webdriver.Firefox(service=service, options=options)

    return driver


def search_twitter(driver, query):
    """Navigates to the Twitter search results page."""
    # encoded_query = quote_plus(query)
    search_url = f"https://twitter.com/search?q={query}&src=typed_query&f=live"  # f=live for latest tweets
    # search_url = query
    print(f"Navigating to search URL: {search_url}")
    driver.get(search_url)

    # At the beginning of your script, after driver setup:
    with open("twitter_xhr_hook.js", "r") as f:
        xhr_hook_script = f.read()
    driver.execute_script(xhr_hook_script)

    if 'search?' in query:
        # Wait for tweets to appear (initial load)
        try:
            WebDriverWait(driver, 20).until(EC.presence_of_element_located((By.CSS_SELECTOR, "[data-testid='tweet']")))
            print("Search results page loaded.")
            return True
        except Exception as e:
            print(
                f"Could not load search results or find initial tweets: {e}")  # driver.save_screenshot("search_load_error.png")
            return False
    else:
        print('Waiting for 10s')
        WebDriverWait(driver, 10)
        return True

def parse_search(driver, out_name, search):
    found_tweets = {}  # Use a dictionary with tweet ID as key to store unique tweets

    search_twitter(driver, search)

    time.sleep(SCROLL_PAUSE_TIME)  # Allow initial content to load

    driver.execute_script("return document.body.scrollHeight")
    time.sleep(SCROLL_PAUSE_TIME)

    with open("scroll.js", "r") as f:
        scroll_script = f.read()
    driver.execute_script(scroll_script)

    last_size = 0
    while True:
        finished = driver.execute_script("return window.scroll_finished")
        data = driver.execute_script("return window.interceptedTwitterData;")
        # print('Checking finished', finished, len(data))
        if finished:
            break

        # print(data)

        if last_size != len(data):
            print('NEW DATA', len(data))
            last_size = len(data)

        time.sleep(1)

    out_path = Path(f'json/searches/{out_name}.json')
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as out_file:
        data = driver.execute_script("return window.interceptedTwitterData;")
        json.dump(data, out_file, indent=2)

def run_search(link, file_name):
    out_path = Path(f'json/searches/{file_name}.json')
    if out_path.exists():
        return

    driver = setup_driver()
    parse_search(driver, file_name, link)

    driver.quit()

def download_file(file_name):
    out_dir = Path(f'media/searches/{file_name}')
    out_dir.mkdir(parents=True, exist_ok=True)

    with open(f'json/searches/{file_name}.json') as f:
        data = json.load(f)
        for d in data:
            print(d)

            if not utils.is_tweet(d):
                continue

            post = Post(d)


            # legacy = jmespath.search('item.itemContent.tweet_results.result.legacy', d)
            # print(legacy)
            # if not legacy:
            #     print('SKIPPING UNKNOWN TYPE')
            #     continue
            #
            # post = utils.make_post_from_legacy(legacy)
            print(post.date)
            # print(post.get_images())

            for i, img in enumerate(post.get_images()):
                # image_id = img['id_str']
                image_url = img['media_url_https']
                image_ext = utils.get_img_ext(image_url)
                image_url = image_url + f'?format={image_ext}&name=orig'
                image_path = f'{out_dir}/{post.date.strftime("%y%m%d")}-{post.author}-{post.post_id}-{i}.{image_ext}'
                # print(i, image_url, image_path)
                utils.download_file(image_url, image_path, post.date)

            for i, vid in enumerate(post.get_videos()):
                print(vid)

                if 'yout' in post.full_text:
                    print('Found youtube video preview', post.link)
                    continue

                vid_url = utils.get_video_url(vid)
                if vid_url:
                    video_ext = utils.get_video_ext(vid_url)
                    vid_path = f'{out_dir}/{post.date.strftime("%y%m%d")}-{post.author}-{post.post_id}-{i}.{video_ext}'

                    if os.path.exists(vid_path):
                        continue

                    utils.download_file(vid_url, vid_path, post.date, 10, True)


# --- Main Script ---
if __name__ == "__main__":
    name = 'KCON_official'
    run_search('(%23fromis_9)%20(from%3AKCON_official)', name)
    download_file(name)

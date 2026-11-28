import csv
import os
from io import StringIO

import requests
from selenium.webdriver.common.options import PageLoadStrategy

import json
import time

import settings

from selenium import webdriver
from selenium.webdriver import FirefoxProfile
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.firefox.service import Service as FirefoxService
from selenium.webdriver.firefox.options import Options as FirefoxOptions
from webdriver_manager.firefox import GeckoDriverManager

# from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from selenium.common.exceptions import TimeoutException
# from selenium.webdriver.support.ui import WebDriverWait
# from selenium.webdriver.support import expected_conditions as EC
# import time

import time
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains


# --- Configuration ---
SEARCH_QUERY = "\"171129\" fromis_9"  # The text you want to search for

SCROLL_PAUSE_TIME = 5  # How long to wait for new content to load after scroll
MAX_CONSECUTIVE_SCROLLS_WITHOUT_NEW_MATCHES = 2  # Stop if N scrolls yield no new matching tweets
HEADLESS_MODE = False  # Run Chrome in headless mode (True) or with UI (False)

MAX_SESSION = 20
SLEEP_BETWEEN_SEARCH_SEC = 10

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

    # Enable BiDi (mandatory for Firefox preload scripts)
    options.enable_bidi = True

    options.set_capability("pageLoadStrategy", PageLoadStrategy.eager)

    driver = webdriver.Firefox(service=service, options=options)

    # Read hook
    with open("twitter_xhr_hook2.js", "r", encoding="utf-8") as f:
        raw_js = f.read()

    # Wrap your script in a function declaration as required by pin()
    function_declaration = f"() => {{ {raw_js} }}"

    # Pin the script (runs on every new document BEFORE page scripts execute)
    pinned_script = driver.script.pin(function_declaration)

    return driver



def search_twitter_ui(driver, raw_query, timeout=30, latest=False):
    """
    Types the query into Twitter's search box and waits for
    the intercepted API response to populate.

    Returns True when data has loaded, or False if it times out.
    """
    try:
        # 1. Ensure we are on an active page
        if "x.com" not in driver.current_url:
            driver.get("https://x.com/home")
            time.sleep(15.0) # wait for homepage to load

        # 2. Locate the search box
        selector = (
            'input[data-slot="xds-combobox-input"], '
            'input[data-testid="SearchBox_Search_Input"], '
            'input[data-testid="SearchBox_Input"], '
            'input[aria-label="Search query"]'
        )

        print('Finding search box...')
        search_box = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, selector))
        )

        if not search_box:
            print('Failed to find search box?')
            breakpoint()

        # 3. Focus, clear, type, and submit using ActionChains
        print('Typing in search box:', raw_query)
        actions = ActionChains(driver)
        actions.move_to_element(search_box)
        actions.click()
        actions.pause(0.2)
        # Select all and delete previous text
        actions.key_down(Keys.CONTROL).send_keys("a").key_up(Keys.CONTROL)
        actions.send_keys(Keys.BACKSPACE)
        actions.pause(0.1)
        # Type raw query and press Enter
        actions.send_keys(raw_query)
        actions.pause(0.2)
        actions.send_keys(Keys.ENTER)
        actions.perform()

        # 4. Switch to the "Latest" tab if requested/needed
        if latest:
            try:
                latest_tab = WebDriverWait(driver, 5).until(
                    EC.element_to_be_clickable((By.XPATH, "//span[text()='Latest']/ancestor::a"))
                )
                latest_tab.click()
            except Exception:
                pass  # Already on Latest or not clickable yet

        print('Waiting for results...')
        # 5. Poll for results until data arrives or timeout (30s)
        start_time = time.time()
        while time.time() - start_time < timeout:
            # Check if any entries have been captured by the hook
            count = driver.execute_script(
                "return (window.interceptedTwitterData && window.interceptedTwitterData.length) || 0;"
            )
            if count > 0:
                print(f"Loaded successfully! Initially captured {count} initial entries.")
                return True

            time.sleep(0.5)

        print(f"Timed out after {timeout}s waiting for search results to load.")
        return False

    except Exception as e:
        print(f"Error during search execution: {e}")
        return False


def search_twitter(driver, query):
    """Navigates to the Twitter search results page."""
    # encoded_query = quote_plus(query)
    # search_url = f"https://twitter.com/search?q={encoded_query}&src=typed_query&f=live"  # f=live for latest tweets
    search_url = query
    print(f"Navigating to search URL: {search_url}")
    driver.get(search_url)

    # # At the beginning of your script, after driver setup:
    # with open("twitter_xhr_hook2.js", "r") as f:
    #     xhr_hook_script = f.read()
    # driver.execute_script(xhr_hook_script)
    # print('xhr hook?')

    return True

    # if 'search?' in query:
    #     # Wait for tweets to appear (initial load)
    #     try:
    #         WebDriverWait(driver, 20).until(EC.presence_of_element_located((By.CSS_SELECTOR, "[data-testid='tweet']")))
    #         print("Search results page loaded.")
    #         return True
    #     except Exception as e:
    #         breakpoint()
    #         # print(
    #         #     f"Could not load search results or find initial tweets: {e}")  # driver.save_screenshot("search_load_error.png")
    #         return False
    # else:
    #     print('Waiting for 10s')
    #     WebDriverWait(driver, 10)
    #     return True

def parse_search(driver, out_name, search):
    found_tweets = {}  # Use a dictionary with tweet ID as key to store unique tweets

    # success = search_twitter(driver, search)
    success = search_twitter_ui(driver, search)
    if not success:
        print('Failed to search twitter?')
        breakpoint()

    time.sleep(SCROLL_PAUSE_TIME)  # Allow initial content to load

    last_scroll_height = driver.execute_script("return document.body.scrollHeight")

    # Inside your main scrolling loop:
    # ... (scroll down logic) ...
    time.sleep(10)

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

        if last_size != len(data):
            print('NEW DATA', len(data))
            last_size = len(data)

        time.sleep(1)

    with open(f'json/events/{out_name}.json', 'w', encoding='utf-8') as out_file:
        data = driver.execute_script("return window.interceptedTwitterData;")
        json.dump(data, out_file, indent=2)

    if not data:
        breakpoint()
    # print(json.dumps(data))

def get_tsv():
    url = 'https://docs.google.com/spreadsheets/d/e/2PACX-1vRPT5wfb1Eh7r7RqGXJNtXeUhbAlokMvIiZdB6PdAQZoRb4JkwCy5Lw4XylvAwnsr7lmVbqPdPrVsMO/pub?gid=1556948653&single=true&output=tsv'
    response = requests.get(url)
    response.encoding = 'utf-8'
    tsv_data = response.text

    out = []

    reader = csv.reader(StringIO(tsv_data), delimiter='\t')

    headers = next(reader)
    for row in reader:
        elem = {}
        for i, h in enumerate(headers):
            elem[h] = row[i]
        # print(elem)
        out.append(elem)
    return out


member_dict = {
    'SR': '이새롬',
    'HY': '송하영',
    'GY': '장규리',
    'JW': '박지원',
    'JS': '노지선',
    'SY': '이서연',
    'CY': '이채영',
    'NG': '이나경',
    'JH': '백지헌'
}


def get_pending_searches():
    rows = get_tsv()
    rows = sorted(rows, key=lambda r: r['Date'])
    searches = []

    for r in rows:
        date = r['Date']

        if r['Ignored'] == 'y':
            continue

        if len(date) == 0:
            continue

        if int(date) > settings.DATE_CUTOFF:
            continue

        alt_searches = []

        member = r.get('Member', '')
        if member != '':
            members = member.split(',')
            for m in members:
                name = m.strip()
                # link = f'https://x.com/search?q=%28"{date}"%20OR%20"{date}"%29%20%23{member_dict[name]}&f=live'
                link = f'("{date}" OR "20{date}") #{member_dict[name]}'
                # link = f'https://x.com/search?q=%28"{date}"%20OR%20"{date}"%29%20%23{member_dict[name]}'
                file_name = f'{date}.{m}'
                # print(file_name)


                if os.path.exists(f'json/events/{file_name}.json'):
                    continue

                searches.append([link, file_name])
        else:
            link = f'("{date}" OR "20{date}") #fromis_9'
            # link = r['Twitter'] + '&f=live'
            file_name = date

            if os.path.exists(f'json/events/{file_name}.json'):
                continue

            searches.append([link, file_name])
    print('Num pending:', len(searches))
    return searches

def generate_json():

    pending_searches = get_pending_searches()
    if len(pending_searches) == 0:
        print('No pending searches')
        return

    print('Pending searches', len(pending_searches))

    print('Setup Driver')
    driver = setup_driver()

    count = 0
    for link, file_name in pending_searches:
        run_search(driver, link, file_name)

        count += 1
        if count >= MAX_SESSION:
            break

    # for r in rows:
    #     date = r['Date']
    #
    #     if len(date) == 0:
    #         continue
    #
    #     if int(date) > settings.DATE_CUTOFF:
    #         continue
    #
    #     # continue
    #
    #
    #     # link = f'https://x.com/search?q=%22{date}%22%20%23fromis_9'
    #     # print('Parsing', date)
    #
    #     alt_searches = []
    #     member = r.get('Member', '')
    #     if member != '':
    #         members = member.split(',')
    #         for m in members:
    #             name = m.strip()
    #             # 'https://x.com/search?q=(%22260131%22%20OR%20%2220260131%22)%20%23fromis_9&src=typed_query&f=live'
    #             link = f'https://x.com/search?q=%28"{date}"%20OR%20"{date}"%29%20%23{member_dict[name]}&f=live'
    #             # link = f'https://x.com/search?q=%28"{date}"%20OR%20"{date}"%29%20%23{member_dict[name]}'
    #             file_name = f'{date}.{m}'
    #
    #             if os.path.exists(f'json/events/{file_name}.json'):
    #                 continue
    #
    #             run_search(driver, link, file_name)
    #
    #             count += 1
    #             if count >= MAX_SESSION:
    #                 break
    #             # alt_searches.append((alt, m))
    #             # time.sleep(60)
    #     else:
    #         print(r['Twitter'])
    #         if os.path.exists(f'json/events/{date}.json'):
    #             continue
    #
    #         run_search(driver, r['Twitter'] + '&f=live', date)
    #
    #         count += 1
    #         if count >= MAX_SESSION:
    #             break
    #
    #         # run_search(driver, r['Twitter'], date)
    #         # time.sleep(60)

    print('End Search')
    driver.quit()

    # driver.quit()
def run_search(driver, link, file_name):
    print('Parsing', file_name, link)
    parse_search(driver, file_name, link)
    time.sleep(SLEEP_BETWEEN_SEARCH_SEC)


# --- Main Script ---
if __name__ == "__main__":
    # print('Starting')
    generate_json()

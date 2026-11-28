# Tweet JSON pipeline

This describes the tweet-related JSON files, not the database. Paths and commands are relative to the project root. The event and detail captures contain raw X timeline entries; files in `json/parsed` contain normalized post dictionaries.

## Flowchart

```mermaid
flowchart TD
    Search[Event spreadsheet / X search] --> Scraper[twitter_scrape.py + twitter_xhr_hook.js]
    Scraper --> Events[json/events/*.json]
    Events --> PostsWriter[write_posts.py]
    Extra[json2/*.json] --> PostsWriter
    PostsWriter --> Posts[json/parsed/posts.json]
    Posts --> Capture[twt_parse_replies.py + hook + scroll_fast.js]
    Capture -->|scrape_by_author| RawTweets[json/tweets/post_id.json]
    Capture -->|scrape_replies| RawReplies[json/replies/post_id.json]
    RawTweets --> TweetsWriter[write_tweets]
    RawReplies --> RepliesWriter[write_replies]
    Posts -->|event-date lookup| TweetsWriter
    Posts -->|event-date lookup| RepliesWriter
    TweetsWriter --> Tweets[json/parsed/tweets.json]
    RepliesWriter --> Replies[json/parsed/replies.json]
```

`write_tweets()` and `write_replies()` are both in `twt_gather_replies.py`; both use the event-date lookup built from `posts.json`. The flowchart shows data dependencies, not automatic execution.

## Event posts

`twitter_scrape.py` can capture X search timeline entries for events into `json/events`. `write_posts.py` reads those files and the additional captures in `json2`. It derives the event date from each filename, deduplicates by tweet ID, and retains posts that have media, contain the event date in their text, and are not from authors marked invalid in the authors spreadsheet. It overwrites `json/parsed/posts.json`.

## Detail captures

`twt_parse_replies.py` reads `posts.json` to select post links, then uses Firefox and Selenium to visit them. `twitter_xhr_hook.js` collects entries from subsequent `TweetDetail` XHR responses while `scroll_fast.js` scrolls and expands replies. The hook is injected after navigation, so it only sees requests observed after injection. Existing captures are skipped; an empty capture is not written. The configured Firefox profile and an authenticated X session may need adjustment.

- `scrape_by_author(author)` writes `json/tweets/<post_id>.json` for posts by that author. The script currently invokes it for `Syonderella122`.
- `scrape_replies()` writes `json/replies/<post_id>.json` for posts with media and replies, excluding replies to another known post, authors in `invalid.txt`, and two hard-coded accounts. Its entry-point call is commented out.

## Normalized detail files

`twt_gather_replies.py` extracts tweet results from the captured timeline entries and uses IDs from `posts.json` to assign an event date to each capture. If the first eligible tweet cannot be mapped, processing that capture stops.

- `write_tweets()` reads `json/tweets`, excludes authors in `invalid.txt`, and overwrites `json/parsed/tweets.json`.
- `write_replies()` reads `json/replies`, excludes threads whose original author is in `invalid.txt`, keeps media posts by that author, and writes only chains with more than one retained post to `json/parsed/replies.json`.

Each output is a JSON array with fields from `Post.to_dict()` in `twitter_utils.py`: `full_text`, `media`, `post_id`, `date`, `event_date`, `author`, `link`, `replies`, and `reply_to`. When `gather_all_posts_fast()` loads all three parsed files, it deduplicates by post ID and prefers the version with more media; with `skip_replies=True`, it reads only `posts.json`.

## Regeneration

1. Prepare event captures in `json/events` and `json2`, then run `python write_posts.py`.
2. If fresh detail captures are needed, configure the author or enable `scrape_replies()` in `twt_parse_replies.py`, then run `python twt_parse_replies.py`. Existing capture files are not refreshed automatically.
3. Run `python twt_gather_replies.py` to regenerate `tweets.json`. To regenerate `replies.json`, explicitly call `write_replies()` (for example, `python -c "from twt_gather_replies import write_replies; write_replies()"`).

The normalized writers overwrite their respective output files. The detail writers require `posts.json` and their corresponding capture directories to exist.
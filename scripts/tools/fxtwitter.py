from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple, Union
import requests

CursorExtractor = Callable[[Dict[str, Any]], Optional[str]]

DEFAULT_ITEM_KEYS: Tuple[str, ...] = (
    "results",
    "statuses",
    "tweets",
    "users",
    "articles",
    "replies",
    "media",
)


@dataclass
class PaginationConfig:
    """
    Configuration for cursor pagination and incremental syncing.

    :param cursor: Optional explicit cursor to start from.
    :param max_pages: Maximum pages to fetch in this session.
    :param max_items: Maximum items to collect in this session.
    :param delay: Polite delay (in seconds) between consecutive API requests.
    :param stop_on_empty: Stop if a page returns an empty list.
    :param deduplicate: Ensure IDs are unique within the archive.
    :param resume: Auto-load existing {handle}_all.json checkpoint.
    :param sync_mode: 'auto' (catch-up new items if completed, resume if incomplete),
                      'update' (only fetch new entries until duplicate),
                      'backfill' (continue older history from last cursor).
    """
    cursor: Optional[str] = None
    max_pages: Optional[int] = None
    max_items: Optional[int] = None
    delay: float = 0.5
    stop_on_empty: bool = True
    deduplicate: bool = True
    resume: bool = True
    sync_mode: str = "auto"
    items_key: Optional[str] = None
    cursor_extractor: Optional[CursorExtractor] = None


class FxAPIError(Exception):
    """Base exception for FxTwitter API errors."""

    def __init__(self, status_code: int, message: str, response_data: Any = None):
        super().__init__(f"HTTP {status_code}: {message}")
        self.status_code = status_code
        self.message = message
        self.response_data = response_data


class FxTwitterClient:
    """Python client for FxEmbed Twitter/FixTweet API v2 with incremental syncing."""

    BASE_DIR: Path = Path("fxtwitter")

    SUBDIRS: Dict[str, str] = {
        "tweets": "tweets",
        "conversations": "conversations",
        "threads": "threads",
        "reposters": "reposters",
        "quotes": "quotes",
        "profiles": "profiles",
        "statuses": "statuses",
        "articles": "articles",
        "about": "about",
        "media": "media",
        "followers": "followers",
        "following": "following",
        "trends": "trends",
        "searches": "searches",
        "typeahead": "typeahead",
    }

    def __init__(
        self,
        base_url: str = "https://api.fxtwitter.com",
        base_dir: Optional[Union[str, Path]] = None,
        timeout: int = 15,
        session: Optional[requests.Session] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.base_dir = Path(base_dir) if base_dir else self.BASE_DIR
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/json",
                "User-Agent": "FxTwitterPythonClient/2.1",
            }
        )
        self._init_directories()

    def _init_directories(self) -> None:
        for subdir in self.SUBDIRS.values():
            (self.base_dir / subdir).mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _sanitize_filename(name: str) -> str:
        sanitized = re.sub(r'[\\/*?:"<>|@\s]+', "_", name)
        return sanitized.strip("_") or "unnamed"

    def _save_json(self, category: str, filename: str, data: Any) -> Path:
        """Atomically write JSON data to avoid corruption on unexpected exit."""
        target_dir = self.base_dir / self.SUBDIRS.get(category, category)
        target_dir.mkdir(parents=True, exist_ok=True)

        if not filename.endswith(".json"):
            filename = f"{filename}.json"

        target_path = target_dir / filename
        temp_path = target_path.with_suffix(".tmp")

        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        temp_path.replace(target_path)
        return target_path

    def _load_json(self, category: str, filename: str) -> Optional[Any]:
        if not filename.endswith(".json"):
            filename = f"{filename}.json"
        target_path = self.base_dir / self.SUBDIRS.get(category, category) / filename
        if target_path.exists():
            with open(target_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return None

    def _request(
        self,
        method: str,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        category: Optional[str] = None,
        save_filename: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Perform HTTP request. Only saves single API responses if save_filename is given."""
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        clean_params = {k: v for k, v in (params or {}).items() if v is not None}

        try:
            response = self.session.request(
                method=method,
                url=url,
                params=clean_params,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise FxAPIError(0, f"Network request failed: {exc}") from exc

        if not response.ok:
            try:
                err_data = response.json()
            except ValueError:
                err_data = response.text
            raise FxAPIError(response.status_code, response.reason, err_data)

        data = response.json()

        # Save single non-paginated API calls if explicit filename provided
        if category and save_filename:
            self._save_json(category, save_filename, data)

        return data

    # ==========================================
    # Pagination Helpers & Sync Engine
    # ==========================================

    @staticmethod
    def _extract_cursor(page: Dict[str, Any]) -> Optional[str]:
        cursor = page.get("cursor")
        if isinstance(cursor, dict):
            next_cursor = cursor.get("bottom") or cursor.get("next")
            return next_cursor if isinstance(next_cursor, str) and next_cursor else None
        if isinstance(cursor, str) and cursor:
            return cursor

        next_cursor = page.get("next_cursor")
        if isinstance(next_cursor, str) and next_cursor:
            return next_cursor

        return None

    @staticmethod
    def _locate_items(
        page: Dict[str, Any],
        items_key: Optional[str] = None,
        candidate_keys: Tuple[str, ...] = DEFAULT_ITEM_KEYS,
        allow_missing: bool = False,
    ) -> Tuple[Optional[str], List[Any]]:
        if items_key is not None:
            items = page.get(items_key)
            if items is None:
                return items_key, []
            if not isinstance(items, list):
                raise ValueError(f"Expected list at '{items_key}', got {type(items).__name__}.")
            return items_key, items

        for key in candidate_keys:
            value = page.get(key)
            if isinstance(value, list):
                return key, value

        if allow_missing:
            return None, []

        raise ValueError(f"Could not locate items list in response keys {list(page.keys())}.")

    def _sync_stream(
        self,
        category: str,
        target_name: str,
        fetch_fn: Callable[..., Dict[str, Any]],
        *args: Any,
        config: Optional[PaginationConfig] = None,
        candidate_keys: Tuple[str, ...] = DEFAULT_ITEM_KEYS,
        **kwargs: Any,
    ) -> List[Dict[str, Any]]:
        """
        Core synchronization engine for cursor-paginated endpoints:
        1. If incomplete: resumes older history from last_cursor.
        2. If completed: starts at top and checks for newer items, exiting upon hitting duplicate IDs.
        3. Only saves into '{target}_all.json' (no intermediate cursor dumps).
        """
        cfg = config or PaginationConfig()
        clean_target = self._sanitize_filename(str(target_name))
        archive_name = f"{clean_target}_all"

        saved_state = self._load_json(category, archive_name) if cfg.resume else None
        existing_items: List[Dict[str, Any]] = []
        is_completed = False
        last_cursor: Optional[str] = None
        pages_previously_fetched = 0

        if saved_state and isinstance(saved_state, dict):
            existing_items = saved_state.get("items", [])
            meta = saved_state.get("meta", {})
            is_completed = meta.get("completed", False)
            last_cursor = meta.get("last_cursor")
            pages_previously_fetched = meta.get("pages_fetched", 0)

        # Build existing ID set for instant O(1) duplicate checks
        existing_ids: Set[str] = {
            str(it["id"]) for it in existing_items if isinstance(it, dict) and "id" in it
        }

        # Determine sync mode
        mode = cfg.sync_mode
        if mode == "auto":
            mode = "update" if (is_completed and not cfg.cursor) else "backfill"

        get_cursor = cfg.cursor_extractor or self._extract_cursor
        pages_session = 0

        def save_archive(completed_flag: bool, cursor_val: Optional[str]) -> None:
            state = {
                "meta": {
                    "category": category,
                    "target": target_name,
                    "completed": completed_flag,
                    "last_cursor": cursor_val,
                    "pages_fetched": pages_previously_fetched + pages_session,
                    "total_items": len(existing_items),
                    "last_updated": datetime.now(timezone.utc).isoformat(),
                },
                "items": existing_items,
            }
            self._save_json(category, archive_name, state)

        # -------------------------------------------------------------
        # Mode 1: Update / Catch-up (Newer entries down to duplicate)
        # -------------------------------------------------------------
        if mode == "update":
            print(f"[{category}] Archive for '{target_name}' is complete ({len(existing_items)} items). Checking for new entries...")
            current_cursor = cfg.cursor
            new_items_collected: List[Dict[str, Any]] = []
            hit_duplicate = False

            try:
                while True:
                    if cfg.max_pages and pages_session >= cfg.max_pages:
                        break
                    if pages_session > 0 and cfg.delay > 0:
                        time.sleep(cfg.delay)

                    page = fetch_fn(*args, cursor=current_cursor, **kwargs)
                    pages_session += 1

                    _, items = self._locate_items(
                        page, items_key=cfg.items_key, candidate_keys=candidate_keys, allow_missing=True
                    )
                    next_cursor = get_cursor(page)

                    if not items:
                        break

                    for it in items:
                        item_id = str(it.get("id")) if isinstance(it, dict) and "id" in it else None
                        if item_id and item_id in existing_ids:
                            # Hit a duplicate entry! Stop pagination immediately.
                            hit_duplicate = True
                            break
                        new_items_collected.append(it)
                        if item_id:
                            existing_ids.add(item_id)
                        if cfg.max_items and len(new_items_collected) >= cfg.max_items:
                            break

                    if hit_duplicate:
                        print(f"[{category}] Reached existing duplicate entry. Finished checking.")
                        break

                    if not next_cursor:
                        break
                    current_cursor = next_cursor

            except KeyboardInterrupt:
                print(f"\n[Interrupted] Saving new entries gathered so far...")

            if new_items_collected:
                print(f"[{category}] Found {len(new_items_collected)} new entries. Prepending to archive.")
                existing_items = new_items_collected + existing_items
                save_archive(completed_flag=True, cursor_val=last_cursor)
            else:
                print(f"[{category}] No new entries. Archive is already up to date.")

            return existing_items

        # -------------------------------------------------------------
        # Mode 2: Backfill / Resume (Older history down to bottom)
        # -------------------------------------------------------------
        current_cursor = cfg.cursor or last_cursor
        print(f"[{category}] Resuming '{target_name}' backfill from cursor: {current_cursor}...")

        try:
            while True:
                if cfg.max_pages and pages_session >= cfg.max_pages:
                    save_archive(completed_flag=False, cursor_val=current_cursor)
                    break

                if cfg.max_items and len(existing_items) >= cfg.max_items:
                    save_archive(completed_flag=False, cursor_val=current_cursor)
                    break

                if pages_session > 0 and cfg.delay > 0:
                    time.sleep(cfg.delay)

                page = fetch_fn(*args, cursor=current_cursor, **kwargs)
                pages_session += 1

                _, new_items = self._locate_items(
                    page, items_key=cfg.items_key, candidate_keys=candidate_keys, allow_missing=True
                )
                next_cursor = get_cursor(page)

                # Append items with ID deduplication
                for it in new_items:
                    item_id = str(it.get("id")) if isinstance(it, dict) and "id" in it else None
                    if cfg.deduplicate and item_id:
                        if item_id in existing_ids:
                            continue
                        existing_ids.add(item_id)
                    existing_items.append(it)

                is_terminal = (cfg.stop_on_empty and not new_items) or not next_cursor

                # Update the {target}_all.json after each page
                save_archive(completed_flag=is_terminal, cursor_val=next_cursor)

                if is_terminal:
                    print(f"[{category}] Reached end of historical timeline for '{target_name}'. Marked as complete.")
                    break

                current_cursor = next_cursor

        except KeyboardInterrupt:
            print(f"\n[Interrupted] Saved progress ({len(existing_items)} total items) to '{archive_name}.json'.")
            save_archive(completed_flag=False, cursor_val=current_cursor)

        return existing_items

    # ==========================================
    # Posts & Threads
    # ==========================================

    def get_post(self, post_id: Union[str, int]) -> Dict[str, Any]:
        """GET /2/status/{id} - Fetch single post and save to tweets/{id}.json."""
        clean_id = self._sanitize_filename(str(post_id))
        return self._request(
            "GET",
            f"/2/status/{post_id}",
            category="tweets",
            save_filename=f"{clean_id}.json",
        )

    def get_reposters(
        self, post_id: Union[str, int], cursor: Optional[str] = None
    ) -> Dict[str, Any]:
        """GET /2/status/{id}/reposts - Single raw request (no per-cursor file written)."""
        return self._request("GET", f"/2/status/{post_id}/reposts", params={"cursor": cursor})

    def get_all_reposters(
        self, post_id: Union[str, int], config: Optional[PaginationConfig] = None
    ) -> List[Dict[str, Any]]:
        """Gather reposters into reposters/{id}_all.json with incremental sync."""
        return self._sync_stream(
            "reposters",
            str(post_id),
            self.get_reposters,
            post_id,
            config=config,
            candidate_keys=("results", "users"),
        )

    def get_quotes(
        self, post_id: Union[str, int], cursor: Optional[str] = None
    ) -> Dict[str, Any]:
        """GET /2/status/{id}/quotes - Single raw request (no per-cursor file written)."""
        return self._request("GET", f"/2/status/{post_id}/quotes", params={"cursor": cursor})

    def get_all_quotes(
        self, post_id: Union[str, int], config: Optional[PaginationConfig] = None
    ) -> List[Dict[str, Any]]:
        """Gather quotes into quotes/{id}_all.json with incremental sync."""
        return self._sync_stream(
            "quotes",
            str(post_id),
            self.get_quotes,
            post_id,
            config=config,
            candidate_keys=("results", "statuses", "tweets"),
        )

    def get_thread(self, post_id: Union[str, int]) -> Dict[str, Any]:
        """GET /2/thread/{id} - Get unrolled thread and save to threads/{id}.json."""
        clean_id = self._sanitize_filename(str(post_id))
        return self._request(
            "GET",
            f"/2/thread/{post_id}",
            category="threads",
            save_filename=f"{clean_id}.json",
        )

    def get_conversation(
        self, post_id: Union[str, int], cursor: Optional[str] = None
    ) -> Dict[str, Any]:
        """GET /2/conversation/{id} - Single raw request (no per-cursor file written)."""
        return self._request("GET", f"/2/conversation/{post_id}", params={"cursor": cursor})

    def get_all_conversation(
        self, post_id: Union[str, int], config: Optional[PaginationConfig] = None
    ) -> Dict[str, Any]:
        """
        Gather unrolled thread + all replies into conversations/{id}_all.json.
        Exits when duplicate replies are hit or when all replies are exhausted.
        """
        cfg = config or PaginationConfig()
        clean_id = self._sanitize_filename(str(post_id))
        archive_name = f"{clean_id}_all"

        saved_state = self._load_json("conversations", archive_name) if cfg.resume else None
        combined: Dict[str, Any] = {}
        all_replies: List[Dict[str, Any]] = []
        is_completed = False
        last_cursor: Optional[str] = None

        if saved_state and isinstance(saved_state, dict):
            combined = saved_state.get("data", {})
            all_replies = combined.get("replies", [])
            meta = saved_state.get("meta", {})
            is_completed = meta.get("completed", False)
            last_cursor = meta.get("last_cursor")

        existing_ids: Set[str] = {
            str(r["id"]) for r in all_replies if isinstance(r, dict) and "id" in r
        }

        # If already completed and user re-runs, check if there are new replies
        current_cursor = cfg.cursor if cfg.cursor else (None if is_completed else last_cursor)
        pages_session = 0
        get_cursor = cfg.cursor_extractor or self._extract_cursor
        reply_key = cfg.items_key
        new_replies: List[Dict[str, Any]] = []

        def save_state(completed_flag: bool, cursor_val: Optional[str]) -> None:
            if reply_key:
                combined[reply_key] = all_replies
            else:
                combined["replies"] = all_replies

            payload = {
                "meta": {
                    "post_id": str(post_id),
                    "completed": completed_flag,
                    "last_cursor": cursor_val,
                    "total_replies": len(all_replies),
                    "last_updated": datetime.now(timezone.utc).isoformat(),
                },
                "data": combined,
            }
            self._save_json("conversations", archive_name, payload)

        try:
            while True:
                if cfg.max_pages and pages_session >= cfg.max_pages:
                    save_state(completed_flag=False, cursor_val=current_cursor)
                    break

                if pages_session > 0 and cfg.delay > 0:
                    time.sleep(cfg.delay)

                page = self.get_conversation(post_id, cursor=current_cursor)
                pages_session += 1

                if not combined:
                    combined = dict(page)

                found_key, batch_replies = self._locate_items(
                    page, items_key=reply_key, candidate_keys=("replies", "results"), allow_missing=True
                )
                if found_key:
                    reply_key = found_key

                next_cursor = get_cursor(page)
                hit_duplicate = False

                for r in batch_replies:
                    rid = str(r.get("id")) if isinstance(r, dict) and "id" in r else None
                    if rid and rid in existing_ids:
                        if is_completed:
                            hit_duplicate = True
                            break
                        continue
                    if is_completed:
                        new_replies.append(r)
                    else:
                        all_replies.append(r)
                    if rid:
                        existing_ids.add(rid)

                if hit_duplicate:
                    break

                is_done = (cfg.stop_on_empty and not batch_replies) or not next_cursor
                if not is_completed:
                    save_state(completed_flag=is_done, cursor_val=next_cursor)

                if is_done:
                    break
                current_cursor = next_cursor

        except KeyboardInterrupt:
            print(f"\n[Interrupted] Saved conversation replies to '{archive_name}.json'.")
            save_state(completed_flag=False, cursor_val=current_cursor)

        if is_completed and new_replies:
            all_replies = new_replies + all_replies
            save_state(completed_flag=True, cursor_val=last_cursor)

        return combined

    # ==========================================
    # Profiles & User Data
    # ==========================================

    def get_profile(self, handle: str) -> Dict[str, Any]:
        """GET /2/profile/{handle} - Saved to profiles/{handle}.json."""
        clean_h = self._sanitize_filename(handle.lstrip("@"))
        return self._request(
            "GET",
            f"/2/profile/{clean_h}",
            category="profiles",
            save_filename=f"{clean_h}.json",
        )

    def get_user_about(self, handle: str) -> Dict[str, Any]:
        """GET /2/profile/{handle}/about - Saved to about/{handle}.json."""
        clean_h = self._sanitize_filename(handle.lstrip("@"))
        return self._request(
            "GET",
            f"/2/profile/{clean_h}/about",
            category="about",
            save_filename=f"{clean_h}.json",
        )

    def get_user_statuses(
        self, handle: str, cursor: Optional[str] = None
    ) -> Dict[str, Any]:
        """GET /2/profile/{handle}/statuses - Raw page request."""
        clean_h = self._sanitize_filename(handle.lstrip("@"))
        return self._request("GET", f"/2/profile/{clean_h}/statuses", params={"cursor": cursor})

    def get_all_user_statuses(
        self, handle: str, config: Optional[PaginationConfig] = None
    ) -> List[Dict[str, Any]]:
        """Gather statuses into statuses/{handle}_all.json with duplicate exit."""
        return self._sync_stream(
            "statuses",
            handle.lstrip("@"),
            self.get_user_statuses,
            handle,
            config=config,
            candidate_keys=("results", "statuses", "tweets"),
        )

    def get_user_articles(
        self, handle: str, cursor: Optional[str] = None
    ) -> Dict[str, Any]:
        """GET /2/profile/{handle}/articles - Raw page request."""
        clean_h = self._sanitize_filename(handle.lstrip("@"))
        return self._request("GET", f"/2/profile/{clean_h}/articles", params={"cursor": cursor})

    def get_all_user_articles(
        self, handle: str, config: Optional[PaginationConfig] = None
    ) -> List[Dict[str, Any]]:
        """Gather articles into articles/{handle}_all.json with duplicate exit."""
        return self._sync_stream(
            "articles",
            handle.lstrip("@"),
            self.get_user_articles,
            handle,
            config=config,
            candidate_keys=("results", "articles", "statuses", "tweets"),
        )

    def get_user_media(
        self, handle: str, cursor: Optional[str] = None
    ) -> Dict[str, Any]:
        """GET /2/profile/{handle}/media - Raw page request."""
        clean_h = self._sanitize_filename(handle.lstrip("@"))
        return self._request("GET", f"/2/profile/{clean_h}/media", params={"cursor": cursor})

    def get_all_user_media(
        self, handle: str, config: Optional[PaginationConfig] = None
    ) -> List[Dict[str, Any]]:
        """Gather media into media/{handle}_all.json with duplicate exit."""
        return self._sync_stream(
            "media",
            handle.lstrip("@"),
            self.get_user_media,
            handle,
            config=config,
            candidate_keys=("results", "media", "statuses", "tweets"),
        )

    def get_followers(
        self, handle: str, cursor: Optional[str] = None
    ) -> Dict[str, Any]:
        """GET /2/profile/{handle}/followers - Raw page request."""
        clean_h = self._sanitize_filename(handle.lstrip("@"))
        return self._request("GET", f"/2/profile/{clean_h}/followers", params={"cursor": cursor})

    def get_all_followers(
        self, handle: str, config: Optional[PaginationConfig] = None
    ) -> List[Dict[str, Any]]:
        """Gather followers into followers/{handle}_all.json."""
        return self._sync_stream(
            "followers",
            handle.lstrip("@"),
            self.get_followers,
            handle,
            config=config,
            candidate_keys=("results", "users"),
        )

    def get_following(
        self, handle: str, cursor: Optional[str] = None
    ) -> Dict[str, Any]:
        """GET /2/profile/{handle}/following - Raw page request."""
        clean_h = self._sanitize_filename(handle.lstrip("@"))
        return self._request("GET", f"/2/profile/{clean_h}/following", params={"cursor": cursor})

    def get_all_following(
        self, handle: str, config: Optional[PaginationConfig] = None
    ) -> List[Dict[str, Any]]:
        """Gather following accounts into following/{handle}_all.json."""
        return self._sync_stream(
            "following",
            handle.lstrip("@"),
            self.get_following,
            handle,
            config=config,
            candidate_keys=("results", "users"),
        )

    # ==========================================
    # Trends & Search
    # ==========================================

    def get_trends(self) -> Dict[str, Any]:
        """GET /2/trends - Saved to trends/trends_{timestamp}.json."""
        ts = int(time.time())
        return self._request(
            "GET",
            "/2/trends",
            category="trends",
            save_filename=f"trends_{ts}.json",
        )

    def search_posts(self, query: str, cursor: Optional[str] = None) -> Dict[str, Any]:
        """GET /2/search - Raw search page request."""
        return self._request("GET", "/2/search", params={"q": query, "cursor": cursor})

    def search_all_posts(
        self, query: str, config: Optional[PaginationConfig] = None
    ) -> List[Dict[str, Any]]:
        """Gather search posts into searches/posts_{query}_all.json."""
        return self._sync_stream(
            "searches",
            f"posts_{query}",
            self.search_posts,
            query,
            config=config,
            candidate_keys=("results", "statuses", "tweets"),
        )

    def search_users(self, query: str, cursor: Optional[str] = None) -> Dict[str, Any]:
        """GET /2/search/users - Raw user search page request."""
        return self._request("GET", "/2/search/users", params={"q": query, "cursor": cursor})

    def search_all_users(
        self, query: str, config: Optional[PaginationConfig] = None
    ) -> List[Dict[str, Any]]:
        """Gather search users into searches/users_{query}_all.json."""
        return self._sync_stream(
            "searches",
            f"users_{query}",
            self.search_users,
            query,
            config=config,
            candidate_keys=("results", "users"),
        )

    def get_typeahead(self, query: str) -> Dict[str, Any]:
        """GET /2/typeahead - Saved to typeahead/{query}.json."""
        clean_q = self._sanitize_filename(query)
        return self._request(
            "GET",
            "/2/typeahead",
            params={"text": query},
            category="typeahead",
            save_filename=f"{clean_q}.json",
        )

if __name__ == '__main__':
    client = FxTwitterClient(base_dir="json/fxtwitter")

    # # 1. Single API call (automatically saved to fxtwitter/tweets/20.json)
    # post = client.get_post("20")
    # print("Tweet fetched and saved.")

    # 2. Configured pagination
    config = PaginationConfig(
        delay=10.0,  # 1-second delay between pages
    )

    accounts = ['eoeowlgnlqks', 'dukjil_chaeng']

    # search_account('byfromis_9')
    # search_account('eoeowlgnlqks')
    # search_account('chaengmorning')
    # search_account('imserioushoney')
    # search_account('lonerom0107')
    # search_account('heonjiBaek0417')


    try:
        print(client.get_post('1983913056091439207'))
        # print(client.get_post('2106373930923573542'))
        # print(client.get_user_media('eoeowlgnlqks'))
        # client.get_all_user_media('eoeowlgnlqks', config=config)
        # client.get_all_user_media('realfromis_9', config=config)
        # print(client.get_user_articles('realfromis_9'))

        # statuses = client.get_all_user_statuses("hiddenflover", config=config)
        # print(f"Total statuses retrieved: {len(statuses)}")
    except FxAPIError as e:
        print(e)

    # 3. Resumable gather
    # If you press Ctrl+C while this is running, its state is already saved.
    # Re-running this exact line will pick up from the last saved cursor.

    # # 4. Thread and conversation gathering
    # conversation = client.get_all_conversation("20", config=PaginationConfig(delay=0.5))
    # print("Conversation root and replies gathered.")
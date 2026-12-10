from datetime import datetime, timezone
from enum import IntEnum
import re
import unicodedata

import jmespath
from pydantic import BaseModel, Field, computed_field, field_validator, model_validator

from scripts.twitter.twitter_utils import get_img_ext


# ---------------------------------------------------------------------------
# Utility functions
# ---------------------------------------------------------------------------

def get_typename(data: dict) -> str:
    content = data.get("content", {})
    tweet_type = content.get("__typename") or data.get("__typename", "Unknown")
    return tweet_type


def first_match(data: dict, *paths: str, default=None):
    """Try multiple JMESPath expressions in order and return the first non-None match."""
    for path in paths:
        val = jmespath.search(path, data)
        if val is not None:
            return val
    return default


def is_tweet(data: dict) -> bool:
    if not isinstance(data, dict):
        return False

    # Handle flattened/custom wrapper with a nested "raw" tweet
    if "raw" in data and isinstance(data["raw"], dict):
        return is_tweet(data["raw"])

    content = data.get("content", {})
    tweet_type = content.get("__typename") or data.get("__typename")

    match tweet_type:
        case "TimelineTimelineItem":
            content_content = content.get("itemContent") or content.get("content") or {}
            result = content_content.get("tweet_results", {}).get("result", {})
            return bool(result)
        case "Tweet":
            legacy = data.get("legacy", {})
            details = data.get("details", {})
            return (
                ("full_text" in legacy)
                or ("full_text" in details)
                or ("full_text" in data)
            )
        case "TweetWithVisibilityResults":
            return bool(data.get("tweet", {}))
        case _:
            # Flattened reply format without typename
            return "id" in data and ("text" in data or "username" in data)

    return False

def is_retweet(data: dict) -> bool:
    return (
        first_match(
            data,
            "content.itemContent.tweet_results.result.tweet.legacy.retweeted_status_result",
            "content.itemContent.tweet_results.result.legacy.retweeted_status_result",
            "content.content.tweet_results.result.tweet.legacy.retweeted_status_result",
            "content.content.tweet_results.result.legacy.retweeted_status_result",
            "content.content.tweet_results.result.tweet.retweeted_status_result",
            "content.content.tweet_results.result.retweeted_status_result",
            "tweet.legacy.retweeted_status_result",
            "legacy.retweeted_status_result",
            "retweeted_status_result",
        )
        is not None
    )


def get_tags(post: "Post2") -> list[str]:
    pattern = r"(#[\w\uAC00-\uD7A3]+)"
    matches = re.findall(pattern, post.full_text)
    return [m for m in matches if not m.removeprefix("#").isdigit()]


def write_all_tags(posts_by_event: dict, path: str) -> None:
    out = set()
    for ps in posts_by_event.values():
        for p in ps:
            for t in get_tags(p):
                out.add(t.removeprefix("#"))

    with open(path, "w", encoding="utf-8") as tag_file:
        tag_file.write("# Tags\n\n[TAGS]\n")
        tag_file.write("\n".join(sorted(out)))


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

class MediaItem(BaseModel):
    media_id: str = ""
    type: str
    url: str = ""
    media_url_https: str
    expanded_url: str | None = None
    video_info: dict | None = None
    source_status_id_str: str | None = None
    source_user_id_str: str | None = None
    online_url: str | None = None
    small_url: str | None = None
    use_online: bool = False

    def get_best_video_url(self) -> str | None:
        if self.online_url:
           return self.online_url

        if not self.video_info:
            return None

        best_url = None
        largest_bitrate = -1
        for v in self.video_info.get("variants", []):
            if v.get("content_type") == "video/mp4":
                bitrate = int(v.get("bitrate", 0))
                if bitrate > largest_bitrate:
                    largest_bitrate = bitrate
                    best_url = v.get("url")
        return best_url

    def get_img_ext(self) -> str:
        return self.media_url_https.rsplit("?", 1)[0].rsplit(".", 1)[-1]

    def get_twt_base_url(self) -> str:
        split = self.media_url_https.rsplit('.', maxsplit=1)
        return split[0]

    def get_hq_img_url(self) -> str:
        if self.use_online:
            return self.online_url if self.online_url else ''

        base_url = self.get_twt_base_url()
        return base_url + f'?format={self.get_img_ext()}&name=orig'

    def get_small_img_url(self) -> str:
        if self.use_online:
            if self.small_url:
                return self.small_url

            if self.online_url:
                return self.online_url

            return ''

        base_url = self.get_twt_base_url()
        return base_url + '?format=jpg&name=medium'

    def get_video_ext(self) -> str:
        return self.media_url_https.rsplit("?", 1)[0].rsplit(".", 1)[-1]

    def get_expanded_info(self) -> dict | None:
        if not self.expanded_url:
            return None
        match = re.search(r"(?:x\.com|twitter\.com)/([^/]+)/status/(\d+)", self.expanded_url)
        if match:
            return {"author": match.group(1), "post_id": match.group(2)}
        return None

    def get_extension(self) -> str:
        """Returns the appropriate extension depending on media type."""
        if self.type in ("video", "animated_gif"):
            return self.get_video_ext()
        return self.get_img_ext()

    def is_valid_media(self):
        if self.use_online:
            return self.online_url

        return True


class UrlEntity(BaseModel):
    url: str
    expanded_url: str


class PostType(IntEnum):
    ORIGINAL = 0
    TWEET = 1
    REPLY = 2


class Post2(BaseModel):
    post_id: str
    post_type: PostType
    full_text: str
    author: str
    author_deleted: bool = False
    author_private: bool = False
    author_ignored: bool = False
    date: datetime
    event_date: str | None = None
    media: list[MediaItem] = Field(default_factory=list)
    urls: list[UrlEntity] = Field(default_factory=list)
    replies: int | None = None
    reply_to: str | None = None

    @computed_field
    @property
    def link(self) -> str:
        return f"https://x.com/{self.author}/status/{self.post_id}"

    # -----------------------------------------------------------------------
    # Automatically generate local filename as media_id
    # -----------------------------------------------------------------------
    @model_validator(mode="after")
    def assign_local_media_ids(self) -> "Post2":
        """Fills media_id with the local filename matching download_media.py convention:

        {author}-{post_id}-{index}.{ext}
        """
        for i, item in enumerate(self.media):
            ext = item.get_extension()
            item.media_id = f"{self.author}-{self.post_id}-{i}.{ext}"
        return self

    @field_validator("date", mode="before")
    @classmethod
    def parse_twitter_or_iso_date(cls, v):
        if isinstance(v, datetime):
            return v
        # Support millisecond or second epoch timestamps (new format created_at_ms)
        if isinstance(v, (int, float)):
            if v > 1e11:  # Milliseconds
                return datetime.fromtimestamp(v / 1000, tz=timezone.utc)
            return datetime.fromtimestamp(v, tz=timezone.utc)
        if isinstance(v, str):
            if v.isdigit():
                ts = int(v)
                if ts > 1e11:
                    return datetime.fromtimestamp(ts / 1000, tz=timezone.utc)
                return datetime.fromtimestamp(ts, tz=timezone.utc)
            try:
                return datetime.fromisoformat(v)
            except ValueError:
                return datetime.strptime(v, "%a %b %d %H:%M:%S %z %Y")
        raise ValueError(f"Unsupported date format: {v}")

    # -----------------------------------------------------------------------
    # Constructors
    # -----------------------------------------------------------------------

    @classmethod
    def from_json_list(cls, data_list: list[dict], post_type: PostType, event_date: str | None = None) -> list["Post2"]:
        posts = []
        for elem in data_list:
            content = elem.get("content", {})
            if content.get("__typename") == "TimelineTimelineModule":
                for item in content.get("items", []):
                    result = first_match(
                        item,
                        "item.itemContent.tweet_results.result",
                        "item.content.tweet_results.result",
                        "content.tweet_results.result",
                    )
                    if not result:
                        continue
                    if post := cls.from_raw_json(result, post_type, event_date):
                        posts.append(post)
            else:
                if post := cls.from_raw_json(elem, post_type, event_date):
                    posts.append(post)

        return posts

    @classmethod
    def from_raw_json(cls, data: dict, post_type: PostType, event_date: str | None = None) -> "Post2 | None":
        if not is_tweet(data):
            return None

        # Resolve result object (supports raw wrapper, timeline nesting, or flat dict)
        result = first_match(
            data,
            "raw",
            "content.itemContent.tweet_results.result.tweet",
            "content.itemContent.tweet_results.result",
            "content.content.tweet_results.result.tweet",
            "content.content.tweet_results.result",
            "tweet",
            default=data,
        )

        full_text = first_match(
            result,
            "legacy.full_text",
            "details.full_text",
            "full_text",
            "text",
        )
        if not full_text:
            return None

        # Extract post_id
        post_id = None
        entry_id = data.get("entryId") or data.get("entry_id")
        if entry_id:
            parts = str(entry_id).split("-")
            if len(parts) > 1:
                post_id = parts[1]

        if not post_id:
            post_id = first_match(
                result,
                "rest_id",
                "id",
                "edit_control.edit_tweet_ids[0]",
                "edit_control.edit_control_initial.edit_tweet_ids[0]",
                "id_str",
                "post_id",
            ) or data.get("id")

        if not post_id:
            raise ValueError("Could not find post_id in JSON data")

        # Extract author handle (prioritize screen_name/username over display name)
        author = first_match(
            result,
            "core.user_results.result.core.screen_name",
            "core.user_results.result.legacy.screen_name",
            "username",
        ) or data.get("username")

        if not author:
            expanded = first_match(
                result,
                "legacy.extended_entities.media[0].expanded_url",
                "media_entities2[0].expanded_url",
            )
            if expanded:
                author = expanded.split("/")[3]

        # Extract media & URLs
        media = first_match(
            result,
            "media_entities2",
            "legacy.extended_entities.media",
            "legacy.entities.media",
            "extended_entities.media",
            "entities.media",
            "media",
            default=[],
        )

        urls = first_match(
            result,
            "url_entities",
            "legacy.entities.urls",
            "legacy.entities.url.urls",
            "entities.urls",
            "urls",
            default=[],
        )

        date = first_match(
            result,
            "details.created_at_ms",
            "legacy.created_at",
            "legacy.date",
            "created_at",
            "date",
        ) or data.get("created_at")

        replies = first_match(
            result,
            "counts.reply_count",
            "legacy.reply_count",
            "legacy.replies",
            "replies",
        ) or data.get("replies")

        # 1. Check all direct parent tweet ID fields across both result and outer data
        reply_to = first_match(
            result,
            "legacy.in_reply_to_status_id_str",
            "details.in_reply_to_status_id_str",
            "in_reply_to_status_id_str",
            "in_reply_to_status_id",
            "in_reply_to_tweet_id",
            "inReplyToTweetId",
            "legacy.reply_to",
            "reply_to",
            "replyTo",
        ) or first_match(
            data,
            "in_reply_to_status_id_str",
            "in_reply_to_status_id",
            "in_reply_to_tweet_id",
            "inReplyToTweetId",
            "in_reply_to",
            "reply_to",
            "replyTo",
            "parent_id",
        )

        # 2. Fallback: If not found, check if part of a conversation thread
        # When conversation_id != post_id, the tweet is replying to that conversation thread
        if not reply_to:
            conversation_id = first_match(
                result,
                "legacy.conversation_id_str",
                "details.conversation_id_str",
                "conversation_id_str",
                "conversation_id",
            ) or first_match(
                data,
                "conversation_id_str",
                "conversation_id",
                "conversationId",
            )
            if conversation_id and str(conversation_id) != str(post_id):
                reply_to = str(conversation_id)

        return cls(
            post_id=str(post_id),
            post_type=post_type,
            full_text=full_text,
            author=author,
            date=date,
            event_date=event_date,
            media=media,
            urls=urls,
            replies=replies,
            reply_to=reply_to,
        )
    @classmethod
    def from_result(
        cls,
        result: dict,
        event_date: str | None = None,
        ignore_edited: bool = True,
    ) -> "Post2 | None":
        if not is_tweet(result):
            return None

        if result.get("__typename") == "TweetWithVisibilityResults" and "tweet" in result:
            result = result["tweet"]
        elif result.get("__typename") != "Tweet":
            return None

        tweet_ids = first_match(result, "edit_control.edit_tweet_ids")
        if not tweet_ids:
            if ignore_edited:
                return None
            tweet_ids = first_match(
                result,
                "edit_control.edit_control_initial.edit_tweet_ids",
                default=[],
            )

        post_id = tweet_ids[0] if tweet_ids else result.get("rest_id")
        if not post_id:
            return None

        full_text = first_match(result, "legacy.full_text", "details.full_text", "full_text")
        if not full_text:
            return None

        author = first_match(
            result,
            "core.user_results.result.core.screen_name",
            "core.user_results.result.legacy.screen_name",
        )

        media = first_match(
            result,
            "media_entities2",
            "legacy.extended_entities.media",
            "legacy.entities.media",
            default=[],
        )

        urls = first_match(
            result,
            "url_entities",
            "legacy.entities.urls",
            "legacy.entities.url.urls",
            default=[],
        )

        date = first_match(
            result,
            "details.created_at_ms",
            "legacy.created_at",
            "created_at",
        )

        replies = first_match(
            result,
            "counts.reply_count",
            "legacy.reply_count",
        )

        reply_to = first_match(
            result,
            "legacy.in_reply_to_status_id_str",
            "details.in_reply_to_status_id_str",
        )

        return cls(
            post_id=str(post_id),
            post_type=PostType.TWEET,
            full_text=full_text,
            author=author,
            date=date,
            event_date=event_date,
            media=media,
            urls=urls,
            replies=replies,
            reply_to=reply_to,
        )

    @staticmethod
    def extract_results(json_data: list[dict]) -> list[dict]:
        """Extract `tweet_results.result` dicts from both TimelineTimelineItem and TimelineTimelineModule."""
        results: list[dict] = []

        for d in json_data:
            content = d.get("content", {})
            typename = content.get("__typename")

            if typename == "TimelineTimelineItem":
                if result := first_match(
                    content,
                    "itemContent.tweet_results.result",
                    "content.tweet_results.result",
                ):
                    results.append(result)

            elif typename == "TimelineTimelineModule":
                for item in content.get("items", []):
                    item_content = (
                        item.get("item", {}).get("itemContent")
                        or item.get("item", {}).get("content")
                        or item.get("content")
                        or {}
                    )
                    if item_content.get("__typename") in ("TimelineTweet", None):
                        if result := jmespath.search("tweet_results.result", item_content):
                            results.append(result)

        return results

    # -----------------------------------------------------------------------
    # Media helpers
    # -----------------------------------------------------------------------

    def get_images(self) -> list[MediaItem]:
        return [m for m in self.media if m.type == "photo"]

    def get_images_url(self) -> list[str]:
        return [m.media_url_https for m in self.get_images()]

    def get_img_ids(self) -> list[str]:
        return [img.media_id for img in self.get_images()]

    def get_videos(self) -> list[MediaItem]:
        return [m for m in self.media if m.type == "video"]

    def get_videos_url(self) -> list[str]:
        return [m.media_url_https for m in self.get_videos()]

    def get_videos_mp4_url(self) -> list[str | None]:
        return [url for m in self.get_videos() if (url := m.get_best_video_url())]

    def has_media(self) -> bool:
        return bool(self.get_images() or self.get_videos())

    def has_date_in_text(self) -> bool:
        if not self.event_date:
            return False

        normalized_full_text = unicodedata.normalize("NFKC", self.full_text)
        return self.event_date in normalized_full_text

    def has_text(self, text: str) -> bool:
        normalized_full_text = unicodedata.normalize("NFKC", self.full_text)
        return text in normalized_full_text

    def is_retweet(self) -> bool:
        if self.full_text.startswith("RT @"):
            return True

        for m in self.media:
            if m.source_status_id_str and m.source_status_id_str != self.post_id:
                return True

        return False

    def is_valid_author(self, allow_deleted=False, allow_private=False) -> bool:
        if self.author_ignored:
            return False

        if not allow_deleted and self.author_deleted:
            return False

        if not allow_private and self.author_private:
            return False

        return True

    # -----------------------------------------------------------------------
    # Formatting & Serialization
    # -----------------------------------------------------------------------

    def formatted_text(self) -> str:
        text = self.full_text

        for m in self.media:
            if m.url:
                text = text.replace(m.url, "")

            if m.expanded_url:
                text = text.replace(m.expanded_url, "")

        for u in self.urls:
            text = text.replace(u.url, f"[{u.expanded_url}]({u.expanded_url})")

        pattern = r"(?<![\w/])#[\u20DD]*([\w\uAC00-\uD7A3]+)"
        text = re.sub(pattern, r"[\#\1](https://x.com/hashtag/\1)", text)
        text = re.sub(r"(?<!\\)#", r"\\#", text)

        # remove the url at the end of full text https://t.co/ye9Sfpqfpr
        text = re.sub(r'\s*https://t\.co/\w+\s*$', '', text)

        at_pattern = r"(?<![\w/])(@[\w\uAC00-\uD7A3]+)"
        text = re.sub(at_pattern, r"[\1](https://x.com/\1)", text)

        return text.replace("\n", "<br>\n").strip()

    def to_dict(self) -> dict:
        return self.model_dump(mode="json")
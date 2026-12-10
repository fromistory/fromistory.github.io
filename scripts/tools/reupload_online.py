import json
import os
from pathlib import Path
import time
import requests
from dotenv import load_dotenv
from PIL import Image, ImageOps

import scripts.twitter.twitter_utils as utils
from scripts.twitter.post2 import Post2
from scripts.twitter.post_store import PostStore

load_dotenv()

CATBOX_API_URL = "https://catbox.moe/user/api.php"
CATBOX_DICT_PATH = Path("catbox.json")
CATBOX_USER_HASH = os.getenv("CATBOX_USER_HASH", "")

UPLOAD_DELAY = 1.0
SMALL_MEDIA_DIR = Path("media/small")

# Thresholds for generating a smaller image
IMAGE_SIZE_THRESHOLD_BYTES = 1.0 * 1024 * 1024  # 1 MB
MAX_DIMENSION = 1920  # Max width/height for small version
WEBP_QUALITY = 80  # Visual sweet spot for WebP (25-35% smaller than JPEG)
SKIP_REUPLOAD = False


# ---------------------------------------------------------------------------
# Image Optimization (Pillow to WebP)
# ---------------------------------------------------------------------------

def generate_small_webp(orig_path: Path, small_path: Path) -> Path | None:
    """Generates a compressed WebP thumbnail at small_path if the original image

    is larger than IMAGE_SIZE_THRESHOLD_BYTES or dimensions exceed MAX_DIMENSION.
    Returns the small_path if created/used, or None if unnecessary.
    """
    valid_extensions = {".jpg", ".jpeg", ".png", ".webp"}
    if orig_path.suffix.lower() not in valid_extensions:
        return None

    # If small WebP already exists on disk, reuse it
    if small_path.is_file():
        return small_path

    try:
        file_size = orig_path.stat().st_size

        with Image.open(orig_path) as img:
            # Respect EXIF orientation tags (prevents rotated/upside down images)
            img = ImageOps.exif_transpose(img)

            width, height = img.size
            max_side = max(width, height)

            # Skip generation if already lightweight and within dimension limits
            if file_size <= IMAGE_SIZE_THRESHOLD_BYTES:
                return None

            if max_side <= MAX_DIMENSION:
                return None

            # Ensure destination directory exists
            small_path.parent.mkdir(parents=True, exist_ok=True)

            # Resize maintaining aspect ratio
            if max_side > MAX_DIMENSION:
                scale_ratio = MAX_DIMENSION / float(max_side)
                new_size = (int(width * scale_ratio), int(height * scale_ratio))
                img = img.resize(new_size, Image.Resampling.LANCZOS)

            # WebP supports RGBA natively, but convert CMYK/P palettes safely
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA" if "transparency" in img.info else "RGB")

            # method=6 uses maximum compression effort for the smallest file size
            img.save(
                small_path,
                format="WEBP",
                quality=WEBP_QUALITY,
                method=6,
            )

        orig_kb = file_size / 1024
        new_kb = small_path.stat().st_size / 1024
        print(f"  [CONVERTED TO WEBP] {orig_path.name}: {orig_kb:.1f} KB -> {new_kb:.1f} KB")
        return small_path

    except Exception as e:
        print(f"  [ERROR] Failed to generate WebP for {orig_path.name}: {e}")
        return None


# ---------------------------------------------------------------------------
# Storage Helpers
# ---------------------------------------------------------------------------

def load_reupload_archive() -> dict[str, dict]:
    """Loads existing archive and normalizes entries to:

    { "media_id": {"url": "...", "small_url": "..."} }
    """
    if not CATBOX_DICT_PATH.exists():
        return {}

    try:
        with open(CATBOX_DICT_PATH, "r", encoding="utf-8") as f:
            raw_data = json.load(f)

        normalized = {}
        for media_id, val in raw_data.items():
            if isinstance(val, str):
                normalized[media_id] = {"url": val, "small_url": None}
            elif isinstance(val, dict):
                normalized[media_id] = {
                    "url": val.get("url"),
                    "small_url": val.get("small_url"),
                }
        return normalized

    except json.JSONDecodeError:
        print(f"Warning: {CATBOX_DICT_PATH} was corrupt or empty. Starting fresh.")
        return {}


def save_reupload_archive(archive: dict[str, dict]):
    """Saves mapping atomically to disk."""
    temp_path = CATBOX_DICT_PATH.with_suffix(".tmp")
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(archive, f, indent=2, ensure_ascii=False)
    temp_path.replace(CATBOX_DICT_PATH)


# ---------------------------------------------------------------------------
# Catbox Upload Logic
# ---------------------------------------------------------------------------

def upload_file_to_catbox(file_path: Path, user_hash: str = "") -> str | None:
    if SKIP_REUPLOAD:
        return None

    data = {"reqtype": "fileupload"}
    if user_hash:
        data["userhash"] = user_hash

    try:
        with open(file_path, "rb") as f:
            files = {"fileToUpload": (file_path.name, f)}
            response = requests.post(
                CATBOX_API_URL, data=data, files=files, timeout=60
            )

        if response.status_code == 200:
            url = response.text.strip()
            if url.startswith("https://files.catbox.moe/"):
                return url
            else:
                print(f"  [ERROR] Catbox response error: {url}")
        else:
            print(f"  [ERROR] HTTP {response.status_code}: {response.text}")

    except requests.RequestException as e:
        print(f"  [ERROR] Network error while uploading {file_path.name}: {e}")

    return None


# ---------------------------------------------------------------------------
# Post Processing
# ---------------------------------------------------------------------------

def should_reupload_author(author: str, author_dict: dict) -> bool:
    data = author_dict.get(author)
    if not data or not isinstance(data, dict):
        return False

    is_deleted = str(data.get("Deleted", "")).strip().lower() == "y"
    is_reupload = str(data.get("Reupload", "")).strip().lower() == "y"
    return is_deleted and is_reupload


def reupload_post(post: Post2, author_dict: dict, archive: dict[str, dict]) -> bool:
    if not should_reupload_author(post.author, author_dict) or not post.media:
        return False

    event_date = post.event_date or "unknown"
    orig_folder = Path(f"media/events/{event_date}")

    uploaded_something = False

    for m in post.media:
        media_id = m.media_id
        if not media_id:
            continue

        entry = archive.setdefault(media_id, {"url": None, "small_url": None})
        has_changed = False

        # Locate original file on disk
        orig_path = orig_folder / media_id
        if not orig_path.is_file():
            found = list(Path("media/events").glob(f"*/{media_id}"))
            if found:
                orig_path = found[0]

        if not orig_path.is_file():
            print(f"[SKIP] Original not found: {media_id}")
            continue

        # --- 1. Upload Original Media ---
        if not entry.get("url"):
            print(f"[ORIGINAL] Uploading {orig_path.name} ({orig_path.stat().st_size / 1024:.1f} KB)...")
            url = upload_file_to_catbox(orig_path, CATBOX_USER_HASH)
            if url:
                entry["url"] = url
                has_changed = True
                print(f"  -> SUCCESS: {url}")
                time.sleep(UPLOAD_DELAY)

        # --- 2. Generate and Upload Small WebP Version (if needed) ---
        if not entry.get("small_url"):
            # Target output path with .webp extension
            small_target_path = SMALL_MEDIA_DIR / f"{Path(media_id).stem}_small.webp"

            small_file = generate_small_webp(orig_path, small_target_path)

            if small_file and small_file.is_file():
                print(f"[SMALL WEBP] Uploading {small_file.name} ({small_file.stat().st_size / 1024:.1f} KB)...")
                small_url = upload_file_to_catbox(small_file, CATBOX_USER_HASH)
                if small_url:
                    entry["small_url"] = small_url
                    has_changed = True
                    print(f"  -> SUCCESS (SMALL WEBP): {small_url}")
                    time.sleep(UPLOAD_DELAY)

        # Save progress immediately
        if has_changed:
            save_reupload_archive(archive)
            uploaded_something = True

    return uploaded_something


# ---------------------------------------------------------------------------
# Main Execution
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    author_dict = utils.get_authors_dict()
    archive = load_reupload_archive()
    print(f"Loaded {len(archive)} tracked items from {CATBOX_DICT_PATH}.")

    with PostStore() as store:
        for post in store.iter_posts():
            if reupload_post(post, author_dict, archive):
                pass

    print("\nProcessing complete.")
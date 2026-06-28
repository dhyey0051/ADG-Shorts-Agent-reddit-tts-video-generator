"""
scraper.py — The Playwright Bypass (Authenticated Session Edition)
Uses a persistent authenticated Chromium profile to bypass Reddit's HTTP 403 blocks.
ZERO API keys required. Reuses login session from bot_identity.py.
"""

import os
import sys
import json
import time
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Optional
from loguru import logger
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

def apply_aesthetics(img_path: str, boxes: list, padding: int = 80, radius: int = 32) -> None:
    """Applies a drop shadow and rounded corners to the screenshot, and offsets highlight boxes."""
    try:
        from PIL import Image, ImageDraw, ImageFilter
        img = Image.open(img_path).convert("RGBA")
        
        # 1. Round corners of original image
        mask = Image.new("L", img.size, 0)
        draw = ImageDraw.Draw(mask)
        draw.rounded_rectangle((0, 0, img.size[0], img.size[1]), radius=radius, fill=255)
        img.putalpha(mask)
        
        # 2. Create new padded image for shadow
        new_w = img.size[0] + padding * 2
        new_h = img.size[1] + padding * 2
        shadow = Image.new("RGBA", (new_w, new_h), (0, 0, 0, 0))
        
        # 3. Draw shadow (black rounded rect)
        shadow_draw = ImageDraw.Draw(shadow)
        shadow_draw.rounded_rectangle(
            (padding, padding + 20, padding + img.size[0], padding + 20 + img.size[1]), 
            radius=radius, fill=(0, 0, 0, 180)
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(30))
        
        # 4. Paste image onto shadow
        shadow.alpha_composite(img, (padding, padding))
        shadow.save(img_path)
        
        # 5. Adjust boxes for Playwright device_scale_factor=4
        logical_padding = padding / 4.0
        for b in boxes:
            b["x"] += logical_padding
            b["y"] += logical_padding
            
    except Exception as e:
        logger.error(f"Failed to apply aesthetics: {e}")

_FETCH_LIMIT: int = 100
_PROFILE_DIR: str = "reddit_profile"
_MAX_RETRIES: int = 3
_NAVIGATION_TIMEOUT: int = 60000  # 60 seconds

# Realistic desktop Chrome UA — the default Playwright UA contains
# "HeadlessChrome" and is blocklisted by Reddit's bot defense.
_DESKTOP_UA: str = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


# ---------------------------------------------------------------------------
# Memory helpers  (PRESERVED — no changes to signatures or behaviour)
# ---------------------------------------------------------------------------

def load_seen_ids(memory_file: str) -> set:
    try:
        with open(memory_file, "r", encoding="utf-8") as f:
            ids = {line.strip() for line in f if line.strip()}
        logger.debug(f"Memory loaded: {len(ids)} seen IDs from '{memory_file}'")
        return ids
    except FileNotFoundError:
        return set()
    except OSError as exc:
        logger.warning(f"Could not read memory file '{memory_file}': {exc}")
        return set()


def save_seen_id(post_id: str, memory_file: str) -> None:
    try:
        with open(memory_file, "a", encoding="utf-8") as f:
            f.write(f"{post_id.strip()}\n")
    except OSError as exc:
        logger.error(f"FAILED to save ID '{post_id}': {exc}")


# ---------------------------------------------------------------------------
# Profile validation
# ---------------------------------------------------------------------------

def _validate_profile() -> None:
    """Raise FileNotFoundError if the persistent profile directory is missing."""
    profile_path = Path(_PROFILE_DIR)
    if not profile_path.exists():
        raise FileNotFoundError(
            f"Persistent Reddit profile not found at './{_PROFILE_DIR}/'. "
            "Run bot_identity.py first to create and authenticate the profile."
        )


# ---------------------------------------------------------------------------
# Authenticated fetch with retry + exponential back-off
# ---------------------------------------------------------------------------

def _fetch_with_retry(subreddit: str) -> Optional[dict]:
    page_url = f"https://www.reddit.com/r/{subreddit}/"
    json_url = f"https://www.reddit.com/r/{subreddit}/hot.json?limit={_FETCH_LIMIT}"
    
    # Create an isolated temporary copy of the profile to bypass locks completely
    base_profile_path = str(Path(_PROFILE_DIR).resolve())
    iso_profile_path = os.path.join(tempfile.gettempdir(), f"reddit_iso_{uuid.uuid4().hex}")
    
    try:
        shutil.copytree(base_profile_path, iso_profile_path)
    except Exception as e:
        logger.error(f"Failed to copy profile for isolation: {e}")
        iso_profile_path = base_profile_path # Fallback to original if copy fails

    data = None
    for attempt in range(1, _MAX_RETRIES + 1):
        logger.info(
            f"Fetching subreddit data — r/{subreddit} "
            f"(attempt {attempt}/{_MAX_RETRIES})"
        )
        try:
            with sync_playwright() as p:
                context = p.chromium.launch_persistent_context(
                    user_data_dir=iso_profile_path,
                    headless=True,
                    user_agent=_DESKTOP_UA,
                    args=[
                        "--disable-blink-features=AutomationControlled",
                        "--disable-features=IsolateOrigins,site-per-process",
                    ],
                )
                logger.debug("Persistent Reddit profile loaded in isolation.")

                if context.pages:
                    page = context.pages[0]
                else:
                    page = context.new_page()

                page.goto(
                    page_url,
                    wait_until="domcontentloaded",
                    timeout=_NAVIGATION_TIMEOUT,
                )
                page.wait_for_timeout(1500)  # let Reddit settle / set tokens

                # 2) Fetch JSON from inside the page (same-origin + cookies).
                return_data = page.evaluate(
                    """async (url) => {
                        const r = await fetch(url, {
                            credentials: 'include',
                            headers: { 'Accept': 'application/json' }
                        });
                        if (!r.ok) return { __http_error: r.status };
                        return await r.json();
                    }""",
                    json_url,
                )

                context.close()

                if isinstance(return_data, dict) and return_data.get("__http_error"):
                    logger.error(
                        f"In-page fetch HTTP error on attempt {attempt}: "
                        f"status={return_data['__http_error']}"
                    )
                    _backoff(attempt)
                    continue

                logger.debug("Posts retrieved successfully via in-page fetch.")
                data = return_data
                break

        except PlaywrightTimeoutError as exc:
            logger.error(
                f"Timeout on attempt {attempt}/{_MAX_RETRIES}: {exc}"
            )
            _backoff(attempt)

        except json.JSONDecodeError as exc:
            logger.error(
                f"Invalid JSON on attempt {attempt}/{_MAX_RETRIES}: {exc}"
            )
            _backoff(attempt)

        except FileNotFoundError:
            # Re-raise immediately — no point retrying a missing profile
            raise

        except Exception as exc:
            logger.error(
                f"Unexpected error on attempt {attempt}/{_MAX_RETRIES}: {exc}"
            )
            _backoff(attempt)

    if iso_profile_path != base_profile_path:
        try:
            shutil.rmtree(iso_profile_path, ignore_errors=True)
        except Exception:
            pass

    if data is None:
        logger.error(f"All {_MAX_RETRIES} fetch attempts failed for r/{subreddit}.")
    return data


def _backoff(attempt: int) -> None:
    """Exponential back-off: 1s, 2s, 4s, …"""
    delay = 2 ** (attempt - 1)          # 1, 2, 4 seconds
    logger.debug(f"Back-off: waiting {delay}s before next attempt...")
    time.sleep(delay)


# ---------------------------------------------------------------------------
# Core public interface  (PRESERVED — same signature as original)
# ---------------------------------------------------------------------------

def get_new_story(subreddit: str, memory_file: str) -> Optional[dict]:
    """
    Fetch the first unseen post from the given subreddit using the
    persistent authenticated browser profile.

    Preserves the original function signature, return shape, memory
    behaviour, and filtering rules.
    """
    logger.info("Scraper started.")

    try:
        _validate_profile()
    except FileNotFoundError as exc:
        logger.error(str(exc))
        return None

    seen_ids = load_seen_ids(memory_file)

    data = _fetch_with_retry(subreddit)
    if data is None:
        logger.info("Scraper finished.")
        return None

    posts = data.get("data", {}).get("children", [])

    if not posts:
        logger.warning(f"No posts returned from r/{subreddit}.")
        logger.info("Scraper finished.")
        return None

    for item in posts:
        post = item["data"]
        post_id = str(post.get("id", "")).strip()
        body = str(post.get("selftext", "")).strip()

        if post_id in seen_ids:
            logger.debug(f"Skipping previously processed post: {post_id}")
            continue

        if body in ("[deleted]", "[removed]"):
            continue

        is_slideshow = (os.environ.get("ADG_VISUAL_STYLE") == "slideshow")
        if not is_slideshow and len(body) < 100:
            continue

        screenshot_path = ""
        assets = []
        # ── SLIDESHOW SCREENSHOT CAPTURE ──
        if is_slideshow:
            permalink = post.get("permalink", "")
            if permalink:
                post_url = f"https://www.reddit.com{permalink}"
                base_dir = os.path.join(os.path.dirname(os.path.abspath(memory_file)), "screenshots")
                os.makedirs(base_dir, exist_ok=True)
                logger.info(f"Slideshow mode detected. Capturing sequential screenshots for {post_url}...")
                try:
                    iso_profile_path = os.path.join(tempfile.gettempdir(), f"reddit_iso_{uuid.uuid4().hex}")
                    try:
                        shutil.copytree(str(Path(_PROFILE_DIR).resolve()), iso_profile_path)
                    except Exception:
                        iso_profile_path = str(Path(_PROFILE_DIR).resolve())
                        
                    with sync_playwright() as p:
                        context = p.chromium.launch_persistent_context(
                            user_data_dir=iso_profile_path,
                            headless=True,
                            user_agent=_DESKTOP_UA,
                            viewport={"width": 600, "height": 1080},
                            device_scale_factor=4,
                            args=["--disable-blink-features=AutomationControlled"]
                        )
                        page = context.pages[0] if context.pages else context.new_page()
                        page.goto(post_url, wait_until="domcontentloaded", timeout=_NAVIGATION_TIMEOUT)
                        page.wait_for_timeout(2500)

                        page.evaluate("""() => {
                            const hide = (sel) => { document.querySelectorAll(sel).forEach(el => { if(el) el.style.display = 'none'; }); };
                            hide('shreddit-async-loader[bundlename="header"], header, .TopNav');
                            hide('shreddit-async-loader[bundlename="bottom_bar"], xpromo-bottom-bar');
                            hide('#bottom-sheet-container');
                            hide('shreddit-comment shreddit-comment');
                            hide('shreddit-progress-bar, #nprogress, .nprogress-bar, progress');
                        }""")

                        JS_EXTRACT_BOXES = """(el) => {
                            const rootRect = el.getBoundingClientRect();
                            const boxes = [];
                            
                            function getTextNodes(node, texts) {
                                if (node.nodeType === 3) {
                                    if (node.nodeValue.trim().length > 0) texts.push(node);
                                } else if (node.nodeType === 1) {
                                    if (['SCRIPT', 'STYLE', 'SVG', 'PATH'].includes(node.tagName)) return;
                                    if (node.shadowRoot) {
                                        for (let child of node.shadowRoot.childNodes) getTextNodes(child, texts);
                                    }
                                    for (let child of node.childNodes) getTextNodes(child, texts);
                                }
                            }
                            
                            let texts = [];
                            getTextNodes(el, texts);
                            
                            texts.forEach(textNode => {
                                const words = textNode.nodeValue.split(/(\\s+)/);
                                const fragment = document.createDocumentFragment();
                                const spans = [];
                                
                                words.forEach(w => {
                                    if (w.trim() === '') {
                                        fragment.appendChild(document.createTextNode(w));
                                    } else {
                                        const span = document.createElement('span');
                                        span.textContent = w;
                                        span.style.cssText = 'background:transparent; padding:0; margin:0; border:0; display:inline;';
                                        fragment.appendChild(span);
                                        spans.push({span: span, word: w});
                                    }
                                });
                                
                                const parent = textNode.parentNode;
                                try {
                                    parent.replaceChild(fragment, textNode);
                                    spans.forEach(item => {
                                        const rect = item.span.getBoundingClientRect();
                                        boxes.push({
                                            word: item.word,
                                            x: rect.x - rootRect.x,
                                            y: rect.y - rootRect.y,
                                            w: rect.width,
                                            h: rect.height
                                        });
                                    });
                                } catch (e) {}
                            });
                            
                            return boxes;
                        }"""

                        post_title = str(post.get("title", "")).strip()
                        post_body = str(post.get("selftext", "")).strip()
                        post_full_text = post_title + ("\n" + post_body if post_body else "")
                        body = post_full_text  # Initialize body with title so TTS reads it
                        
                        post_loc = page.locator("shreddit-post").first
                        if post_loc.is_visible():
                            post_boxes = post_loc.evaluate(JS_EXTRACT_BOXES)
                            post_img_path = os.path.join(base_dir, f"screenshot_{post_id}_post.png")
                            post_loc.screenshot(path=post_img_path)
                            apply_aesthetics(post_img_path, post_boxes)
                            assets.append({"text": post_full_text, "path": post_img_path, "boxes": post_boxes})
                            
                        # ONLY fetch comments for Q&A subreddits (AskReddit, AskMen, etc.)
                        if subreddit.lower().startswith("ask"):
                            comments_json = page.evaluate("""async (url) => {
                                const r = await fetch(url, {credentials: 'include'});
                                if (!r.ok) return null;
                                return await r.json();
                            }""", f"https://www.reddit.com{permalink}.json")
                        
                            if isinstance(comments_json, list) and len(comments_json) > 1:
                                comment_data = comments_json[1].get("data", {}).get("children", [])
                                top_comments = []
                                for c in comment_data:
                                    if c.get("kind") == "t1":
                                        txt = c.get("data", {}).get("body", "").strip()
                                        cid = c.get("data", {}).get("id", "").strip()
                                        if txt and txt not in ("[deleted]", "[removed]") and len(txt) >= 40:
                                            top_comments.append({"id": cid, "text": txt})
                                    if len(top_comments) >= 15:
                                        break
                                
                                if top_comments:
                                    # Use Groq to select the 3 most viral/hook-driven comments
                                    try:
                                        import summarizer_groq
                                        best_ids = summarizer_groq.select_best_comments(top_comments)
                                        # Filter and maintain the Groq-selected order or top_comments order
                                        selected_comments = [c for c in top_comments if c["id"] in best_ids][:5]
                                    except Exception as e:
                                        logger.error(f"Failed to use Groq selector: {e}")
                                        selected_comments = top_comments[:5]
                                    
                                    if selected_comments:
                                        for c_dict in selected_comments:
                                            cid = c_dict["id"]
                                            txt = c_dict["text"]
                                            
                                            found = False
                                            for attempt in range(8):
                                                c_loc = page.locator(f'shreddit-comment[thingid="t1_{cid}"]')
                                                if c_loc.count() == 0:
                                                    snippet = txt[:30]
                                                    c_loc = page.locator('shreddit-comment', has_text=snippet).first
                                                
                                                if c_loc.count() > 0 and c_loc.first.is_visible():
                                                    found = True
                                                    break
                                                    
                                                # Not found or not visible, scroll down to force lazy load
                                                page.evaluate("window.scrollBy(0, window.innerHeight);")
                                                page.wait_for_timeout(600)
                                        
                                            if found:
                                                c_loc.first.scroll_into_view_if_needed()
                                                page.wait_for_timeout(500)
                                                c_boxes = c_loc.first.evaluate(JS_EXTRACT_BOXES)
                                                c_img_path = os.path.join(base_dir, f"screenshot_{post_id}_c_{cid}.png")
                                                c_loc.first.screenshot(path=c_img_path)
                                                apply_aesthetics(c_img_path, c_boxes)
                                                assets.append({"text": txt, "path": c_img_path, "boxes": c_boxes})
                                                body = body + "\n\n" + txt if body else txt

                        context.close()
                        logger.success(f"Captured {len(assets)} sequential screenshots.")
                        
                    # Cleanup isolated profile
                    if "reddit_iso_" in iso_profile_path:
                        shutil.rmtree(iso_profile_path, ignore_errors=True)
                        
                except Exception as e:
                    logger.error(f"Screenshot capture failed: {e}")

        if is_slideshow and subreddit.lower().startswith("ask") and len(body) < 100:
            logger.warning(f"Post {post_id} did not yield enough comments. Skipping to next...")
            continue

        logger.success(
            f"Target Acquired via authenticated Playwright: "
            f"'{post.get('title')}' (id: {post_id})"
        )
        logger.info("Scraper finished.")
        return {
            "id": post_id,
            "title": post.get("title"),
            "selftext": body,
            "screenshot_path": screenshot_path,
            "assets": assets,
        }

    logger.info("All top posts already seen today.")
    logger.info("Scraper finished.")
    return None

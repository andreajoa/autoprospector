"""
Image scraper — extracts usable images from a business website.
Downloads them locally, detects aspect ratio and categorizes each image
so the website builder can place them perfectly without cropping.
"""
import httpx
import os
import re
import struct
import hashlib
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup


MIN_USEFUL_SIZE = 5000  # bytes
MAX_IMAGES = 16  # more images for richer sites
DOWNLOAD_TIMEOUT = 12

SKIP_PATTERNS = [
    "icon", "favicon", "sprite", "pixel", "tracking",
    "badge", "btn", "button", "arrow", "social", "widget",
    "analytics", "ads", "banner-ad", "1x1", "spacer",
    "facebook", "twitter", "instagram", "linkedin", "youtube",
    "google-play", "app-store", "whatsapp", "tiktok", "pinterest",
    "snapchat", "telegram", "x-logo", "threads",
    "loader", "spinner", "placeholder", "blank", "empty",
    "close", "hamburger", "search-icon", "cart-icon",
]

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".avif"}


def _get_image_dimensions(data: bytes) -> tuple[int, int] | None:
    """Extract width x height from image binary data without PIL."""
    try:
        # JPEG
        if data[:2] == b'\xff\xd8':
            i = 2
            while i < len(data) - 1:
                if data[i] != 0xFF:
                    break
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2):
                    h = struct.unpack('>H', data[i+5:i+7])[0]
                    w = struct.unpack('>H', data[i+7:i+9])[0]
                    return (w, h)
                length = struct.unpack('>H', data[i+2:i+4])[0]
                i += 2 + length

        # PNG
        if data[:8] == b'\x89PNG\r\n\x1a\n':
            w = struct.unpack('>I', data[16:20])[0]
            h = struct.unpack('>I', data[20:24])[0]
            return (w, h)

        # WebP
        if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
            if data[12:16] == b'VP8 ':
                w = struct.unpack('<H', data[26:28])[0] & 0x3FFF
                h = struct.unpack('<H', data[28:30])[0] & 0x3FFF
                return (w, h)
            elif data[12:16] == b'VP8L':
                bits = struct.unpack('<I', data[21:25])[0]
                w = (bits & 0x3FFF) + 1
                h = ((bits >> 14) & 0x3FFF) + 1
                return (w, h)

    except Exception:
        pass
    return None


def _classify_image(w: int, h: int) -> str:
    """Classify image by its aspect ratio for smart placement."""
    if w == 0 or h == 0:
        return "unknown"
    ratio = w / h
    if ratio >= 2.5:
        return "panoramic"   # very wide banner/strip
    elif ratio >= 1.6:
        return "banner"      # wide banner, good for hero
    elif ratio >= 1.2:
        return "landscape"   # standard landscape photo
    elif ratio >= 0.8:
        return "square"      # roughly square
    else:
        return "portrait"    # tall/vertical image


def _upgrade_wix_url(url: str) -> str:
    """Upgrade Wix image URLs to full resolution."""
    if "wixstatic.com/media/" in url:
        match = re.match(r'(https?://static\.wixstatic\.com/media/[^/]+\.[a-z]+)/v1/fill/.*', url)
        if match:
            base = match.group(1)
            return f"{base}/v1/fill/w_1400,h_900,al_c,q_85,usm_0.66_1.00_0.01/{os.path.basename(base)}"
        match = re.match(r'(https?://static\.wixstatic\.com/media/[^/]+\.[a-z]+)/v1/', url)
        if match:
            base = match.group(1)
            return f"{base}/v1/fill/w_1400,h_900,al_c,q_85/{os.path.basename(base)}"
    return url


def _upgrade_image_url(url: str) -> str:
    """Try to get a higher-resolution version of an image URL."""
    url_lower = url.lower()
    if "wixstatic.com" in url_lower:
        return _upgrade_wix_url(url)
    if "squarespace" in url_lower and "?format=" in url:
        url = re.sub(r'\?format=\d+w', '?format=1500w', url)
    url = re.sub(r'-\d{2,4}x\d{2,4}(\.[a-z]+)$', r'\1', url)
    return url


async def scrape_images(website_url: str, lead_id: int, output_base: str) -> list[dict]:
    """
    Scrape images from a business website, download them locally.
    Each image includes: url, filename, size, width, height, aspect_type.
    aspect_type: panoramic | banner | landscape | square | portrait
    """
    if not website_url:
        return []

    img_dir = os.path.join(output_base, "images", str(lead_id))
    os.makedirs(img_dir, exist_ok=True)

    image_urls = set()

    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        }
        async with httpx.AsyncClient(timeout=15, follow_redirects=True, headers=headers) as client:
            resp = await client.get(website_url)
            html = resp.text
            base_url = str(resp.url)

            soup = BeautifulSoup(html, "lxml")
            _extract_image_urls(soup, base_url, image_urls)

            for path in ["/galeria", "/fotos", "/gallery", "/photos", "/cardapio", "/menu", "/sobre", "/about"]:
                try:
                    sub_resp = await client.get(urljoin(base_url, path))
                    if sub_resp.status_code == 200:
                        sub_soup = BeautifulSoup(sub_resp.text, "lxml")
                        _extract_image_urls(sub_soup, str(sub_resp.url), image_urls)
                except Exception:
                    pass

            image_urls = _filter_urls(image_urls)

            downloaded = []
            for i, img_url in enumerate(list(image_urls)[:MAX_IMAGES]):
                result = await _download_image(client, img_url, img_dir, i)
                if result:
                    downloaded.append(result)

    except Exception as e:
        print(f"[ImageScraper] Error scraping {website_url}: {e}")
        return []

    # Sort: banners first (hero candidates), then landscape, then square, then portrait
    type_order = {"panoramic": 0, "banner": 1, "landscape": 2, "square": 3, "portrait": 4, "unknown": 5}
    downloaded.sort(key=lambda x: (type_order.get(x.get("aspect_type", "unknown"), 5), -x.get("size", 0)))

    return downloaded


def _extract_image_urls(soup: BeautifulSoup, base_url: str, urls: set):
    """Extract image URLs from parsed HTML."""
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or img.get("data-lazy-src")
        if src:
            urls.add(urljoin(base_url, src))
        srcset = img.get("srcset") or img.get("data-srcset")
        if srcset:
            for part in srcset.split(","):
                src_part = part.strip().split(" ")[0]
                if src_part:
                    urls.add(urljoin(base_url, src_part))

    for el in soup.find_all(style=True):
        style = el.get("style", "")
        bg_matches = re.findall(r'url\(["\']?([^"\')\s]+)["\']?\)', style)
        for match in bg_matches:
            urls.add(urljoin(base_url, match))

    for source in soup.find_all("source"):
        srcset = source.get("srcset")
        if srcset:
            for part in srcset.split(","):
                src_part = part.strip().split(" ")[0]
                if src_part:
                    urls.add(urljoin(base_url, src_part))

    og_img = soup.find("meta", property="og:image")
    if og_img and og_img.get("content"):
        urls.add(urljoin(base_url, og_img["content"]))

    raw_html = str(soup)
    wix_urls = re.findall(r'https?://static\.wixstatic\.com/media/[a-zA-Z0-9_~]+\.[a-z]+', raw_html)
    for wurl in wix_urls:
        urls.add(wurl)


def _filter_urls(urls: set) -> list[str]:
    """Filter out non-content images and sort by likely quality."""
    filtered = []
    for url in urls:
        url_lower = url.lower()
        parsed = urlparse(url_lower)
        path = parsed.path
        ext = os.path.splitext(path)[1]
        if ext not in IMAGE_EXTENSIONS and "image" not in url_lower:
            if not any(kw in url_lower for kw in ["upload", "photo", "img", "image", "media", "cdn"]):
                continue
        if any(skip in url_lower for skip in SKIP_PATTERNS):
            continue
        if url.startswith("data:"):
            continue
        filename = os.path.basename(parsed.path)
        if len(filename) < 5 and ext in IMAGE_EXTENSIONS:
            continue
        filtered.append(url)

    upgraded = []
    seen_bases = set()
    for u in filtered:
        full = _upgrade_image_url(u)
        base = re.sub(r'/v1/.*', '', full).split('?')[0]
        if base not in seen_bases:
            seen_bases.add(base)
            upgraded.append(full)

    def _score(u):
        s = 0
        ul = u.lower()
        for kw in ["photo", "gallery", "food", "interior", "ambiente", "prato", "comida", "upload", "media"]:
            if kw in ul:
                s += 10
        for kw in ["large", "full", "original", "1024", "1200", "1920", "2048"]:
            if kw in ul:
                s += 5
        for kw in ["thumb", "small", "mini", "150x", "100x", "50x"]:
            if kw in ul:
                s -= 10
        return s

    upgraded.sort(key=_score, reverse=True)
    return upgraded


async def _download_image(client: httpx.AsyncClient, url: str, output_dir: str, index: int) -> dict | None:
    """Download a single image, detect dimensions, classify aspect ratio."""
    try:
        resp = await client.get(url, timeout=DOWNLOAD_TIMEOUT)
        if resp.status_code != 200:
            return None

        content_type = resp.headers.get("content-type", "")
        if "image" not in content_type and not any(ext in url.lower() for ext in IMAGE_EXTENSIONS):
            return None

        data = resp.content
        if len(data) < MIN_USEFUL_SIZE:
            return None

        # Determine extension
        ext = ".jpg"
        if "png" in content_type:
            ext = ".png"
        elif "webp" in content_type:
            ext = ".webp"
        elif "avif" in content_type:
            ext = ".avif"
        else:
            url_ext = os.path.splitext(urlparse(url).path)[1].lower()
            if url_ext in IMAGE_EXTENSIONS:
                ext = url_ext

        # Detect actual dimensions
        dims = _get_image_dimensions(data)
        width, height = dims if dims else (0, 0)
        aspect_type = _classify_image(width, height) if dims else "unknown"

        url_hash = hashlib.md5(url.encode()).hexdigest()[:8]
        filename = f"img_{index:02d}_{url_hash}{ext}"
        filepath = os.path.join(output_dir, filename)

        with open(filepath, "wb") as f:
            f.write(data)

        return {
            "url": url,
            "local_path": f"images/{os.path.basename(os.path.dirname(filepath))}/{filename}",
            "filename": filename,
            "size": len(data),
            "width": width,
            "height": height,
            "aspect_type": aspect_type,
        }

    except Exception as e:
        print(f"[ImageScraper] Download failed for {url[:80]}: {e}")
        return None

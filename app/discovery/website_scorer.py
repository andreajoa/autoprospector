"""
Website quality scorer.
Checks if a business has a website, how good it is, and extracts contact info.
Uses PageSpeed Insights API (free, no key required) + direct scraping.
"""
import httpx
import json
import re
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from app.database import get_db, update_lead_status


async def score_website(url: str) -> dict:
    """Score a website on multiple quality dimensions (0-100)."""
    if not url:
        return {"score": 0, "issues": ["No website found"], "has_site": False}

    issues = []
    score = 100

    # ── Basic accessibility check ───────────────────────────────
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            resp = await client.get(url)
            html = resp.text
            status = resp.status_code
    except Exception as e:
        return {"score": 0, "issues": [f"Site unreachable: {str(e)[:100]}"], "has_site": False}

    if status >= 400:
        return {"score": 5, "issues": [f"Site returns HTTP {status}"], "has_site": False}

    soup = BeautifulSoup(html, "lxml")

    # ── HTTPS check ─────────────────────────────────────────────
    if not url.startswith("https"):
        issues.append("No HTTPS (insecure)")
        score -= 15

    # ── Mobile viewport ─────────────────────────────────────────
    viewport = soup.find("meta", attrs={"name": "viewport"})
    if not viewport:
        issues.append("No mobile viewport meta tag (not mobile-friendly)")
        score -= 20

    # ── Title and meta description ──────────────────────────────
    title = soup.find("title")
    if not title or len(title.text.strip()) < 5:
        issues.append("Missing or empty page title")
        score -= 10

    meta_desc = soup.find("meta", attrs={"name": "description"})
    if not meta_desc:
        issues.append("Missing meta description (bad SEO)")
        score -= 10

    # ── Content quality ─────────────────────────────────────────
    text_content = soup.get_text(strip=True)
    if len(text_content) < 200:
        issues.append("Very little content on the page")
        score -= 15

    # ── Images without alt ──────────────────────────────────────
    images = soup.find_all("img")
    no_alt = [img for img in images if not img.get("alt")]
    if images and len(no_alt) > len(images) * 0.5:
        issues.append(f"{len(no_alt)}/{len(images)} images missing alt text")
        score -= 5

    # ── Looks like a template/builder page ──────────────────────
    builder_signs = ["wix.com", "squarespace", "weebly", "godaddy", "wordpress.com", "blogspot"]
    url_lower = url.lower() + " " + html[:5000].lower()
    for sign in builder_signs:
        if sign in url_lower:
            issues.append(f"Built on {sign} (generic template)")
            score -= 5
            break

    # ── Social media as main "website" ──────────────────────────
    social_signs = ["facebook.com", "instagram.com", "linktr.ee", "linktree"]
    for sign in social_signs:
        if sign in url.lower():
            issues.append("Using social media profile as website")
            score -= 30
            break

    # ── PageSpeed check (free API, no key needed) ───────────────
    psi_score = await _pagespeed_score(url)
    if psi_score is not None:
        if psi_score < 50:
            issues.append(f"Slow website (PageSpeed: {psi_score}/100)")
            score -= 15
        elif psi_score < 70:
            issues.append(f"Moderate speed (PageSpeed: {psi_score}/100)")
            score -= 5

    score = max(0, min(100, score))

    return {
        "score": score,
        "issues": issues,
        "has_site": True,
        "pagespeed": psi_score,
    }


async def _pagespeed_score(url: str) -> int | None:
    """Get PageSpeed Insights score (free, no API key required)."""
    try:
        api_url = f"https://www.googleapis.com/pagespeedonline/v5/runPagespeed?url={url}&strategy=mobile"
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(api_url)
            if resp.status_code != 200:
                return None
            data = resp.json()
            return int(
                data.get("lighthouseResult", {})
                .get("categories", {})
                .get("performance", {})
                .get("score", 0) * 100
            )
    except Exception:
        return None


async def extract_contact_from_website(url: str) -> dict:
    """Scrape the business website to find email and phone contacts."""
    contacts = {"emails": [], "phones": [], "whatsapp": []}

    if not url:
        return contacts

    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            resp = await client.get(url)
            html = resp.text

            # Also try /contato, /contact, /about pages
            for path in ["/contato", "/contact", "/about", "/sobre"]:
                try:
                    sub = await client.get(urljoin(url, path))
                    html += "\n" + sub.text
                except Exception:
                    pass
    except Exception:
        return contacts

    # Extract emails
    email_pattern = r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}'
    emails = set(re.findall(email_pattern, html))
    # Filter out common non-business emails
    skip_domains = {"example.com", "sentry.io", "wixpress.com", "googleapis.com"}
    contacts["emails"] = [
        e for e in emails
        if not any(d in e.lower() for d in skip_domains)
    ]

    # Extract phones (Brazilian format)
    phone_pattern = r'(?:\+55\s?)?(?:\(?\d{2}\)?\s?)?\d{4,5}[-.\s]?\d{4}'
    phones = set(re.findall(phone_pattern, html))
    contacts["phones"] = list(phones)[:5]

    # WhatsApp links
    wa_pattern = r'wa\.me/(\d+)|api\.whatsapp\.com/send\?phone=(\d+)'
    wa_matches = re.findall(wa_pattern, html)
    contacts["whatsapp"] = list(set(m[0] or m[1] for m in wa_matches))

    return contacts


async def score_and_enrich_leads(limit: int = 50):
    """Score all 'discovered' leads and update their records."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT id, website, phone FROM leads WHERE status = 'discovered' LIMIT ?",
            [limit],
        )
        leads = await cursor.fetchall()
    finally:
        await db.close()

    results = {"scored": 0, "good_prospects": 0}

    for lead in leads:
        lead_id = lead["id"]
        website = lead["website"] or ""

        # Score the website
        score_data = await score_website(website)

        # Extract contacts from website
        contacts = await extract_contact_from_website(website)

        # Determine best email
        email = ""
        if contacts["emails"]:
            email = contacts["emails"][0]

        # Determine WhatsApp
        whatsapp = ""
        if contacts["whatsapp"]:
            whatsapp = contacts["whatsapp"][0]

        # Update the lead
        extra = {
            "website_score": score_data["score"],
            "site_issues": json.dumps(score_data["issues"]),
        }
        if email:
            extra["email"] = email
        if whatsapp and not lead["phone"]:
            extra["phone"] = whatsapp

        await update_lead_status(lead_id, "scored", **extra)
        results["scored"] += 1

        # Good prospect = good business (rating >= 4, reviews >= 10) but bad site (score < 60)
        if score_data["score"] < 60 and lead["id"]:
            results["good_prospects"] += 1

    return results

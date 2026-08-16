"""
Google Maps discovery — finds businesses by category + city.
Uses the Places API (free tier: 5000 calls/month per SKU).
"""
import googlemaps
from app.config import settings
from app.database import get_db
import json


BUSINESS_CATEGORIES = [
    "restaurant",
    "dentist",
    "lawyer",
    "barbershop",
    "beauty salon",
    "gym",
    "pet shop",
    "clinic",
    "real estate agency",
    "accounting firm",
    "auto repair",
    "bakery",
    "photography studio",
    "tattoo shop",
    "yoga studio",
    "veterinary",
    "pizzeria",
    "coffee shop",
]


async def search_businesses(category: str, city: str | None = None, max_results: int = 20) -> list[dict]:
    """Search Google Maps for businesses in a category + city."""
    city = city or settings.default_city

    if not settings.google_maps_api_key:
        raise ValueError("GOOGLE_MAPS_API_KEY não configurada no .env — pegue grátis em https://console.cloud.google.com/apis/credentials (Places API, $200/mês free)")

    gmaps = googlemaps.Client(key=settings.google_maps_api_key)

    query = f"{category} in {city}"
    results = []
    next_page = None

    while len(results) < max_results:
        if next_page:
            response = gmaps.places(query=query, page_token=next_page)
        else:
            response = gmaps.places(query=query)

        for place in response.get("results", []):
            if len(results) >= max_results:
                break

            place_id = place.get("place_id", "")

            # Get full details (costs 1 Place Details call)
            details = gmaps.place(place_id, fields=[
                "name", "formatted_address", "formatted_phone_number",
                "website", "rating", "user_ratings_total", "type",
                "business_status",
            ]).get("result", {})

            if details.get("business_status") != "OPERATIONAL":
                continue

            results.append({
                "business_name": details.get("name", ""),
                "place_id": place_id,
                "address": details.get("formatted_address", ""),
                "city": city,
                "phone": details.get("formatted_phone_number", ""),
                "website": details.get("website", ""),
                "category": category,
                "rating": details.get("rating", 0),
                "review_count": details.get("user_ratings_total", 0),
            })

        next_page = response.get("next_page_token")
        if not next_page:
            break

    return results


async def save_discovered_leads(businesses: list[dict]) -> dict:
    """Save discovered businesses to the database, skip duplicates."""
    db = await get_db()
    saved = 0
    skipped = 0
    try:
        for biz in businesses:
            existing = await db.execute(
                "SELECT id FROM leads WHERE place_id = ?",
                [biz["place_id"]],
            )
            if await existing.fetchone():
                skipped += 1
                continue

            await db.execute(
                """INSERT INTO leads
                   (business_name, place_id, address, city, phone, website, category, rating, review_count)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    biz["business_name"], biz["place_id"], biz["address"],
                    biz["city"], biz["phone"], biz["website"],
                    biz["category"], biz["rating"], biz["review_count"],
                ],
            )
            saved += 1

        await db.commit()
    finally:
        await db.close()

    return {"saved": saved, "skipped": skipped, "total": len(businesses)}


async def discover(category: str, city: str | None = None, max_results: int = 20) -> dict:
    """Full discovery pipeline: search → save."""
    businesses = await search_businesses(category, city, max_results)
    result = await save_discovered_leads(businesses)
    return {**result, "category": category, "city": city or settings.default_city}

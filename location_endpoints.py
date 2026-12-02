"""Location typeahead API endpoints."""
import logging
from fastapi import APIRouter, Query
from cache import cache
from location_db import location_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/locations", tags=["Locations"])


@router.get("/search")
async def search_locations(q: str = Query(default="", max_length=100)):
    """
    Typeahead search for Indian cities.
    Matches city name, state, or known aliases (case-insensitive).
    Results are sorted tier-1 first. Cached for 1 hour.
    """
    cache_key = f"locations:search:{q.strip().lower()}"
    cached = await cache.get(cache_key)
    if cached:
        return {"data": cached, "success": True}

    try:
        results = await location_db.search(q, limit=10)
        payload = [
            {
                "city": r["city"],
                "state": r["state"],
                "tier": r["tier"],
                "category": r["category"],
                "display": f"{r['city']}, {r['state']}",
            }
            for r in results
        ]
        await cache.set(cache_key, payload, ttl=3600)
        return {"data": payload, "success": True}
    except Exception as e:
        logger.error("Location search failed: %s", e)
        return {"data": [], "success": True}

"""Pydantic schemas for location data."""
from pydantic import BaseModel
from typing import Optional


class LocationSearchResponse(BaseModel):
    city: str
    state: str
    tier: int
    category: str
    display: str  # "City, State" — ready for UI

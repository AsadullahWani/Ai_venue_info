"""
Google Places sports venue scraper with optional Agno AI summaries.

This script uses Google Places API (New) Text Search to collect sports venue
data for a city. It can also add an ai_summary column to the CSV/JSON output
using Agno + Groq.

Setup:
    set GOOGLE_PLACES_API_KEY=your_google_places_key
    set GROQ_API_KEY=your_groq_key

Usage:
    python src/google_places_venues.py Kolkata --output-dir src
    python src/google_places_venues.py Kolkata --include-reviews --include-ai-summary --output-dir src
    python src/google_places_venues.py "New Delhi" --max-results 100 --region-code IN
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import requests
from agno.agent import Agent
from agno.models.groq import Groq


TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"

DEFAULT_SPORTS_TYPES = [
    "stadium",
    "sports_complex",
    "arena",
    "athletic_field",
    "sports_activity_location",
    "sports_club",
    "golf_course",
    "swimming_pool",
    "tennis_court",
]

BASE_FIELD_MASK = ",".join(
    [
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.shortFormattedAddress",
        "places.location",
        "places.primaryType",
        "places.primaryTypeDisplayName",
        "places.types",
        "places.businessStatus",
        "places.rating",
        "places.userRatingCount",
        "places.websiteUri",
        "places.googleMapsUri",
        "places.nationalPhoneNumber",
        "places.internationalPhoneNumber",
        "places.regularOpeningHours",
        "nextPageToken",
    ]
)

REVIEW_FIELD_MASK = ",".join(
    [
        "places.reviews",
        "places.googleMapsLinks",
    ]
)


@dataclass
class Venue:
    place_id: str
    name: str
    city: str
    formatted_address: str = ""
    short_address: str = ""
    latitude: float | None = None
    longitude: float | None = None
    primary_type: str = ""
    primary_type_display_name: str = ""
    types: str = ""
    business_status: str = ""
    rating: float | None = None
    user_rating_count: int | None = None
    website_uri: str = ""
    google_maps_uri: str = ""
    national_phone_number: str = ""
    international_phone_number: str = ""
    regular_opening_hours: str = ""
    # reviews: str = ""
    # reviews_uri: str = ""
    ai_summary: str = ""
    sport_type: str = ""
    search_type: str = ""
    search_query: str = ""


def clean_text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def slugify(value: str) -> str:
    return "".join(char.lower() if char.isalnum() else "_" for char in value).strip("_")


def display_text(value: dict[str, Any] | None) -> str:
    if not value:
        return ""
    return clean_text(value.get("text"))


# def review_to_dict(review: dict[str, Any]) -> dict[str, Any]:
#     author = review.get("authorAttribution") or {}
#     return {
#         "author_name": clean_text(author.get("displayName")),
#         "author_uri": clean_text(author.get("uri")),
#         "rating": review.get("rating"),
#         "relative_publish_time": clean_text(review.get("relativePublishTimeDescription")),
#         "publish_time": clean_text(review.get("publishTime")),
#         "text": display_text(review.get("text")),
#         "original_text": display_text(review.get("originalText")),
#         "google_maps_uri": clean_text(review.get("googleMapsUri")),
#     }


# def format_reviews(place: dict[str, Any], reviews_limit: int) -> str:
#     reviews = place.get("reviews") or []
#     if not reviews:
#         return ""

#     cleaned_reviews = [review_to_dict(review) for review in reviews[:reviews_limit]]
#     return json.dumps(cleaned_reviews, ensure_ascii=False)


def place_to_venue(
    place: dict[str, Any],
    city: str,
    search_type: str,
    query: str,
    # reviews_limit: int,
) -> Venue:
    location = place.get("location") or {}
    regular_hours = place.get("regularOpeningHours") or {}
    google_maps_links = place.get("googleMapsLinks") or {}

    return Venue(
        place_id=clean_text(place.get("id")),
        name=display_text(place.get("displayName")),
        city=city,
        formatted_address=clean_text(place.get("formattedAddress")),
        short_address=clean_text(place.get("shortFormattedAddress")),
        latitude=location.get("latitude"),
        longitude=location.get("longitude"),
        primary_type=clean_text(place.get("primaryType")),
        primary_type_display_name=display_text(place.get("primaryTypeDisplayName")),
        types=", ".join(place.get("types") or []),
        business_status=clean_text(place.get("businessStatus")),
        rating=place.get("rating"),
        user_rating_count=place.get("userRatingCount"),
        website_uri=clean_text(place.get("websiteUri")),
        google_maps_uri=clean_text(place.get("googleMapsUri")),
        national_phone_number=clean_text(place.get("nationalPhoneNumber")),
        international_phone_number=clean_text(place.get("internationalPhoneNumber")),
        regular_opening_hours=json.dumps(regular_hours, ensure_ascii=False)
        if regular_hours
        else "",
        # reviews=format_reviews(place, reviews_limit=reviews_limit),
        # reviews_uri=clean_text(google_maps_links.get("reviewsUri")),
        search_type=search_type,
        search_query=query,
    )


def request_text_search(
    api_key: str,
    payload: dict[str, Any],
    timeout: int,
    # include_reviews: bool,
) -> dict[str, Any]:
    field_mask = BASE_FIELD_MASK
    # if include_reviews:
    #     field_mask = f"{BASE_FIELD_MASK},{REVIEW_FIELD_MASK}"

    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": field_mask,
    }

    response = requests.post(
        TEXT_SEARCH_URL,
        headers=headers,
        json=payload,
        timeout=timeout,
    )

    if response.status_code >= 400:
        try:
            error_body = response.json()
        except ValueError:
            error_body = response.text
        raise RuntimeError(f"Google Places API error {response.status_code}: {error_body}")

    return response.json()


def search_places_for_type(
    api_key: str,
    city: str,
    place_type: str,
    max_results: int,
    page_size: int,
    timeout: int,
    language_code: str,
    region_code: str,
    delay: float,
    # include_reviews: bool,
    # reviews_limit: int,
) -> list[Venue]:
    query = f"{place_type.replace('_', ' ')} in {city}"
    payload: dict[str, Any] = {
        "textQuery": query,
        "includedType": place_type,
        "strictTypeFiltering": True,
        "pageSize": min(max(page_size, 1), 20),
        "includePureServiceAreaBusinesses": False,
    }

    if language_code:
        payload["languageCode"] = language_code
    if region_code:
        payload["regionCode"] = region_code

    venues: list[Venue] = []
    page_token = ""

    while len(venues) < max_results:
        if page_token:
            payload["pageToken"] = page_token
        else:
            payload.pop("pageToken", None)

        data = request_text_search(
            api_key,
            payload,
            timeout=timeout,
            # include_reviews=include_reviews,
        )

        for place in data.get("places", []):
            venue = place_to_venue(
                place,
                city=city,
                search_type=place_type,
                query=query,
                # reviews_limit=reviews_limit,
            )
            if venue.place_id and venue.name:
                venues.append(venue)
            if len(venues) >= max_results:
                break

        page_token = clean_text(data.get("nextPageToken"))
        if not page_token:
            break

        time.sleep(delay)

    return venues


def scrape_google_places_venues(
    api_key: str,
    city: str,
    sports_types: list[str],
    max_results: int,
    page_size: int,
    timeout: int,
    language_code: str,
    region_code: str,
    delay: float,
    # include_reviews: bool,
    # reviews_limit: int,
) -> list[Venue]:
    by_place_id: dict[str, Venue] = {}
    per_type_limit = max(1, max_results)

    for place_type in sports_types:
        print(f"Searching {place_type} venues in {city}...")
        venues = search_places_for_type(
            api_key=api_key,
            city=city,
            place_type=place_type,
            max_results=per_type_limit,
            page_size=page_size,
            timeout=timeout,
            language_code=language_code,
            region_code=region_code,
            delay=delay,
            # include_reviews=include_reviews,
            # reviews_limit=reviews_limit,
        )

        for venue in venues:
            existing = by_place_id.get(venue.place_id)
            if existing is None:
                by_place_id[venue.place_id] = venue
                continue

            existing_types = set(existing.types.split(", ")) if existing.types else set()
            new_types = set(venue.types.split(", ")) if venue.types else set()
            existing.types = ", ".join(sorted(existing_types | new_types))
            # existing.reviews = existing.reviews or venue.reviews
            # existing.reviews_uri = existing.reviews_uri or venue.reviews_uri

    venues = sorted(by_place_id.values(), key=lambda item: item.name.lower())
    return venues[:max_results]


def build_summary_agent(groq_api_key: str, model_id: str) -> Agent:
    return Agent(
        model=Groq(id=model_id, api_key=groq_api_key),
        instructions=[
            "You summarize sports venues for a CSV dataset.",
            "Use only the venue data provided by the user.",
            "Write one concise paragraph, 35 to 50 words.",
            "Mention the venue type, location, rating/review signal if available, and why it may be useful.",
            "Do not invent amenities, capacity, events, or claims that are not in the data.",
            "Determine the most likely primary sport.",
            "Return JSON only.",
            "Do not use markdown.",
                """
    Format:

    {
        "sport_type":"Football",
        "summary":"Short venue summary"
    }
    """
        ],
        markdown=False,
    )


def parse_ai_response(text: str):

    try:
        data = json.loads(text)

        return (
            data.get("sport_type", ""),
            data.get("summary", "")
        )

    except Exception:

        return (
            "",
            text
        )

def venue_summary_prompt(venue: Venue) -> str:
    # payload = asdict(venue)
    # payload.pop("ai_summary", None)
    # return (
    #     "Create a small concise sports venue summary for this CSV row.\n"
    #     f"{json.dumps(payload, ensure_ascii=False, indent=2)}"
    # )
        payload = {
            "name": venue.name,
            "address": venue.formatted_address,
            "type": venue.primary_type_display_name,
            "rating": venue.rating,
    }

        return f"""
            Analyze this sports venue.

            Determine:

            1. Most likely sport played there.
            2. Short summary.

            Return JSON only.

            {json.dumps(payload)}
        """


def agent_text(response: Any) -> str:
    if hasattr(response, "get_content_as_string"):
        return clean_text(response.get_content_as_string())
    if hasattr(response, "content"):
        return clean_text(response.content)
    if hasattr(response, "output"):
        return clean_text(response.output)
    return clean_text(response)


def add_ai_summaries(
    venues: list[Venue],
    groq_api_key: str,
    model_id: str,
    delay: float,
) -> None:
    agent = build_summary_agent(groq_api_key=groq_api_key, model_id=model_id)

    for index, venue in enumerate(venues, start=1):
        print(f"Generating AI summary {index}/{len(venues)}: {venue.name}")
        try:
            # response = agent.run(venue_summary_prompt(venue))
            # venue.ai_summary = agent_text(response)
            response = agent.run(
                venue_summary_prompt(venue)
            )

            result_text = agent_text(response)

            sport_type, summary = parse_ai_response(
                result_text
            )

            venue.sport_type = sport_type
            venue.ai_summary = summary
        except Exception as exc:
            venue.ai_summary = f"AI summary failed: {exc}"

        if delay:
            time.sleep(delay)


def save_outputs(venues: list[Venue], city: str, output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)

    base_name = f"google_places_sports_venues_{slugify(city)}"
    csv_path = output_dir / f"{base_name}.csv"
    json_path = output_dir / f"{base_name}.json"
    rows = [asdict(venue) for venue in venues]

    with csv_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(Venue.__dataclass_fields__))
        writer.writeheader()
        writer.writerows(rows)

    with json_path.open("w", encoding="utf-8") as json_file:
        json.dump(rows, json_file, indent=2, ensure_ascii=False)

    return csv_path, json_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Collect sports venue data from Google Places API (New)."
    )
    parser.add_argument("city", help="City name, for example Kolkata or New Delhi.")
    parser.add_argument(
        "--api-key",
        default='AIzaSyB9G1JLGrPLSR-ZrWKtmn_V7inMDW77mGw',
        help="Google Places API key. Defaults to GOOGLE_PLACES_API_KEY.",
    )
    parser.add_argument(
        "--types",
        nargs="+",
        default=DEFAULT_SPORTS_TYPES,
        help="Google Places sports types to search.",
    )
    parser.add_argument(
        "--max-results",
        type=int,
        default=100,
        help="Maximum unique venues to save across all types. Default: 100.",
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=20,
        help="Results per API page, from 1 to 20. Default: 20.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("."),
        help="Directory for CSV/JSON output. Default: current directory.",
    )
    parser.add_argument(
        "--language-code",
        default="en",
        help="Response language code. Default: en.",
    )
    parser.add_argument(
        "--region-code",
        default="",
        help="Optional CLDR region code, for example IN or US.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=20,
        help="HTTP timeout in seconds. Default: 20.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=2.0,
        help="Delay between paginated Google Places requests. Default: 2.0.",
    )
    # parser.add_argument(
    #     "--include-reviews",
    #     action="store_true",
    #     help=(
    #         "Include review data returned by Places API. Google returns at most "
    #         "5 reviews per place and this may use a higher-billed field mask."
    #     ),
    # )
    # parser.add_argument(
    #     "--reviews-limit",
    #     type=int,
    #     default=5,
    #     help="Reviews per venue to save. Google Places API returns at most 5.",
    # )
    parser.add_argument(
        "--include-ai-summary",
        action="store_true",
        help="Add an ai_summary column using Agno + Groq.",
    )
    parser.add_argument(
        "--groq-api-key",
        default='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',
        help="Groq API key for Agno summaries. Defaults to GROQ_API_KEY.",
    )
    parser.add_argument(
        "--ai-model",
        default="groq/compound",
        help="Groq model id for Agno summaries. Default: llama-3.3-70b-versatile.",
    )
    parser.add_argument(
        "--ai-delay",
        type=float,
        default=0.5,
        help="Delay between AI summary calls in seconds. Default: 0.5.",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()

    # if not args.api_key:
    #     raise SystemExit("Missing API key. Set GOOGLE_PLACES_API_KEY or pass --api-key.")

    # if args.include_ai_summary and not args.groq_api_key:
    #     raise SystemExit(
    #         "Missing Groq API key. Set GROQ_API_KEY or pass --groq-api-key."
    #     )

    # reviews_limit = min(max(0, args.reviews_limit), 5)
    # if args.include_reviews and args.reviews_limit > 5:
    #     print("Google Places API returns at most 5 reviews per place; using 5.")

    venues = scrape_google_places_venues(
        # api_key=args.api_key,
        # city=args.city,
        # sports_types=args.types,
        # max_results=max(1, args.max_results),
        # page_size=args.page_size,
        # timeout=max(1, args.timeout),
        # language_code=args.language_code,
        # region_code=args.region_code,
        # delay=max(0, args.delay),
        # include_reviews=args.include_reviews,
        # reviews_limit=reviews_limit,
        api_key='AIzaSyB9G1JLGrPLSR-ZrWKtmn_V7inMDW77mGw',
        city=args.city,
        sports_types=args.types,
        max_results=max(1, args.max_results),
        page_size=args.page_size,
        timeout=max(1, args.timeout),
        language_code=args.language_code,
        region_code=args.region_code,
        delay=max(0, args.delay),
    )

    if not venues:
        print("No venues returned by Google Places API.")
        return

    if args.include_ai_summary:
        print('Starting ai summaries')
        add_ai_summaries(
            venues,
            groq_api_key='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',
            model_id='groq/compound',
            delay=max(0, args.ai_delay),
        )

    csv_path, json_path = save_outputs(venues, args.city, args.output_dir)
    print(f"Saved {len(venues)} venues.")
    print(f"CSV:  {csv_path}")
    print(f"JSON: {json_path}")

    for venue in venues[:10]:
        type_label = venue.primary_type_display_name or venue.primary_type
        print(f"- {venue.name} ({type_label}) - {venue.formatted_address}")


if __name__ == "__main__":
    main()


def fetch_venues(
    city,
    # google_api_key,
    # groq_api_key=None,
    include_ai_summary=False,
    max_results=10,
):
    venues = scrape_google_places_venues(
        api_key='AIzaSyB9G1JLGrPLSR-ZrWKtmn_V7inMDW77mGw',
        city=city,
        sports_types=DEFAULT_SPORTS_TYPES,
        max_results=max_results,
        page_size=20,
        timeout=20,
        language_code="en",
        region_code="IN",
        delay=2,
    
    )

    if include_ai_summary:
        add_ai_summaries(
            venues,
            groq_api_key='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',
            model_id="groq/compound",
            delay=0.5,
        )

    return venues

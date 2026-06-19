import streamlit as st
import pandas as pd
from dataclasses import asdict

from google_places_venues import (
    fetch_venues
)

st.set_page_config(
    page_title="Sports Venue Finder",
    page_icon="🏟️",
    layout="wide"
)

st.title("🏟️ Sports Venue Finder")

st.markdown(
    "Search sports venues using Google Places API and generate AI summaries."
)

city = st.text_input(
    "City",
    placeholder="New Delhi"
)
sport_search = st.text_input(
    "Search Sport",
    placeholder="Cricket, Football, Tennis..."
)

# google_api_key = st.text_input(
#     "Google Places API Key",
#     type="password"
# )

generate_ai = st.checkbox(
    "Generate AI Summary"
)

# groq_api_key = ""

# if generate_ai:
#     groq_api_key = st.text_input(
#         "Groq API Key",
#         type="password"
#     )

max_results = st.slider(
    "Maximum Results",
    10,
    500,
    100
)

search_button = st.button("Search")

if search_button:

    if not city:
        st.error("Please enter a city")
        st.stop()

    # if not fetch_venues.google_api_key:
    #     st.error("Google Places API Key required")
    #     st.stop()

    with st.spinner("Searching venues..."):

        venues = fetch_venues(
            city=city,
            # google_api_key=google_api_key,
            # groq_api_key=groq_api_key,
            include_ai_summary=generate_ai,
            max_results=max_results,
           
        )
        if sport_search:

            venues = [
            v
            for v in venues
            if sport_search.lower()
            in v.sport_type.lower()
        ]
        sport_options = sorted(
    list(
        {
            v.sport_type
            for v in venues
            if v.sport_type
        }
    )
)       
        selected_sport = st.selectbox(
            "Sport",
            ["All"] + sport_options
        )
        if selected_sport != "All":

            venues = [
                v
                for v in venues
                if v.sport_type == selected_sport
            ]

    if not venues:
        st.warning("No venues found")
        st.stop()

    st.success(f"{len(venues)} venues found")

    for venue in venues:

        with st.container():

            st.subheader(venue.name)

            col1, col2= st.columns(2)

            with col1:
                st.write(
                    f"📍 {venue.formatted_address}"
                )

                st.write(
                    f"⭐ Rating: {venue.rating}"
                )

                st.write(
                    f"🏟️ Type: {venue.primary_type_display_name}"
                )
                st.write(
                    f"Sport:{venue.sport_type}"
                )

            with col2:
                if venue.website_uri:
                    st.link_button(
                        "Website",
                        venue.website_uri
                    )

                if venue.google_maps_uri:
                    st.link_button(
                        "Google Maps",
                        venue.google_maps_uri
                    )
                

            if venue.ai_summary:
                st.info(venue.ai_summary)

            st.divider()

    df = pd.DataFrame(
        [asdict(v) for v in venues]
    )

    csv = df.to_csv(index=False)

    st.download_button(
        "📥 Download CSV",
        csv,
        f"{city}_venues.csv",
        "text/csv"
    )
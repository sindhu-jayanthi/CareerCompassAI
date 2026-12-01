
from dataclasses import dataclass
from datetime import timezone, timedelta


# --------------------------------------------------
# TIMEZONE AND SCHEDULE
# --------------------------------------------------

IST = timezone(timedelta(hours=5, minutes=30))

REGION_SLOT_IST = {
    "asia": 9,
    "gulf": 12,
    "europe": 15,
    "americas": 19,
}


# --------------------------------------------------
# COMPANY QUALIFICATION SETTINGS
# --------------------------------------------------

MIN_EMPLOYEES = 100
MIN_AGENT_STEPS = 8


# --------------------------------------------------
# REGION DEFINITIONS
# --------------------------------------------------

@dataclass(frozen=True)
class Region:
    name: str
    countries: tuple
    search_terms: tuple
    regional_hq_allowed: bool = False


REGIONS = {

    "asia": Region(
        name="East and Southeast Asia",

        countries=(
            "Singapore",
            "Malaysia",
            "Indonesia",
            "Japan",
        ),

        search_terms=(
            "remote-first company headquartered in Singapore hiring AI engineers",
            "remote-first technology companies hiring Python developers in Malaysia",
            "remote-first companies hiring globally in Indonesia",
            "AI companies with regional headquarters in Japan hiring internationally",
            "remote software companies hiring across Asia Pacific",
        ),

        regional_hq_allowed=True,
    ),

    "gulf": Region(
        name="Gulf",

        countries=(
            "United Arab Emirates",
            "Saudi Arabia",
            "Qatar",
            "Kuwait",
        ),

        search_terms=(
            "remote-first company headquartered in UAE hiring AI engineers",
            "remote technology companies hiring Python developers in Saudi Arabia",
            "global AI companies with regional headquarters in Qatar",
            "remote-first software companies hiring internationally in Kuwait",
            "technology companies with Gulf regional headquarters hiring globally",
        ),

        regional_hq_allowed=True,
    ),

    "europe": Region(
        name="Europe",

        countries=(
            "United Kingdom",
            "Ireland",
            "Finland",
            "Switzerland",
            "Germany",
            "Netherlands",
            "Denmark",
            "Sweden",
            "Norway",
            "Iceland",
            "France",
            "Belgium",
            "Luxembourg",
            "Austria",
        ),

        search_terms=(
            "remote-first European company hiring AI engineers",
            "European technology companies hiring Python developers remotely",
            "remote-first companies in Europe hiring internationally",
            "AI and software companies in Europe with global remote teams",
            "European companies hiring remote backend and GenAI engineers",
        ),
    ),

    "americas": Region(
        name="Americas and Oceania",

        countries=(
            "United States",
            "Canada",
            "Australia",
            "New Zealand",
        ),

        search_terms=(
            "remote-first US companies hiring AI engineers internationally",
            "Canadian technology companies hiring Python developers remotely",
            "remote-first Australian companies hiring globally",
            "New Zealand software companies hiring remote AI engineers",
            "North American AI companies hiring international remote talent",
        ),
    ),
}

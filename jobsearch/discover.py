
"""Discovery pipeline
1. Fetch jobs from three platforms.
2. Group jobs by company and prioritise international hiring.
3. Remove previously recommended companies.
4. Run five regional searches.
5. Ask Gemini Flash to select up to eight companies.
6. Apply Python-based duplicate and HQ filters.
"""

import json
import re
from urllib.parse import urlparse

from jobsearch import web
from jobsearch.config import REGIONS
from jobsearch.gemini import Gemini, GeminiUnavailable, SHORTLIST_MODELS
from jobsearch.profile import PROFILE
from jobsearch.state import load_companies


MAX_FEED_COMPANIES = 140
MAX_SEARCH_SNIPPETS = 30
MAX_SHORTLIST = 8


# --------------------------------------------------
# COMPANY NORMALISATION
# --------------------------------------------------

def normalise_company_name(name):
    """Create a comparable company name for duplicate detection."""

    if not isinstance(name, str):
        return ""

    name = name.lower().strip()
    name = re.sub(r"[.,]", "", name)

    suffixes = (
        " incorporated", " corporation", " limited",
        " inc", " ltd", " llc", " gmbh", " pte",
        " plc", " corp"
    )

    for suffix in suffixes:
        if name.endswith(suffix):
            name = name[:-len(suffix)].strip()

    return re.sub(r"[^a-z0-9]", "", name)


def normalise_domain(value):
    """Extract a comparable domain from a URL or domain string."""

    if not isinstance(value, str) or not value.strip():
        return ""

    value = value.strip()

    if "://" not in value:
        value = "https://" + value

    try:
        domain = urlparse(value).netloc.lower()
        return domain.removeprefix("www.")
    except ValueError:
        return ""


def get_sent_companies():
    """Load previously recommended company names and domains."""

    sent = load_companies()

    names = set()
    domains = set()

    for company in sent:

        if isinstance(company, str):
            key = normalise_company_name(company)

            if key:
                names.add(key)

        elif isinstance(company, dict):
            name = company.get("name") or company.get("company")
            domain = company.get("domain") or company.get("website")

            if name:
                key = normalise_company_name(name)
                if key:
                    names.add(key)

            if domain:
                domain_key = normalise_domain(domain)
                if domain_key:
                    domains.add(domain_key)

    return names, domains


# --------------------------------------------------
# GROUP JOB POSTINGS BY COMPANY
# --------------------------------------------------

def group_jobs_by_company(jobs):
    """
    Group job postings by company.

    Keep sample titles and hiring locations.
    Prioritise worldwide, APAC and India opportunities.
    """

    companies = {}

    for job in jobs:

        if not isinstance(job, dict):
            continue

        company = job.get("company", "")

        if not isinstance(company, str):
            continue

        company = company.strip()

        if not company:
            continue

        key = normalise_company_name(company)

        if not key:
            continue

        if key not in companies:
            companies[key] = {
                "name": company,
                "job_titles": [],
                "hiring_locations": [],
                "job_urls": [],
                "sources": [],
            }

        entry = companies[key]

        title = job.get("title", "")
        location = job.get("location", "")
        url = job.get("url", "")
        source = job.get("source", "")

        if isinstance(title, str) and title and title not in entry["job_titles"]:
            entry["job_titles"].append(title)

        if isinstance(location, str) and location and location not in entry["hiring_locations"]:
            entry["hiring_locations"].append(location)

        if isinstance(url, str) and url and url not in entry["job_urls"]:
            entry["job_urls"].append(url)

        if isinstance(source, str) and source and source not in entry["sources"]:
            entry["sources"].append(source)

    return list(companies.values())


def prioritise_companies(companies):
    """Move worldwide, APAC and India hiring companies to the front."""

    def priority(company):

        locations = " ".join(
            company.get("hiring_locations", [])
        ).lower()

        priority_terms = (
            "worldwide",
            "anywhere",
            "global",
            "apac",
            "asia pacific",
            "india",
        )

        if any(term in locations for term in priority_terms):
            return 0

        return 1

    return sorted(companies, key=priority)


# --------------------------------------------------
# REGION-SPECIFIC WEB SEARCHES
# --------------------------------------------------

def collect_region_searches(region):
    """Run five regional searches and collect up to 30 snippets."""

    if region not in REGIONS:
        raise ValueError(f"Unknown region: {region}")

    region_config = REGIONS[region]
    snippets = []

    for query in region_config.search_terms:

        try:
            results = web.search(query)

            for result in results:

                if len(snippets) >= MAX_SEARCH_SNIPPETS:
                    return snippets

                if not isinstance(result, dict):
                    continue

                snippets.append({
                    "title": result.get("title", ""),
                    "url": result.get("url", ""),
                    "snippet": result.get("snippet", ""),
                })

        except Exception as error:
            print(f"Search failed for '{query}': {error}")
            continue

    return snippets


# --------------------------------------------------
# GEMINI COMPANY SHORTLIST
# --------------------------------------------------

def build_shortlist_prompt(
    region,
    sent_names,
    sent_domains,
    feed_companies,
    snippets,
):
    """Build the input for Gemini's company-shortlisting call."""

    region_config = REGIONS[region]

    regional_hq_rule = ""

    if region_config.regional_hq_allowed:
        regional_hq_rule = (
            "A proven regional headquarters may count even if "
            "the company's global headquarters is elsewhere. "
            "Return the regional HQ country and written evidence. "
            "The evidence must explicitly support the regional HQ."
        )

    return f"""
You are a company discovery assistant for CareerCompass AI.

Your task is to identify up to 8 promising companies for the
candidate in the selected region.

CANDIDATE PROFILE
-----------------
{PROFILE}

SELECTED REGION
---------------
{region}
{region_config.name}

Eligible headquarters countries:
{json.dumps(region_config.countries)}

REGIONAL HEADQUARTERS RULE
--------------------------
{regional_hq_rule}

COMPANIES ALREADY RECOMMENDED
-----------------------------
Names:
{json.dumps(sorted(sent_names))}

Domains:
{json.dumps(sorted(sent_domains))}

Do not recommend these companies again.

JOB FEED COMPANIES
------------------
{json.dumps(feed_companies, ensure_ascii=False)}

REGIONAL WEB SEARCH RESULTS
---------------------------
{json.dumps(snippets, ensure_ascii=False)}

SELECTION RULES
---------------
1. Prioritise companies relevant to the candidate's AI, Python,
   backend and technical business experience.
2. Prefer remote-first companies hiring internationally.
3. Look for companies with at least 100 employees.
4. Prioritise worldwide, APAC and India hiring evidence.
5. For Asia and Gulf, consider companies with a proven regional hub.
6. Do not invent company details or employee counts.
7. Do not recommend previously sent companies.
8. Return no more than 8 companies.
9. Global HQ must be in an eligible country, unless the Asia/Gulf
   regional headquarters exception applies.
10. Use evidence from the supplied feeds and search results.
11. If regional HQ is used, provide its country and written evidence.

OUTPUT FORMAT
-------------
Return ONLY valid JSON in this structure:

{{
    "companies": [
        {{
            "name": "Company name",
            "website": "https://example.com",
            "hq_country": "United States",
            "regional_hq_country": "Singapore",
            "regional_hq_evidence": "Evidence showing the company's regional headquarters in Singapore.",
            "estimated_size": 500,
            "reason": "One-line reason for selection"
        }}
    ]
}}

If information is unknown, do not invent it.
"""


def filter_shortlist(candidates, region, sent_names, sent_domains):
    """
    Apply duplicate and headquarters checks.

    Asia and Gulf companies may qualify through a proven
    regional headquarters, even if their global HQ is elsewhere.
    """

    if not isinstance(candidates, list):
        return []

    region_config = REGIONS[region]

    eligible_countries = {
        country.lower()
        for country in region_config.countries
    }

    selected = []
    seen_names = set(sent_names)
    seen_domains = set(sent_domains)

    for candidate in candidates:

        if not isinstance(candidate, dict):
            continue

        name = candidate.get("name", "")
        website = candidate.get("website", "")
        hq_country = candidate.get("hq_country", "")

        if not isinstance(name, str) or not name.strip():
            continue

        if not isinstance(hq_country, str):
            continue

        company_key = normalise_company_name(name)
        domain = normalise_domain(website)

        if not company_key or company_key in seen_names:
            continue

        if domain and domain in seen_domains:
            continue

        # Check whether global headquarters is in the region.
        global_hq_eligible = (
            hq_country.strip().lower() in eligible_countries
        )

        # Check the Asia/Gulf regional HQ exception.
        regional_hq_eligible = False

        if region_config.regional_hq_allowed:

            regional_country = candidate.get(
                "regional_hq_country", ""
            )

            regional_evidence = candidate.get(
                "regional_hq_evidence", ""
            )

            if not isinstance(regional_country, str):
                regional_country = ""

            if not isinstance(regional_evidence, str):
                regional_evidence = ""

            regional_hq_eligible = (
                regional_country.strip().lower() in eligible_countries
                and len(regional_evidence.strip()) >= 25
            )

        # Reject only if neither headquarters condition is satisfied.
        if not global_hq_eligible and not regional_hq_eligible:
            continue

        candidate["region"] = region

        selected.append(candidate)
        seen_names.add(company_key)

        if domain:
            seen_domains.add(domain)

        if len(selected) >= MAX_SHORTLIST:
            break

    return selected


# --------------------------------------------------
# MAIN DISCOVERY FUNCTION
# --------------------------------------------------

def discover_companies(region, gemini=None):
    """
    Discover and shortlist companies for one region.

    Workflow:
    1. Fetch remote job feeds.
    2. Group jobs by company.
    3. Remove previously recommended companies.
    4. Collect regional search snippets.
    5. Ask Gemini to shortlist up to 8 companies.
    6. Apply final Python-based filtering.
    """

    if region not in REGIONS:
        raise ValueError(f"Unknown region: {region}")

    print(f"\nStarting company discovery for: {region}")

    # Load previous recommendations.
    sent_names, sent_domains = get_sent_companies()

    # Step 1: Collect live remote job feeds.
    jobs = web.remote_job_feeds()

    print(f"Raw job postings collected: {len(jobs)}")

    # Step 2: Group postings by company.
    companies = group_jobs_by_company(jobs)
    companies = prioritise_companies(companies)

    # Remove already recommended companies.
    companies = [
        company
        for company in companies
        if normalise_company_name(company["name"]) not in sent_names
    ]

    companies = companies[:MAX_FEED_COMPANIES]

    print(f"Unique feed companies: {len(companies)}")

    # Step 3: Collect regional search snippets.
    snippets = collect_region_searches(region)

    print(f"Regional search snippets: {len(snippets)}")

    # Step 4: Ask Gemini to shortlist companies.
    prompt = build_shortlist_prompt(
        region,
        sent_names,
        sent_domains,
        companies,
        snippets,
    )

    try:
        if gemini is None:
            gemini = Gemini()

        contents = [
            {
                "role": "user",
                "parts": [{"text": prompt}],
            }
        ]

        response = gemini.json(
            contents,
            SHORTLIST_MODELS,
            generation_config={
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        )

    except (GeminiUnavailable, ValueError) as error:
        print(f"Gemini shortlisting failed: {error}")
        return []

    if not isinstance(response, dict):
        print("Gemini returned an unexpected response.")
        return []

    candidates = response.get("companies", [])

    # Step 5: Apply strict Python filtering.
    shortlist = filter_shortlist(
        candidates,
        region,
        sent_names,
        sent_domains,
    )

    print(f"Final company shortlist: {len(shortlist)}")

    return shortlist

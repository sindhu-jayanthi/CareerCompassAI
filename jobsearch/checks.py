
from urllib.parse import urlparse

from jobsearch.config import MIN_EMPLOYEES, REGIONS
from jobsearch.state import load_companies

# --------------------------------------------------
# COUNTRY ALIASES
# --------------------------------------------------

COUNTRY_ALIASES = {
    "uk": "united kingdom",
    "england": "united kingdom",
    "britain": "united kingdom",
    "great britain": "united kingdom",
    "usa": "united states",
    "us": "united states",
    "uae": "united arab emirates",
    "dubai": "united arab emirates",
    "ksa": "saudi arabia",
}

def normalise_country(country):
    """Convert country aliases into standard country names."""

    if not isinstance(country, str):
        return ""

    country = country.strip().lower()
    return COUNTRY_ALIASES.get(country, country)

# --------------------------------------------------
# COMPANY NAME AND DOMAIN NORMALISATION
# --------------------------------------------------

def normalise_name(name):
    """Remove common company suffixes for duplicate checking."""

    if not isinstance(name, str):
        return ""

    name = name.lower().strip()
    name = name.replace(".", "").replace(",", "")

    suffixes = (
        " incorporated",
        " corporation",
        " limited",
        " inc",
        " ltd",
        " llc",
        " gmbh",
        " pte",
        " plc",
        " corp",
    )

    for suffix in suffixes:
        if name.endswith(suffix):
            name = name[:-len(suffix)].strip()
            break

    return "".join(
        character for character in name
        if character.isalnum()
    )

def normalise_domain(website):
    """Extract a comparable domain from a website URL."""

    if not isinstance(website, str) or not website.strip():
        return ""

    website = website.strip()

    if "://" not in website:
        website = "https://" + website

    try:
        domain = urlparse(website).hostname

        if not domain:
            return ""

        return domain.lower().removeprefix("www.")

    except ValueError:
        return ""

# --------------------------------------------------
# PREVIOUSLY SENT COMPANIES
# --------------------------------------------------

def previously_sent(name, website):
    """Check whether the company was already recommended."""

    companies = load_companies()

    current_name = normalise_name(name)
    current_domain = normalise_domain(website)

    for company in companies:

        if isinstance(company, str):
            old_name = normalise_name(company)

            if current_name and old_name == current_name:
                return True

        elif isinstance(company, dict):

            old_name = company.get("name") or company.get(
                "company", ""
            )

            old_website = company.get("domain") or company.get(
                "website", ""
            )

            old_name = normalise_name(old_name)
            old_domain = normalise_domain(old_website)

            if current_name and old_name == current_name:
                return True

            if current_domain and old_domain == current_domain:
                return True

    return False

# --------------------------------------------------
# EVIDENCE VALIDATION HELPERS
# --------------------------------------------------

def is_remote_first(report):
    """Require an explicit affirmative remote-first status."""

    value = report.get("remote_first")

    if value is True:
        return True

    if not isinstance(value, str):
        return False

    value = value.strip().lower()

    affirmative_starts = (
        "yes",
        "true",
        "confirmed remote-first",
        "confirmed: remote-first",
        "remote-first",
        "remote first",
    )

    return value.startswith(affirmative_starts)
def has_regional_hq_proof(evidence):
    """
    Require evidence to explicitly refer to a headquarters.

    A general operational hub or hiring presence is not enough.
    """

    if not isinstance(evidence, str):
        return False

    evidence = evidence.strip().lower()

    if len(evidence) < 25:
        return False

    hq_terms = (
        "headquarters",
        "headquarter",
        "regional hq",
        "regional headquarters",
    )

    return any(term in evidence for term in hq_terms)

# --------------------------------------------------
# FINAL COMPANY QUALIFICATION
# --------------------------------------------------

def problems(report, region, disqualified=False):
    """
    Return every rule that the company fails.

    An empty list means the company passes.
    """

    issues = []

    if not isinstance(report, dict):
        return ["Invalid research report"]

    if disqualified:
        issues.append(
            "Company was disqualified by an earlier check"
        )

    if region not in REGIONS:
        return issues + [f"Unknown region: {region}"]

    # ----------------------------------------------
    # HEADQUARTERS CHECK
    # ----------------------------------------------

    hq_country = normalise_country(
        report.get("hq_country", "")
    )

    eligible_countries = {
        normalise_country(country)
        for country in REGIONS[region].countries
    }

    # Global headquarters is directly in the region.
    hq_is_eligible = hq_country in eligible_countries

    # Asia and Gulf allow a proven regional headquarters.
    regional_hq_is_eligible = False

    if region in ("asia", "gulf"):

        regional_hq_country = normalise_country(
            report.get("regional_hq_country", "")
        )

        regional_evidence = report.get(
            "regional_hq_evidence", ""
        )

        regional_hq_is_eligible = (
            regional_hq_country in eligible_countries
            and has_regional_hq_proof(regional_evidence)
        )

    if not hq_is_eligible and not regional_hq_is_eligible:
        issues.append(
            "Headquarters is outside the region or regional HQ "
            "evidence is insufficient"
        )

    # ----------------------------------------------
    # COMPANY SIZE
    # ----------------------------------------------

    employee_count = report.get("employee_count")

    if (
        not isinstance(employee_count, int)
        or isinstance(employee_count, bool)
    ):
        issues.append("Employee count is missing or invalid")

    elif employee_count < MIN_EMPLOYEES:
        issues.append(
            f"Company has fewer than {MIN_EMPLOYEES} employees"
        )

    # ----------------------------------------------
    # REMOTE-FIRST CHECK
    # ----------------------------------------------

    remote_evidence = report.get("remote_evidence", "")

    if not isinstance(remote_evidence, str):
        remote_evidence = ""

    if len(remote_evidence.strip()) < 20:
        issues.append("Insufficient remote-work evidence")

    if not is_remote_first(report):
        issues.append(
            "Company is not confirmed as remote-first"
        )

    # ----------------------------------------------
    # GLOBAL HIRING EVIDENCE
    # ----------------------------------------------

    global_evidence = report.get(
        "global_hiring_evidence", ""
    )

    if not isinstance(global_evidence, str):
        global_evidence = ""

    if len(global_evidence.strip()) < 15:
        issues.append("Insufficient global-hiring evidence")

    # ----------------------------------------------
    # COMPANY DESCRIPTION
    # ----------------------------------------------

    description = report.get("company_description", "")

    if not isinstance(description, str) or not description.strip():
        issues.append("Company description is missing")

    # ----------------------------------------------
    # SOURCES
    # ----------------------------------------------

    sources = report.get("sources", [])

    if not isinstance(sources, list):
        sources = []

    valid_sources = [
        source for source in sources
        if isinstance(source, str) and source.strip()
    ]

    if len(valid_sources) < 2:
        issues.append("Fewer than two valid sources")

    # ----------------------------------------------
    # PREVIOUSLY SENT COMPANY
    # ----------------------------------------------

    name = report.get("company_name", "")
    website = report.get("website", "")

    if previously_sent(name, website):
        issues.append("Company has already been recommended")

    return issues

# --------------------------------------------------
# FALLBACK COMPANY SCORING
# --------------------------------------------------

def score(report, region, disqualified=False):
    """
    Score a company when no company passes every rule.

    Base score: 100
    Each failed rule: -25
    India hiring: bonus
    Open roles: bonus
    Recent news: bonus

    Rejected or previously sent companies score -100.
    """

    if not isinstance(report, dict):
        return -100

    issues = problems(report, region, disqualified)

    # Never select rejected or previously sent companies.
    if disqualified:
        return -100

    if "Company has already been recommended" in issues:
        return -100

    result = 100 - (25 * len(issues))

    # India hiring is a bonus, never a rejection condition.
    if report.get("hires_from_india") is True:
        result += 10

    # Relevant open roles are a bonus.
    open_roles = report.get("open_roles", [])

    if isinstance(open_roles, list) and open_roles:
        result += 10

    # Recent news is a bonus.
    latest_news = report.get("latest_news", [])

    if isinstance(latest_news, list) and latest_news:
        result += 5

    return result
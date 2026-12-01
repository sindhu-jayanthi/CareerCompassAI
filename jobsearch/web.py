"""web.py is the application's connection to the outside world:
- Fetching remote job feeds.
- Searching the web using SearXNG and DDGS fallbacks.
- Reading company websites.
- Fetching Google News RSS.
- Accessing public job-board APIs
- Web searches.
-Downloading company websites.
-Reading and extracting webpage content.
-Fetching company news."""
from ddgs import DDGS
import httpx
import re
import os
from bs4 import BeautifulSoup
import time
from urllib.parse import urlparse, parse_qs, urljoin, quote_plus
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime


REMOVE_TAGS = [
    "script",
    "style",
    "noscript",
    "svg",
    "form",
    "iframe"
]
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


CLIENT = httpx.Client(
    headers={"User-Agent": USER_AGENT},
    timeout=25,
    follow_redirects=True

)
PROFILE_JOB_KEYWORDS = [
    # AI and Generative AI
    "AI",
    "Artificial Intelligence",
    "Generative AI",
    "GenAI",
    "LLM",
    "RAG",
    "AI Agent",
    "Chatbot",
    "Prompt Engineering",

    # Python and backend development
    "Python",
    "FastAPI",
    "Backend",
    "API",
    "Automation",

    # Technical and AI implementation roles
    "AI Engineer",
    "AI Application Developer",
    "AI Implementation",
    "Solutions Engineer",
    "Forward Deployed Engineer",

    # Business-facing technology roles
    "Technical Customer Success",
    "Technical Business Development",
    "AI Product",
    "Solutions Consultant",
]

# --------------------------------------------------
# REMOTE JOB FEEDS
# --------------------------------------------------

HIMALAYAS_SEARCH_TERMS = [
    "python",
    "artificial intelligence",
    "machine learning",
    "LLM",
    "backend",
    "software engineer",
]


def normalise_feed_job(source, job):
    """
    Convert jobs from different platforms into one
    consistent format for discover.py.
    """

    if not isinstance(job, dict):
        return None

    if source == "himalayas":
        company = job.get("companyName", "")
        title = job.get("title", "")

        restrictions = job.get("locationRestrictions", [])

        if isinstance(restrictions, list):
            location = ", ".join(
                item for item in restrictions
                if isinstance(item, str)
            )
        elif isinstance(restrictions, str):
            location = restrictions
        else:
            location = ""

        url = job.get("applicationLink", "")
        tags = job.get("categories", [])
        description = job.get("excerpt") or job.get("description", "")

    elif source == "remotive":
        company = job.get("company_name", "")
        title = job.get("title", "")
        location = job.get("candidate_required_location", "")
        url = job.get("url", "")
        tags = job.get("tags", [])
        description = job.get("description", "")

    elif source == "remoteok":
        company = job.get("company", "")
        title = job.get("position", "")
        location = job.get("location", "")
        url = job.get("url") or job.get("apply_url", "")
        tags = job.get("tags", [])
        description = job.get("description", "")

    else:
        return None

    if not isinstance(company, str) or not company.strip():
        return None

    if not isinstance(title, str) or not title.strip():
        return None

    if not isinstance(tags, list):
        tags = []

    return {
        "company": company.strip(),
        "title": title.strip(),
        "location": location if isinstance(location, str) else "",
        "url": url if isinstance(url, str) else "",
        "tags": tags,
        "description": description if isinstance(description, str) else "",
        "source": source,
    }



def fetch_himalayas_jobs():
    """Fetch six keyword searches, two pages each."""

    jobs = []
    endpoint = "https://himalayas.app/jobs/api/search"

    for keyword in HIMALAYAS_SEARCH_TERMS:

        for page in (1, 2):

            try:
                response = request(
                    "GET",
                    endpoint,
                    params={
                        "q": keyword,
                        "page": page,
                    }
                )

                if response is None:
                    continue

                data = response.json()

                if not isinstance(data, dict):
                    continue

                for job in data.get("jobs", []):
                    normalised = normalise_feed_job("himalayas", job)

                    if normalised:
                        jobs.append(normalised)

            except (ValueError, TypeError, AttributeError) as error:
                print(f"Himalayas feed parsing failed: {error}")
                continue

    return jobs


def fetch_remotive_jobs():
    """Fetch the Remotive software-development feed."""

    url = "https://remotive.com/api/remote-jobs"

    try:
        response = request(
            "GET",
            url,
            params={
                "category": "software-dev",
                "limit": 300,
            }
        )

        if response is None:
            return []

        data = response.json()

        if not isinstance(data, dict):
            return []

        jobs = []

        for job in data.get("jobs", []):
            normalised = normalise_feed_job("remotive", job)

            if normalised:
                jobs.append(normalised)

        return jobs

    except (ValueError, TypeError, AttributeError) as error:
        print(f"Remotive feed parsing failed: {error}")
        return []


def fetch_remoteok_jobs():
    """Fetch RemoteOK jobs matching the specified tags."""

    url = "https://remoteok.com/api"

    try:
        response = request(
            "GET",
            url,
            params={
                "tags": "python,ai,ml,llm,backend",
            }
        )

        if response is None:
            return []

        data = response.json()

        if not isinstance(data, list):
            return []

        jobs = []

        # The first item contains API terms and metadata,
        # not a job posting.
        for job in data[1:]:

            normalised = normalise_feed_job("remoteok", job)

            if normalised:
                jobs.append(normalised)

        return jobs

    except (ValueError, TypeError, AttributeError) as error:
        print(f"RemoteOK feed parsing failed: {error}")
        return []



def remote_job_feeds():
    """
    Collect remote job postings from all three sources.
    Each source is handled independently so one failure
    does not stop the remaining feeds.
    """

    all_jobs = []

    feed_sources = [
        ("Himalayas", fetch_himalayas_jobs),
        ("Remotive", fetch_remotive_jobs),
        ("RemoteOK", fetch_remoteok_jobs),
    ]

    for source_name, fetch_function in feed_sources:

        try:
            jobs = fetch_function()

            if isinstance(jobs, list):
                all_jobs.extend(jobs)

            print(
                f"{source_name}: "
                f"{len(jobs) if isinstance(jobs, list) else 0} jobs collected"
            )

        except Exception as error:
            print(f"{source_name} feed failed: {error}")
            continue

    print(f"Total remote jobs collected: {len(all_jobs)}")

    return all_jobs


def request(method, url, **kwargs):
    """Send an HTTP request with one retry for 429 and 5xx errors."""

    for attempt in range(2):

        try:
            response = CLIENT.request(method, url, **kwargs)

            if response.status_code == 429 or response.status_code >= 500:
                if attempt == 0:
                    time.sleep(2)
                    continue

            response.raise_for_status()

            return response

        except httpx.HTTPError as error:
            print(f"HTTP request failed: {error}")
            return None

    return None


def clean_query(query):
    """Replace hyphens between words with spaces."""

    query = re.sub(r"(?<=\w)-(?=\w)", " ", query)

    return query

def simplify_query(query):
    """Remove search operators from a query."""

    query = re.sub(r'"', '', query)

    query = re.sub(
        r'\bOR\b|\bAND\b',
        '',
        query,
        flags=re.IGNORECASE
    )

    query = re.sub(
        r'\bsite:\S+',
        '',
        query,
        flags=re.IGNORECASE
    )

    query = re.sub(r'\s+', ' ', query)

    return query.strip()

def search_searxng(query):
    """Search using SearXNG and return structured results."""

    searxng_url = os.getenv("SEARXNG_URL")

    # SearXNG may not be configured locally
    if not searxng_url:
        return []

    try:
        response = request(
            "GET",
            f"{searxng_url.rstrip('/')}/search",
            params={
                "q": query,
                "format": "json"
            }
        )

        if response is None:
            return []

        data = response.json()

        if not isinstance(data, dict):
            return []

        results = []

        for item in data.get("results", []):
            if not isinstance(item, dict):
                continue

            url = item.get("url")

            if not url:
                continue

            results.append({
                "title": item.get("title", ""),
                "url": url,
                "snippet": item.get("content", "")
            })

        return results

    except (ValueError, TypeError, AttributeError):
        return []

def search_ddgs(query):
    """Search using DDGS backends and return structured results."""

    backends = [
        "duckduckgo",
        "brave",
        "mojeek",
        "yahoo",
        "startpage"
    ]

    for backend in backends:

        try:
            with DDGS() as ddgs:

                search_results = ddgs.text(
                    query,
                    backend=backend,
                    max_results=10
                )

                results = []

                for item in search_results:

                    url = item.get("href")

                    if not url:
                        continue

                    results.append({
                        "title": item.get("title", ""),
                        "url": url,
                        "snippet": item.get("body", "")
                    })

                if results:
                    return results

        except Exception as error:
            print(f"DDGS {backend} search failed: {error}")
            continue

    return []

def search_duckduckgo_html(query):
    """Search DuckDuckGo's HTML page and extract results."""

    try:
        response = request(
            "GET",
            "https://html.duckduckgo.com/html/",
            params={"q": query}
        )

        if response is None:
            return []

        soup = BeautifulSoup(response.text, "html.parser")

        results = []

        for item in soup.select(".result"):

            link = item.select_one(".result__a")

            if not link:
                continue

            url = link.get("href", "")

            # Decode DuckDuckGo redirect URLs
            parsed_url = urlparse(url)

            if "uddg" in parse_qs(parsed_url.query):
                url = parse_qs(parsed_url.query)["uddg"][0]

            snippet_element = item.select_one(".result__snippet")

            results.append({
                "title": link.get_text(strip=True),
                "url": url,
                "snippet": (
                    snippet_element.get_text(" ", strip=True)
                    if snippet_element else ""
                )
            })

        return results

    except Exception as error:
        print(f"DuckDuckGo HTML search failed: {error}")
        return []

def deduplicate_results(results):
    """Remove duplicate search results using their URLs."""

    unique_results = []
    seen_urls = set()

    for item in results:
        if not isinstance(item, dict):
            continue

        url = item.get("url", "")
        if not isinstance(url, str):
            continue

        url_key = url.rstrip("/").lower()

        if not url_key or url_key in seen_urls:
            continue

        seen_urls.add(url_key)
        unique_results.append(item)

    return unique_results
def search(query):
    """Search using multiple engines with fallback."""

    query = clean_query(query)

    # First attempt: original query
    results = search_searxng(query)

    if results:
        return deduplicate_results(results)

    results = search_ddgs(query)

    if results:
        return deduplicate_results(results)

    results = search_duckduckgo_html(query)

    if results:
        return deduplicate_results(results)

    # Second attempt: simplified query
    simplified = simplify_query(query)

    if simplified and simplified != query:

        results = search_searxng(simplified)

        if results:
            return deduplicate_results(results)

        results = search_ddgs(simplified)

        if results:
            return deduplicate_results(results)

        results = search_duckduckgo_html(simplified)

        if results:
            return deduplicate_results(results)

    # Pause after all search attempts fail
    time.sleep(20)

    return []

ATS_PATTERNS = {
    "greenhouse": r"boards\.greenhouse\.io/([^/?#]+)",
    "lever": r"jobs\.lever\.co/([^/?#]+)",
    "ashby": r"jobs\.ashbyhq\.com/([^/?#]+)",
    "workable": r"apply\.workable\.com/([^/?#]+)"
}

def read_page(url):
    """Download a webpage and extract useful text and links."""

    try:
        response = request("GET", url)

        if response is None:
            return {"text": "", "links": []}

        soup = BeautifulSoup(response.text, "html.parser")

        # Remove unnecessary HTML elements
        for tag in REMOVE_TAGS:
            for element in soup.find_all(tag):
                element.decompose()

        page_text = soup.get_text(separator=" ", strip=True)
        page_text = page_text[:12000]

        links = []

        useful_keywords = [
            "career", "about", "remote", "culture",
            "linkedin", "greenhouse", "lever",
            "ashby", "workable", "jobs"
        ]

        for link in soup.find_all("a", href=True):

            href = link.get("href")
            link_text = link.get_text(" ", strip=True)

            combined = f"{link_text} {href}".lower()

            if any(keyword in combined for keyword in useful_keywords):
                full_url = urljoin(url, href)

                links.append({
                    "text": link_text,
                    "url": full_url
                })

        # Use Jina Reader if extracted text is too short
        if len(page_text) < 400:

            jina_url = f"https://r.jina.ai/{url}"
            jina_response = request("GET", jina_url)

            if jina_response is not None:
                page_text = jina_response.text[:12000]

        # Return must be outside the Jina condition
        return {
            "text": page_text,
            "links": links
        }

    except Exception as error:
        print(f"Page reading failed: {error}")
        return {"text": "", "links": []}

#It accepts the links list returned by read_page() and checks each URL against our four ATS patterns.
"""for example id this is the input : 
links = [
    {
        "text": "Careers",
        "url": "https://jobs.lever.co/openai"
    },
    {
        "text": "Jobs",
        "url": "https://boards.greenhouse.io/anthropic"
    }]
output will be: 
{
    "lever": "openai",
    "greenhouse": "anthropic"
}
"""
def find_ats_links(links):
    """Identify ATS job-board links and extract company slugs."""

    ats_links = {}

    for link in links:
        if not isinstance(link, dict):
            continue

        url = link.get("url", "")
        if not isinstance(url, str):
            continue

        for ats, pattern in ATS_PATTERNS.items():

            match = re.search(pattern, url, re.IGNORECASE)

            if match:
                ats_links[ats] = match.group(1)

    return ats_links
"""find_linkedin_company() should convert country-specific LinkedIn URLs into a standard format."""

def find_linkedin_company(links):
    """Find and standardize a LinkedIn company URL."""

    pattern = r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/company/([^/?#]+)"

    for link in links:
        if not isinstance(link, dict):
            continue

        url = link.get("url", "")
        if not isinstance(url, str):
            continue

        match = re.search(pattern, url, re.IGNORECASE)

        if match:
            slug = match.group(1)
            return f"https://www.linkedin.com/company/{slug}"

    return None
"""CareerCompass AI needs to research whether a company has recent developments, such as:
- New AI product launches.
- Funding announcements.
- Company expansion.
- Partnerships and acquisitions.
- Recent hiring activity.
According to your PDF, we'll use Google News RSS to retrieve news from the last 180 days, sort the articles by publication date, and return the newest 12."""

def news(company, topic):
    """Fetch the latest company news from Google News RSS."""

    query = f'"{company}" {topic} when:180d'

    url = (
        "https://news.google.com/rss/search"
        f"?q={quote_plus(query)}&hl=en-IN&gl=IN&ceid=IN:en"
    )

    try:
        response = request("GET", url)

        if response is None:
            return []

        root = ET.fromstring(response.content)

        articles = []

        for item in root.findall(".//item"):

            title = item.findtext("title", "")
            link = item.findtext("link", "")
            pub_date = item.findtext("pubDate", "")

            try:
                published = parsedate_to_datetime(pub_date)
            except (TypeError, ValueError, OverflowError):
                continue

            articles.append({
                "title": title,
                "url": link,
                "published": published,
                "_sort_timestamp": published.timestamp(),
            })

        articles.sort(
            key=lambda article: article["_sort_timestamp"],
            reverse=True
        )

        for article in articles:
            article.pop("_sort_timestamp", None)

        return articles[:12]

    except Exception as error:
        print(f"Google News RSS failed: {error}")
        return []
"""The function will:
1. Receive an ATS platform name and company slug.
2. Call the corresponding public API.
3. Extract job information.
4. Keep jobs matching our technical-role keywords.
5. Return a maximum of 25 relevant jobs"""
def job_board(ats, slug):
    """Fetch relevant job openings from a company's ATS."""

    endpoints = {
        "greenhouse": (
            f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
        ),
        "lever": (
            f"https://api.lever.co/v0/postings/{slug}?mode=json"
        ),
        "ashby": (
           f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
        ),
        "workable": (
           f"https://apply.workable.com/api/v1/widget/accounts/{slug}"
        )
    }

    if ats not in endpoints:
        return []

    response = request("GET", endpoints[ats])

    if response is None:
        return []

    try:
        data = response.json()

        if isinstance(data, dict):
            jobs = (
                data.get("jobs")
                or data.get("postings")
                or data.get("data")
                or []
            )
        else:
            jobs = data
        if not isinstance(jobs, list):
            return []

        relevant_jobs = []

        for job in jobs:
            if not isinstance(job, dict):
                continue

            title = (
                job.get("title")
                or job.get("text")
                or ""
            )
            if not isinstance(title, str):
                continue

            if not any(
                keyword.lower() in title.lower()
                for keyword in PROFILE_JOB_KEYWORDS
            ):
                continue

            location = ""

            if ats == "greenhouse":

                location_data = job.get("location", {})

                if isinstance(location_data, dict):
                    location = location_data.get("name", "")

                # Fallback: check office locations if available
                if not location:
                    offices = job.get("offices", [])

                    location = ", ".join(
                        office.get("location", "")
                        for office in offices
                        if isinstance(office, dict) and office.get("location")
                    )

            elif ats == "lever":

                categories = job.get("categories", {})
                if isinstance(categories, dict):
                  location = categories.get("location", "")

            elif ats == "ashby":

                location_data = job.get("location", "")
                if isinstance(location_data, dict):
                    location = (
                            location_data.get("name")
                            or location_data.get("location")
                            or ""
                    )
                else:
                    location = location_data

            elif ats == "workable":

                location_data = job.get("location", {})

                if isinstance(location_data, dict):
                    location = (
                            location_data.get("location_str")
                            or location_data.get("city")
                            or location_data.get("name")
                            or ""
                    )
                else:
                    location = location_data

            job_url = (
                job.get("absolute_url")
                or job.get("hostedUrl")
                or job.get("jobUrl")
                or job.get("url")
                or ""
            )
            if not isinstance(location, str):
                location = ""

            if not isinstance(job_url, str):
                job_url = ""
            relevant_jobs.append({
                "title": title,
                "url": job_url,
                "location": location
            })

            if len(relevant_jobs) >= 25:
                break

        return relevant_jobs

    except (ValueError, TypeError, AttributeError) as error:
        print(f"{ats} job-board parsing failed: {error}")
        return []

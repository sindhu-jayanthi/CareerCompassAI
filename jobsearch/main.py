
import argparse
import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

from jobsearch import web, discover, research, checks, writer, mailer
from jobsearch.config import REGIONS, IST
from jobsearch.gemini import Gemini, GeminiUnavailable, RESEARCH_MODELS
from jobsearch.state import (
    BASE_DIR,
    load_companies,
    save_companies,
    load_run_history,
    save_run_history,
    regions_due_now,
)


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

load_dotenv()

logger = logging.getLogger(__name__)

MAX_RUN_MINUTES = 40

DATA_DIR = BASE_DIR / "data"
DRY_RUN_DIR = DATA_DIR / "dry_runs"


# --------------------------------------------------
# RESEARCH PROMPT
# --------------------------------------------------

def build_research_prompt():
    """Build the system instructions for Gemini's research agent."""

    from jobsearch.profile import PROFILE

    return f"""
You are CareerCompass AI, an investigative company research agent.

Research companies thoroughly and prepare evidence-based reports
for remote job and consulting opportunities.

CANDIDATE PROFILE
-----------------
{PROFILE}

RESEARCH RULES
--------------

1. Use research tools to collect real information.
2. Do not rely on internal knowledge for current company facts.
3. Never invent employee counts, funding, revenue, hiring policies,
   job openings, leadership information or company news.
4. Support important findings with source URLs.
5. Prefer official websites, careers pages, job boards,
   leadership announcements and credible publications.
6. Distinguish verified facts from reasonable observations.
7. Leave unverifiable fields empty.
8. Verify whether the company is genuinely remote-first.
   A hybrid policy or occasional remote vacancies do not prove
   that the company is remote-first.
9. Verify international hiring separately from remote work.
   Having offices in multiple countries does not automatically
   prove global hiring.
10. Hiring candidates from India is a bonus, not a mandatory
    condition. Never make assumptions about India eligibility.
11. Use web_search, read_page, company_news, open_roles
    and submit_report.
12. Complete at least 8 tool calls before submitting.
13. Maximum 24 tool calls.
14. If a report is returned with missing research areas,
    continue investigating before submitting again.
    15. For regional headquarters, distinguish an officially
    established regional headquarters from an ordinary office,
    operational hub or hiring location.
15. For regional headquarters, distinguish an officially
    established regional headquarters from an ordinary office,
    operational hub or hiring location.
16. For remote-first and regional headquarters claims,
    provide factual explanations supported by source URLs.
    If evidence is unclear, state Unclear or leave it empty.

12-STEP RESEARCH PLAN
---------------------

1. Verify the company, website and LinkedIn page.
2. Establish headquarters, employee count, products and services.
3. Understand the business model, customers and competitors.
4. Investigate remote-first work and distributed teams.
5. Investigate global hiring and supported countries.
6. Investigate hiring from India without making assumptions.
7. Investigate growth, funding, expansion and momentum.
8. Investigate leadership direction and strategic priorities.
9. Investigate AI initiatives and technology stack.
10. Investigate team challenges, employee sentiment,
    hiring processes, compensation and watch-outs.
11. Find relevant live job openings.
12. Develop candidate-specific pitch angles and talking points.

REPORT REQUIREMENTS
-------------------

Populate the available report fields, including:

- Company name, website, LinkedIn and headquarters.
- Employee count, description, products and services.
- Business model and competitors.
- Remote-first and global hiring evidence.
- India hiring information.
- Growth and leadership direction.
- AI work and technology stack.
- Team pain points and employee sentiment.
- Money and business momentum.
- Pay, hiring process and watch-outs.
- Pitch angles and talking points.
- Latest news and open roles.
- Job or consulting fit and approach note.
- Source URLs.

For news include title, URL and date when available.
For roles include title, location, URL and description.

Empty fields are better than invented information.

Use function calling to perform research.
Submit the structured report using submit_report.
"""


# --------------------------------------------------
# REPORT NORMALISATION
# --------------------------------------------------

def _normalise(report):
    """Clean the research report before applying hard rules."""

    if not isinstance(report, dict):
        return {}

    report = dict(report)

    # Employee count: "1,200+" becomes 1200.
    employee_count = report.get("employee_count")

    if isinstance(employee_count, str):
        digits = re.sub(r"[^\d]", "", employee_count)
        report["employee_count"] = int(digits) if digits else None

    elif isinstance(employee_count, bool):
        report["employee_count"] = None

    elif not isinstance(employee_count, int):
        report["employee_count"] = None

    # Convert evidence arrays into strings for checks.py.
    for field in ("remote_evidence", "global_hiring_evidence"):
        value = report.get(field, "")

        if isinstance(value, list):
            report[field] = " ".join(
                str(item) for item in value if item
            )
        elif not isinstance(value, str):
            report[field] = ""

    # India hiring status.
    india_value = report.get("hires_from_india")

    if isinstance(india_value, bool):
        report["hires_from_india"] = india_value
    elif isinstance(india_value, str):
        report["hires_from_india"] = (
            india_value.strip().lower()
            in {"yes", "true", "confirmed"}
        )
    else:
        report["hires_from_india"] = False

    # Ensure list fields are lists.
    list_fields = [
        "products_services",
        "competitors",
        "india_hiring_evidence",
        "growth_evidence",
        "leadership_evidence",
        "ai_work_evidence",
        "pain_points_evidence",
        "employee_sentiment_evidence",
        "watch_outs",
        "pitch_angles",
        "talking_points",
        "tech_stack",
        "latest_news",
        "open_roles",
        "sources",
    ]

    for field in list_fields:
        if not isinstance(report.get(field), list):
            report[field] = []

    # Standardise LinkedIn company URL.
    linkedin = report.get("linkedin_url", "")

    if isinstance(linkedin, str) and linkedin.strip():
        parsed = urlparse(
            linkedin if "://" in linkedin else "https://" + linkedin
        )

        if parsed.hostname and parsed.hostname.lower().endswith(
            "linkedin.com"
        ):
            report["linkedin_url"] = (
                "https://www.linkedin.com"
                + parsed.path.rstrip("/")
                + "/"
            )

    # Add useful seed information to the report.
    website = report.get("website", "")

    if isinstance(website, str) and website.strip():
        report["website"] = website.strip()

        if website not in report["sources"]:
            report["sources"].append(website)

    # Add remote-work evidence URLs from the seed later in the pipeline.
    return report


def add_seed_sources(report, seed):
    """Add relevant homepage, careers and news URLs to report sources."""

    sources = report.setdefault("sources", [])

    if not isinstance(sources, list):
        sources = []
        report["sources"] = sources

    urls = []

    website = report.get("website")
    if isinstance(website, str) and website.strip():
        urls.append(website.strip())

    careers_url = seed.get("careers_url")
    if careers_url:
        urls.append(careers_url)

    for item in seed.get("news", []):
        if isinstance(item, dict):
            news_url = item.get("url") or item.get("link")
            if news_url:
                urls.append(news_url)

    for item in seed.get("search_results", []):
        if isinstance(item, dict) and item.get("url"):
            urls.append(item["url"])

    linkedin_url = seed.get("linkedin_url")
    if linkedin_url:
        urls.append(linkedin_url)

    for url in urls:
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            if url not in sources:
                sources.append(url)

    return report


# --------------------------------------------------
# INITIAL COMPANY RESEARCH
# --------------------------------------------------

def _seed(company):
    """
    Collect homepage, careers, search and news information
    before deep research.
    """

    website = company.get("website", "")

    empty_seed = {
        "homepage": "",
        "links": [],
        "linkedin_url": "",
        "ats_links": {},
        "careers_page": "",
        "careers_url": "",
        "search_results": [],
        "news": [],
    }

    if not isinstance(website, str) or not website.strip():
        return empty_seed

    try:
        homepage = web.read_page(website)
    except Exception as error:
        logger.warning("Homepage read failed: %s", error)
        homepage = {}

    if not isinstance(homepage, dict):
        homepage = {}

    homepage_text = homepage.get("text", "")[:5000]
    links = homepage.get("links", [])

    if not isinstance(links, list):
        links = []

    linkedin_url = web.find_linkedin_company(links)
    ats_links = web.find_ats_links(links)

    careers_url = ""

    for link in links:
        if not isinstance(link, dict):
            continue

        link_text = str(link.get("text", "")).lower()
        link_url = str(link.get("url", "")).lower()

        if any(
            word in link_text or word in link_url
            for word in ("career", "jobs", "remote")
        ):
            careers_url = link.get("url", "")
            break

    careers_text = ""

    if careers_url:
        try:
            careers_result = web.read_page(careers_url)

            if isinstance(careers_result, dict):
                careers_text = careers_result.get("text", "")[:4000]

                careers_links = careers_result.get("links", [])
                if isinstance(careers_links, list):
                    links.extend(careers_links)

                if not linkedin_url:
                    linkedin_url = web.find_linkedin_company(links)

                ats_links.update(web.find_ats_links(links))

        except Exception as error:
            logger.warning("Careers page read failed: %s", error)

    search_results = []

    try:
        query = (
            f'"{company.get("name", "")}" headquarters '
            "employee count remote work policy"
        )
        search_results = web.search(query)[:8]
    except Exception as error:
        logger.warning("Initial company search failed: %s", error)

    news = []

    try:
        news = web.news(
            company.get("name", ""),
            "company funding expansion AI hiring",
        )[:8]
    except Exception as error:
        logger.warning("Initial news retrieval failed: %s", error)

    return {
        "homepage": homepage_text,
        "links": links,
        "linkedin_url": linkedin_url or "",
        "ats_links": ats_links,
        "careers_page": careers_text,
        "careers_url": careers_url,
        "search_results": search_results,
        "news": news,
    }


# --------------------------------------------------
# QUICK QUALIFICATION CHECK
# --------------------------------------------------

def _quick_check(company, seed, region, gemini=None):
    """Apply the initial four-rule Gemini qualification check."""

    region_config = REGIONS[region]

    prompt = f"""
You are performing the initial company qualification check.

COMPANY:
{company.get("name", "")}

TARGET REGION:
{region_config.name}

ELIGIBLE COUNTRIES:
{", ".join(region_config.countries)}

COMPANY INFORMATION:
{seed}

Evaluate:

1. headquarters:
   Is the company's headquarters in the target region?
   For Asia and Gulf, a proven regional headquarters also counts.

2. size:
   Does the company have at least 100 employees?

3. remote:
   Is the company genuinely remote-first?

   Do not treat a hybrid company or a company with a few
   remote vacancies as remote-first.
   Look for evidence of a distributed workforce,
   a remote-first operating model or an explicit
   remote-first company policy.

4. global_hiring:
   Does the company hire employees across multiple countries?

For each criterion return exactly "yes", "no" or "unclear".
Do not guess.

Return ONLY JSON:

{{
    "headquarters": "yes",
    "size": "yes",
    "remote": "unclear",
    "global_hiring": "yes",
    "reason": "Brief explanation"
}}
"""

    def grade(current_prompt):
        contents = [{
            "role": "user",
            "parts": [{"text": current_prompt}],
        }]

        return gemini.json(
            contents,
            models=RESEARCH_MODELS,
            generation_config={"temperature": 0.1},
        )

    try:
        if gemini is None:
            gemini = Gemini()

        result = grade(prompt)

    except (GeminiUnavailable, ValueError) as error:
        logger.warning("Quick check unavailable: %s", error)
        return {
            "qualified": None,
            "checks": {},
            "reason": "Quick check unavailable; deep research will decide.",
        }

    if not isinstance(result, dict):
        return {
            "qualified": None,
            "checks": {},
            "reason": "Invalid quick-check response.",
        }

    valid_answers = {"yes", "no", "unclear"}
    checks_result = {}

    for key in ("headquarters", "size", "remote", "global_hiring"):
        answer = str(result.get(key, "unclear")).strip().lower()
        checks_result[key] = (
            answer if answer in valid_answers else "unclear"
        )

    if "no" in checks_result.values():
        return {
            "qualified": False,
            "checks": checks_result,
            "reason": result.get("reason", "A qualification rule failed."),
        }

    if checks_result["remote"] == "unclear":
        extra_results = []
        search_failed = False

        queries = [
            (
                f'"{company.get("name", "")}" '
                "remote work policy hiring countries"
            ),
            (
                f'"{company.get("name", "")}" '
                "careers remote anywhere"
            ),
        ]

        for query in queries:
            try:
                results = web.search(query)
                if results:
                    extra_results.extend(results)
            except Exception as error:
                logger.warning("Remote-work search failed: %s", error)
                search_failed = True

        if search_failed and not extra_results:
            return {
                "qualified": None,
                "checks": checks_result,
                "reason": "Search unavailable; deep research will decide.",
            }

        follow_up_prompt = f"""
Re-evaluate the company's remote-work status.

INITIAL CHECKS:
{checks_result}

ADDITIONAL SEARCH RESULTS:
{extra_results}

COMPANY:
{company.get("name", "")}

Does the company operate as a genuinely remote-first
organisation?
Remote vacancies alone, hybrid policies and occasional
work-from-home options are not sufficient evidence.

Return yes only when the company's remote-first operating
model is supported by evidence.

Return ONLY JSON:
{{
    "remote": "yes",
    "reason": "Evidence-based explanation"
}}

Use only yes, no or unclear. Do not guess.
"""

        try:
            follow_up = grade(follow_up_prompt)

            if isinstance(follow_up, dict):
                answer = str(
                    follow_up.get("remote", "unclear")
                ).strip().lower()

                if answer in valid_answers:
                    checks_result["remote"] = answer

        except (GeminiUnavailable, ValueError) as error:
            logger.warning("Second remote check unavailable: %s", error)
            return {
                "qualified": None,
                "checks": checks_result,
                "reason": "Second check unavailable; deep research will decide.",
            }

        if checks_result["remote"] != "yes":
            return {
                "qualified": False,
                "checks": checks_result,
                "reason": "Remote-first status could not be confirmed.",
            }

    return {
        "qualified": True,
        "checks": checks_result,
        "reason": result.get("reason", "Initial qualification passed."),
    }


# --------------------------------------------------
# RUN HISTORY
# --------------------------------------------------

def _today_key():
    return datetime.now(IST).strftime("%Y-%m-%d")


def _time_key():
    return datetime.now(IST).strftime("%H:%M")


def _record_attempt(region, attempt):
    """Append one attempt to today's region history."""

    history = load_run_history()
    today = _today_key()

    history.setdefault(today, {})
    history[today].setdefault(region, {
        "status": "pending",
        "attempts": [],
    })

    history[today][region]["attempts"].append(attempt)

    if attempt.get("status") == "sent":
        history[today][region]["status"] = "sent"
    elif attempt.get("status") == "failed":
        history[today][region]["status"] = "failed"

    save_run_history(history)


def _failed_attempts(region):
    history = load_run_history()
    today_data = history.get(_today_key(), {})
    region_data = today_data.get(region, {})

    return sum(
        1
        for attempt in region_data.get("attempts", [])
        if attempt.get("status") == "failed"
    )


def _send_failure_alert(region, error):
    """Send a short alert after the second failed attempt."""

    if _failed_attempts(region) != 2:
        return

    subject = f"CareerCompass AI: {region} briefing failed twice"

    plain_text = (
        f"The {region} company briefing has failed twice today.\n\n"
        f"Latest error: {error}\n\n"
        "The system will try again during a later scheduled run."
    )

    html_content = f"""
    <html>
    <body style="font-family:Arial,sans-serif;">
        <h2>CareerCompass AI - Run Alert</h2>
        <p>The {region} briefing has failed twice today.</p>
        <p><b>Latest error:</b> {error}</p>
        <p>The system will try again during a later scheduled run.</p>
    </body>
    </html>
    """

    try:
        mailer.send_email(subject, plain_text, html_content)
    except Exception:
        logger.exception("Could not send failure alert.")


# --------------------------------------------------
# DRY-RUN OUTPUT
# --------------------------------------------------

def save_dry_run(report, html_email, plain_text_email, region):
    """Save the research report and email preview for manual inspection."""

    DRY_RUN_DIR.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(IST).strftime("%Y%m%d-%H%M%S")
    company = re.sub(
        r"[^a-zA-Z0-9_-]",
        "_",
        str(report.get("company_name", "company")),
    )

    prefix = f"{region}_{company}_{timestamp}"

    html_path = DRY_RUN_DIR / f"{prefix}.html"
    text_path = DRY_RUN_DIR / f"{prefix}.txt"
    json_path = DRY_RUN_DIR / f"{prefix}.json"

    html_path.write_text(html_email, encoding="utf-8")
    text_path.write_text(plain_text_email, encoding="utf-8")
    json_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )

    logger.info("Dry-run files saved to %s", DRY_RUN_DIR)


# --------------------------------------------------
# COMPANY RESEARCH AND VALIDATION
# --------------------------------------------------

def research_candidates(region, candidates, start_time):
    """
    Research shortlisted companies.

    Returns:
        passing_reports: reports that pass every hard rule
        all_reports: all completed research reports and their problems
    """

    passing_reports = []
    all_reports = []

    system_instruction = build_research_prompt()

    for index, company in enumerate(candidates, start=1):

        elapsed_minutes = (time.monotonic() - start_time) / 60

        if elapsed_minutes >= MAX_RUN_MINUTES:
            logger.warning("40-minute research budget reached.")
            break

        logger.info(
            "Researching candidate %s of %s: %s",
            index,
            len(candidates),
            company.get("name"),
        )

        seed = _seed(company)

        elapsed_minutes = (time.monotonic() - start_time) / 60
        if elapsed_minutes >= MAX_RUN_MINUTES:
            logger.warning("40-minute research budget reached during initial research.")
            break

        quick_result = _quick_check(
            company=company,
            seed=seed,
            region=region,
        )

        elapsed_minutes = (time.monotonic() - start_time) / 60
        if elapsed_minutes >= MAX_RUN_MINUTES:
            logger.warning("40-minute research budget reached during qualification.")
            break

        if quick_result["qualified"] is False:
            logger.info(
                "Quick check rejected %s: %s",
                company.get("name"),
                quick_result["reason"],
            )
            continue

        try:
            result = research.research_company(
                company=company,
                system_instruction=system_instruction,
            )

        except (GeminiUnavailable, ValueError) as error:
            logger.warning(
                "Research failed for %s: %s",
                company.get("name"),
                error,
            )
            continue

        if not isinstance(result, dict) or not result.get("accepted"):
            logger.warning(
                "Research did not produce an accepted report for %s: %s",
                company.get("name"),
                result.get("error") if isinstance(result, dict) else result,
            )
            continue

        report = _normalise(result.get("report", {}))

        # Use known discovery/seed data only when report fields are absent.
        if not isinstance(report.get("company_name"), str) or not report["company_name"].strip():
            report["company_name"] = company.get("name", "")

        if not report.get("website"):
            report["website"] = company.get("website", "")

        if not report.get("linkedin_url"):
            report["linkedin_url"] = seed.get("linkedin_url", "")

        if not report.get("regional_hq_evidence"):
            report["regional_hq_evidence"] = company.get(
                "regional_hq_evidence", ""
            )

        if not report.get("regional_hq_country"):
            report["regional_hq_country"] = company.get(
                "regional_hq_country", ""
            )

        report = add_seed_sources(report, seed)

        problems = checks.problems(
            report,
            region,
            disqualified=False,
        )

        entry = {
            "report": report,
            "problems": problems,
            "score": checks.score(report, region, disqualified=False),
            "tool_calls": result.get("tool_calls", 0),
            "model_calls": result.get("model_calls", {}),
        }

        all_reports.append(entry)

        if not problems:
            passing_reports.append(entry)

    return passing_reports, all_reports


# --------------------------------------------------
# SELECT BEST REPORT
# --------------------------------------------------

def choose_report(passing_reports, all_reports):
    """Prefer a fully valid report; otherwise choose the best fallback."""

    if passing_reports:
        return passing_reports[0], False

    eligible = [
        item for item in all_reports
        if item["score"] > -100
    ]

    if not eligible:
        return None, False

    best = max(eligible, key=lambda item: item["score"])
    return best, True


# --------------------------------------------------
# EMAIL PREPARATION AND SENDING
# --------------------------------------------------

def add_warning_to_email(html_email, plain_text_email, problems):
    """Add the PDF's yellow double-check warning to fallback emails."""

    if not problems:
        return html_email, plain_text_email

    warning_items = "".join(
        f"<li>{str(problem)}</li>"
        for problem in problems
    )

    warning_html = f"""
    <div style="background:#fff4cc;border:1px solid #d6a72c;
                padding:14px;margin:20px 0;">
        <h3>Please double-check this company</h3>
        <p>This is the best available match, but it did not pass
        every qualification rule:</p>
        <ul>{warning_items}</ul>
    </div>
    """

    if "</body>" in html_email:
        html_email = html_email.replace(
            "</body>",
            warning_html + "</body>",
        )
    else:
        html_email += warning_html

    plain_text_email += (
        "\n\nPLEASE DOUBLE-CHECK THIS COMPANY\n"
        + "\n".join(f"- {problem}" for problem in problems)
    )

    return html_email, plain_text_email


def deliver_report(region, selected, dry_run=False):
    """Write and send one selected company briefing."""

    report = selected["report"]
    problems = selected["problems"]

    sections = writer.write_briefing(report)

    html_email, plain_text_email = writer.render(
        report,
        sections,
    )

    if problems:
        html_email, plain_text_email = add_warning_to_email(
            html_email,
            plain_text_email,
            problems,
        )

    company_name = report.get("company_name", "Company")
    subject = f"CareerCompass AI | {region.title()} | {company_name}"

    if dry_run:
        save_dry_run(
            report,
            html_email,
            plain_text_email,
            region,
        )
        logger.info("Dry run complete. Email was not sent.")
        return {
            "sent": False,
            "dry_run": True,
            "company": company_name,
            "warnings": problems,
        }

    mailer.send_email(
        subject=subject,
        plain_text=plain_text_email,
        html_content=html_email,
    )

    return {
        "sent": True,
        "dry_run": False,
        "company": company_name,
        "warnings": problems,
    }


# --------------------------------------------------
# PROCESS ONE REGION
# --------------------------------------------------

def process_region(region, dry_run=False):
    """Run the full discovery-to-email pipeline for one region."""

    if region not in REGIONS:
        raise ValueError(f"Unknown region: {region}")

    start_time = time.monotonic()

    tried = []
    passing_reports = []
    all_reports = []

    logger.info("Starting %s region briefing.", region)

    try:
        candidates = discover.discover_companies(region)

        if not candidates:
            raise RuntimeError("Discovery returned no companies.")

        logger.info("Shortlisted %s companies.", len(candidates))

        passing_reports, all_reports = research_candidates(
            region,
            candidates,
            start_time,
        )

        selected, fallback_used = choose_report(
            passing_reports,
            all_reports,
        )

        tried = [
            item.get("name", "")
            for item in candidates
        ]

        if selected is None:
            raise RuntimeError(
                "No usable company research report was produced."
            )

        delivery = deliver_report(
            region,
            selected,
            dry_run=dry_run,
        )

        if delivery["sent"]:
            report = selected["report"]

            domain = ""
            website = report.get("website", "")

            if isinstance(website, str) and website:
                domain = urlparse(
                    website if "://" in website else "https://" + website
                ).hostname or ""

                domain = domain.removeprefix("www.")

            companies = load_companies()

            companies.append({
                "name": report.get("company_name", ""),
                "domain": domain,
                "region": region,
                "date": _today_key(),
                "mode": report.get("job_or_consulting_fit", ""),
            })

            save_companies(companies)

        attempt = {
            "at": _time_key(),
            "status": "sent" if delivery["sent"] else "dry_run",
            "company": delivery["company"],
            "warnings": delivery["warnings"],
            "writer": "Gemini or Python fallback",
            "gemini_calls": selected.get("model_calls", {}),
            "tried": tried,
        }

        _record_attempt(region, attempt)

        return delivery

    except Exception as error:
        logger.exception("Region %s failed.", region)

        _record_attempt(region, {
            "at": _time_key(),
            "status": "failed",
            "error": str(error),
        })

        _send_failure_alert(region, error)

        return {
            "sent": False,
            "error": str(error),
            "region": region,
        }


# --------------------------------------------------
# RUN SELECTED REGIONS
# --------------------------------------------------

def run(regions, dry_run=False):
    """Process the requested regions one at a time."""

    results = {}

    for region in regions:
        results[region] = process_region(
            region,
            dry_run=dry_run,
        )

    return results


# --------------------------------------------------
# COMMAND-LINE ENTRY POINT
# --------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="CareerCompass AI company research and briefing system."
    )

    parser.add_argument(
        "--region",
        choices=list(REGIONS.keys()) + ["due"],
        help="Region to process, or due to process all currently due regions.",
    )

    parser.add_argument(
        "--due",
        action="store_true",
        help="Process all regions currently due.",
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Create email previews without sending emails.",
    )

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    if args.due or args.region == "due":
        regions = regions_due_now()

        if not regions:
            logger.info("No regions are due right now.")
            return

    elif args.region:
        regions = [args.region]

    else:
        parser.error("Specify --due or --region.")

    logger.info("Regions selected: %s", regions)

    results = run(
        regions,
        dry_run=args.dry_run,
    )

    for region, result in results.items():
        logger.info("%s result: %s", region, result)


if __name__ == "__main__":
    main()

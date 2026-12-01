
import json
import html
from pathlib import Path
from urllib.parse import urlparse

from jobsearch.gemini import Gemini, GeminiUnavailable, WRITER_MODELS
from jobsearch.profile import PROFILE


BASE_DIR = Path(__file__).resolve().parent.parent
SAMPLE_FILE = BASE_DIR / "samples" / "sample-canonical.md"

WRITER_KEYS = [
    "best_for",
    "why_match",
    "what_they_do",
    "business",
    "strengths",
    "remote_first",
    "india",
    "heading",
    "ai_work",
    "pain_points",
    "momentum",
    "employee_view",
    "pay_and_process",
    "watch_out",
    "pitch_angles",
    "talking_points",
    "tech_stack",
    "news",
    "roles",
    "approach_note",
]


def load_sample():
    """Load the approved sample briefing used as a style reference."""

    if not SAMPLE_FILE.exists():
        print("Warning: sample-canonical.md not found.")
        return ""

    return SAMPLE_FILE.read_text(encoding="utf-8")


def build_writer_prompt(report, sample):
    """Prepare the instructions and research data for Gemini."""

    return f"""
You are the writing assistant for CareerCompass AI.

Write a professional, clear company research briefing email.

CANDIDATE PROFILE:
{PROFILE}

APPROVED SAMPLE BRIEFING:
{sample}

COMPANY RESEARCH:
{json.dumps(report, ensure_ascii=False, indent=2)}

IMPORTANT RULES:
1. Use only facts present in the candidate profile and research.
2. Never invent company information, statistics, job openings or evidence.
3. Do not make unsupported claims.
4. Use simple professional English.
5. Avoid jargon and incomplete sentences.
6. Make the briefing useful for job opportunities and consulting opportunities.
7. Mention the candidate's actual projects when explaining the match.
8. If information is unavailable, return an empty string or empty list.
9. Keep the content concise and readable.
10. Return ONLY valid JSON.

Return exactly these keys:

{json.dumps(WRITER_KEYS, indent=2)}

For news, roles, tech_stack, pitch_angles and talking_points,
return lists where appropriate.

For all other fields, return readable strings.
"""


def normalise_sections(data):
    """Ensure all expected fields exist and have usable types."""

    if not isinstance(data, dict):
        data = {}

    sections = {}

    list_fields = {
        "news",
        "roles",
        "tech_stack",
        "pitch_angles",
        "talking_points",
    }

    for key in WRITER_KEYS:
        value = data.get(key)

        if key in list_fields:
            sections[key] = value if isinstance(value, list) else []
        else:
            sections[key] = value if isinstance(value, str) else ""

    return sections


def fallback_sections(report):
    """
    Build briefing sections directly from research facts
    when Gemini writing is unavailable.
    """

    report = report if isinstance(report, dict) else {}

    def get_text(key):
        value = report.get(key, "")

        if isinstance(value, str):
            return value

        if isinstance(value, list):
            return "; ".join(
                str(item) for item in value if item
            )

        if isinstance(value, dict):
            return "; ".join(
                f"{key}: {value}"
                for key, value in value.items()
                if value
            )

        return ""

    return normalise_sections({
        "best_for": get_text("job_or_consulting_fit"),
        "why_match": get_text("job_or_consulting_fit"),
        "what_they_do": get_text("company_description"),
        "business": (
            get_text("business_model")
            + (
                "\nCompetitors: " + get_text("competitors")
                if get_text("competitors") else ""
            )
        ),
        "strengths": get_text("strengths"),
        "remote_first": get_text("remote_evidence"),
        "india": get_text("india_hiring_evidence"),
        "heading": get_text("leadership_direction"),
        "ai_work": get_text("ai_work"),
        "pain_points": get_text("team_pain_points"),
        "momentum": get_text("money_momentum"),
        "employee_view": get_text("employee_sentiment"),
        "pay_and_process": get_text("pay_and_hiring_process"),
        "watch_out": get_text("watch_outs"),
        "pitch_angles": report.get("pitch_angles", []),
        "talking_points": report.get("talking_points", []),
        "tech_stack": report.get("tech_stack", []),
        "news": report.get("latest_news", []),
        "roles": report.get("open_roles", []),
        "approach_note": get_text("approach_note"),
    })

def write_briefing(report, gemini=None):
    """Ask Gemini to write the briefing, with a code fallback."""

    sample = load_sample()
    prompt = build_writer_prompt(report, sample)
    contents = [
        {
            "role": "user",
            "parts": [{"text": prompt}],
        }
    ]




    try:
        if gemini is None:
            gemini = Gemini()

        response = gemini.json(
            contents,
            WRITER_MODELS,
            generation_config={
                "temperature": 0.5,
                "responseMimeType": "application/json",
                "maxOutputTokens": 12000,
            },
        )

        return normalise_sections(response)

    except (GeminiUnavailable, ValueError) as error:
        print(f"Gemini writing unavailable: {error}")
        print("Using Python fallback sections.")

        return fallback_sections(report)


# --------------------------------------------------
# EMAIL CONTENT HELPERS
# --------------------------------------------------

def clean_text(value):
    """Convert a value into safe readable text."""

    if value is None:
        return ""

    if isinstance(value, dict):
        return " — ".join(
            str(item) for item in value.values() if item
        )

    if isinstance(value, list):
        return ", ".join(str(item) for item in value if item)

    return str(value)


def safe_http_url(value):
    """Allow only absolute HTTP(S) URLs in clickable email links."""
    if not isinstance(value, str):
        return ""
    value = value.strip()
    parsed = urlparse(value if "://" in value else "")
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    return value


def render_section(title, content):
    """Render one section as HTML."""

    if not content:
        return ""

    if isinstance(content, list):
        items = "".join(
            f"<li>{html.escape(clean_text(item))}</li>"
            for item in content
            if clean_text(item)
        )

        if not items:
            return ""

        if title == "Relevant Open Roles":
            body = f"<ol>{items}</ol>"
        else:
            body = f"<ul>{items}</ul>"

    else:
        body = (
            f"<p>{html.escape(clean_text(content))}</p>"
        )

    return f"""
    <div style="margin-bottom:20px;">
        <h3 style="color:#263746;">{html.escape(title)}</h3>
        {body}
    </div>
    """
def render_insider_panel(sections):
    """Render insider research findings in a highlighted panel."""

    insider_fields = [
        ("heading", "Where the Company Is Heading"),
        ("ai_work", "Their AI Work"),
        ("pain_points", "Team Challenges"),
        ("momentum", "Money and Momentum"),
        ("employee_view", "Employee Sentiment"),
        ("pay_and_process", "Pay and Hiring Process"),
        ("watch_out", "Things to Watch Out For"),
    ]

    content = ""

    for key, title in insider_fields:
        value = sections.get(key)

        if value:
            content += render_section(title, value)

    if not content:
        return ""

    return f"""
    <div style="background:#fff8e6;border-left:5px solid #c99a35;
                padding:18px;margin:24px 0;border-radius:4px;">
        <h2 style="color:#8a6418;margin-top:0;">
            Insider Insights
        </h2>
        {content}
    </div>
    """

def render(report, sections):
    """
    Build HTML and plain-text versions of the briefing.

    Returns:
        (html_email, plain_text_email)
    """

    report = report if isinstance(report, dict) else {}
    sections = normalise_sections(sections)

    company = clean_text(report.get("company_name")) or "Company"
    website = safe_http_url(clean_text(report.get("website")))
    linkedin = safe_http_url(clean_text(report.get("linkedin_url")))

    # At-a-glance details
    facts = [
        ("Headquarters", report.get("hq_country")),
        ("Employees", report.get("employee_count")),
        ("Funding / Revenue", report.get("funding_or_revenue")),
        ("Remote-first", report.get("remote_first")),
        ("Hires from India", report.get("hires_from_india")),
        ("Best fit", sections.get("best_for")),
    ]

    fact_rows = ""

    for label, value in facts:
        if isinstance(value, bool):
            value = "Yes" if value else "No"

        if value is not None and value != "":
            fact_rows += f"""
            <tr>
                <td style="padding:8px;border:1px solid #ddd;">
                    <b>{html.escape(label)}</b>
                </td>
                <td style="padding:8px;border:1px solid #ddd;">
                    {html.escape(clean_text(value))}
                </td>
            </tr>
            """

    section_titles = [
        ("why_match", "Why This Company Matches You"),
        ("what_they_do", "What They Do"),
        ("business", "Business Model and Competitors"),
        ("strengths", "Company Strengths"),
        ("remote_first", "Remote Work Evidence"),
        ("india", "Hiring in India"),
        ("heading", "Where the Company Is Heading"),
        ("ai_work", "Their AI Work"),
        ("pain_points", "Team Challenges"),
        ("momentum", "Money and Momentum"),
        ("employee_view", "Employee Sentiment"),
        ("pay_and_process", "Pay and Hiring Process"),
        ("watch_out", "Things to Watch Out For"),
        ("pitch_angles", "Your Pitch Angles"),
        ("talking_points", "Talking Points"),
        ("tech_stack", "Technology Stack"),
        ("news", "Latest News"),
        ("roles", "Relevant Open Roles"),
        ("approach_note", "Recommended Approach"),
    ]

    html_sections = ""
    text_sections = []

    insider_keys = {
        "heading",
        "ai_work",
        "pain_points",
        "momentum",
        "employee_view",
        "pay_and_process",
        "watch_out",
    }

    html_sections = ""
    text_sections = []

    for key, title in section_titles:

        # Insert the insider panel before pitch angles.
        if key == "pitch_angles":
            panel = render_insider_panel(sections)
            html_sections += panel

            insider_text = []

            insider_titles = {
                "heading": "Where the Company Is Heading",
                "ai_work": "Their AI Work",
                "pain_points": "Team Challenges",
                "momentum": "Money and Momentum",
                "employee_view": "Employee Sentiment",
                "pay_and_process": "Pay and Hiring Process",
                "watch_out": "Things to Watch Out For",
            }

            for insider_key, insider_title in insider_titles.items():
                value = sections.get(insider_key)

                if value:
                    insider_text.append(
                        f"{insider_title}\n{clean_text(value)}"
                    )

            if insider_text:
                text_sections.append(
                    "INSIDER INSIGHTS\n" + "\n\n".join(insider_text)
                )

        # Insider fields are rendered together in the panel.
        if key in insider_keys:
            continue

        content = sections.get(key)

        if not content:
            continue

        html_sections += render_section(title, content)

        if isinstance(content, list):
            text_content = "\n".join(
                f"- {clean_text(item)}"
                for item in content
                if clean_text(item)
            )
        else:
            text_content = clean_text(content)

        if text_content:
            text_sections.append(f"{title}\n{text_content}")

    links = ""

    if website:
        links += (
            f'<p><a href="{html.escape(website, quote=True)}">'
            "Company Website</a></p>"
        )

    if linkedin:
        links += (
            f'<p><a href="{html.escape(linkedin, quote=True)}">'
            "Company LinkedIn</a></p>"
        )

    sources = report.get("sources", [])

    source_html = ""

    if isinstance(sources, list):
        for source in sources:
            if isinstance(source, str) and source.strip():
                url = safe_http_url(source)
                if url:
                    source_html += (
                        f'<li><a href="{html.escape(url, quote=True)}">'
                        f'{html.escape(url)}</a></li>'
                    )
            elif isinstance(source, dict):
                url = safe_http_url(source.get("url", ""))
                title = source.get("title", url)

                if url:
                    source_html += (
                        f'<li><a href="{html.escape(url, quote=True)}">'
                        f'{html.escape(clean_text(title))}</a></li>'
                    )

    if source_html:
        html_sections += f"""
        <div style="margin-top:24px;">
            <h3>Sources</h3>
            <ul>{source_html}</ul>
        </div>
        """

    html_email = f"""
    <html>
    <body style="font-family:Arial,sans-serif;color:#263746;
                 line-height:1.6;max-width:760px;margin:auto;">

        <h1 style="color:#17324d;">
            {html.escape(company)}
        </h1>

        <p>Company Research Briefing</p>

        <h2 style="background:#f1f4f6;padding:12px;">
            At a Glance
        </h2>

        <table style="border-collapse:collapse;width:100%;">
            {fact_rows}
        </table>

        {html_sections}

        <div style="margin-top:24px;">
            {links}
        </div>

    </body>
    </html>
    """

    plain_text = (
        f"{company}\n"
        "Company Research Briefing\n\n"
        "AT A GLANCE\n"
        + "\n".join(
            f"{label}: {clean_text(value)}"
            for label, value in facts
            if value is not None and value != ""
        )
        + "\n\n"
        + "\n\n".join(text_sections)
        + "\n\n"
        + f"Website: {website}\n"
        + f"LinkedIn: {linkedin}\n"
    )

    if isinstance(sources, list):
        plain_text += "\nSOURCES\n"
        for source in sources:
            if isinstance(source, str):
                plain_text += f"- {source}\n"
            elif isinstance(source, dict) and source.get("url"):
                plain_text += (
                    f"- {source.get('title', source['url'])}: "
                    f"{source['url']}\n"
                )

    return html_email, plain_text

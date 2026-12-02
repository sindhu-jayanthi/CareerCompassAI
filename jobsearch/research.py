import json

from jobsearch.gemini import Gemini, GeminiUnavailable, RESEARCH_MODELS
from jobsearch import web


TOOLS = [
    {
        "functionDeclarations": [
            {
                "name": "web_search",
                "description": "Search the web and return up to 8 relevant results with titles, URLs and snippets.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "query": {
                            "type": "STRING",
                            "description": "The search query.",
                        }
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "read_page",
                "description": "Read a webpage and return clean text, up to 12000 characters, plus useful links.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "url": {
                            "type": "STRING",
                            "description": "The webpage URL to read.",
                        }
                    },
                    "required": ["url"],
                },
            },
            {
                "name": "company_news",
                "description": "Find company news from the last 180 days, newest first.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "company": {
                            "type": "STRING",
                            "description": "The company name.",
                        },
                        "topic": {
                            "type": "STRING",
                            "description": "The news topic to investigate.",
                        },
                    },
                    "required": ["company", "topic"],
                },
            },
            {
                "name": "open_roles",
                "description": "Find live AI, Python, backend or full-stack roles on a company's job board.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "ats": {
                            "type": "STRING",
                            "description": "The applicant tracking system: greenhouse, lever, ashby or workable.",
                        },
                        "slug": {
                            "type": "STRING",
                            "description": "The company's job-board identifier.",
                        },
                    },
                    "required": ["ats", "slug"],
                },
            },
            {
                "name": "submit_report",
                "description": (
                    "Submit the completed company research report. "
                    "Use evidence from research tools. If information cannot "
                    "be verified, leave the relevant field empty."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        # Company basics
                        "company_name": {"type": "STRING"},
                        "website": {"type": "STRING"},
                        "linkedin_url": {"type": "STRING"},
                        "hq_country": {
                             "type": "STRING",
                            "description": "The company's global headquarters country."
                            },
                        "hq_city": {"type": "STRING"},

                        "regional_hq_country": {
                            "type": "STRING",
                            "description": (
                                 "Country of the company's officially established regional "
                                 "headquarters. Do not use an ordinary office, operational "
                                 "hub, hiring location or employee presence as a regional HQ. "
                                 "Leave empty if a regional headquarters cannot be verified."
                            )
                        },
                        "regional_hq_evidence": {
                            "type": "STRING",
                                "description": (
                                 "Source-based evidence explicitly establishing that the "
                                 "company has a regional headquarters in the identified "
                                 "country. Explain the headquarters function and include "
                                 "supporting facts. A general office, operational hub or "
                                 "recruitment presence is not sufficient. Leave empty if "
                                 "not verified."
                            )
                        },
                        "employee_count": {"type": "INTEGER"},
                        "funding_or_revenue": {"type": "STRING"},
                        "company_description": {"type": "STRING"},
                        "products_services": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                        },

                        # Business understanding
                        "business_model": {"type": "STRING"},
                        "competitors": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                        },

                        # Remote work and hiring evidence
                        "remote_first": {
                            "type": "STRING",
                            "description": (
                                "State Yes only when reliable evidence establishes that "
                                 "the company operates as a remote-first organisation. "
                                 "A hybrid policy, occasional work-from-home option, or "
                                 "remote vacancies alone do not establish remote-first "
                                 "status. State No when evidence contradicts remote-first "
                                 "status. State Unclear when it cannot be verified."
                            )
                        },
                        "remote_evidence": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                            "description":(
                                "Provide specific source-based evidence supporting the "
                                "remote-first status. Include the policy, distributed "
                                "workforce information or other relevant facts. Do not "
                                "submit only a URL without explaining what it establishes.")
                        },
                        "global_hiring": {
                            "type": "STRING",
                            "description": (
                                "State whether the company hires across countries. "
                               "Distinguish actual international hiring from merely "
                               "having offices in multiple countries."
                            )
                        },
                        "global_hiring_evidence": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                            "description": (
                                "Provide specific evidence of hiring across countries, "
                                 "such as international job locations, country eligibility "
                                 "or a documented global hiring policy."
                            )
                        },
                        "hires_from_india": {"type": "STRING"},
                        "india_hiring_evidence": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                        },

                        # Company insights
                        "growth": {"type": "STRING"},
                        "growth_evidence": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                        },
                        "leadership_direction": {"type": "STRING"},
                        "leadership_evidence": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                        },
                        "ai_work": {"type": "STRING"},
                        "ai_work_evidence": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                        },
                        "team_pain_points": {"type": "STRING"},
                        "pain_points_evidence": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                        },
                        "employee_sentiment": {"type": "STRING"},
                        "employee_sentiment_evidence": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                        },
                        "money_momentum": {"type": "STRING"},
                        "pay_and_hiring_process": {"type": "STRING"},
                        "watch_outs": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                        },

                        # User-specific opportunities
                        "pitch_angles": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                        },
                        "talking_points": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                        },
                        "tech_stack": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                        },
                        "latest_news": {
                            "type": "ARRAY",
                            "items": {
                                "type": "OBJECT",
                                "properties": {
                                    "title": {"type": "STRING"},
                                    "url": {"type": "STRING"},
                                    "date": {"type": "STRING"},
                                },
                            },
                        },
                        "open_roles": {
                            "type": "ARRAY",
                            "items": {
                                "type": "OBJECT",
                                "properties": {
                                    "title": {"type": "STRING"},
                                    "location": {"type": "STRING"},
                                    "url": {"type": "STRING"},
                                    "description": {"type": "STRING"},
                                },
                            },
                        },
                        "job_or_consulting_fit": {"type": "STRING"},
                        "approach_note": {"type": "STRING"},

                        # Research references
                        "sources": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                        },
                    },
                    "required": [
                        "company_name",
                        "website",
                        "hq_country",
                        "company_description",
                        "business_model",
                        "sources",
                    ],
                },
            },
        ]
    }
]


# The nine insight areas required by the research depth gate.
# These are normalized Python keys corresponding to the PDF's labels.
INSIGHT_FIELDS = {
    "business_model": "Business model",
    "growth": "Growth",
    "leadership_direction": "Leadership direction",
    "ai_work": "AI work",
    "team_pain_points": "Team pain points",
    "employee_sentiment": "Employee sentiment",
    "pitch_angles": "Pitch angles",
    "talking_points": "Talking points",
    "open_roles": "Open roles",
}


def web_search(query):
    """Search the web using the existing web.py module."""
    return web.search(query)


def read_page(url):
    """Read a webpage using the existing web.py module."""
    return web.read_page(url)


def company_news(company, topic):
    """Retrieve recent news about a company and a specific topic."""
    return web.news(company, topic)


def open_roles(ats, slug):
    """Retrieve relevant job openings from a company's ATS."""
    return web.job_board(ats, slug)


def submit_report(report):
    """Receive the completed research report from Gemini."""
    return report


TOOL_FUNCTIONS = {
    "web_search": web_search,
    "read_page": read_page,
    "company_news": company_news,
    "open_roles": open_roles,
    "submit_report": submit_report,
}


def execute_tool(name, args):
    """Execute a Gemini-requested tool and return JSON-compatible data."""
    function = TOOL_FUNCTIONS.get(name)

    if function is None:
        return {"error": f"Unknown tool: {name}"}

    try:
        if not isinstance(args, dict):
            return {"error": "Tool arguments must be a dictionary."}

        result = function(**args)
        return json.loads(json.dumps(result, default=str))

    except Exception as error:
        # Return errors to Gemini instead of crashing the agent.
        return {"error": str(error)}


def extract_response(response):
    """Extract Gemini's response content and function calls."""
    if not isinstance(response, dict):
        return None, [], ""

    candidates = response.get("candidates", [])

    if not candidates or not isinstance(candidates[0], dict):
        return None, [], ""

    model_content = candidates[0].get("content", {})
    if not isinstance(model_content, dict):
        return None, [], ""

    parts = model_content.get("parts", [])
    if not isinstance(parts, list):
        return model_content, [], ""

    function_calls = []
    text_response = []

    for part in parts:
        if not isinstance(part, dict):
            continue

        if isinstance(part.get("functionCall"), dict):
            function_calls.append(part["functionCall"])

        if isinstance(part.get("text"), str):
            text_response.append(part["text"])

    return model_content, function_calls, "\n".join(text_response)


def _compact(contents):
    """Keep the 3 newest tool results in full; shorten older results."""
    compacted = json.loads(json.dumps(contents, default=str))
    tool_results = []

    for turn_index, turn in enumerate(compacted):
        for part_index, part in enumerate(turn.get("parts", [])):
            if isinstance(part, dict) and "functionResponse" in part:
                tool_results.append((turn_index, part_index))

    # Keep the 3 newest tool results unchanged.
    older_results = tool_results[:-3]

    for turn_index, part_index in older_results:
        function_response = compacted[turn_index]["parts"][part_index][
            "functionResponse"
        ]
        response_data = function_response.get("response", {})
        response_text = json.dumps(response_data, default=str)

        if len(response_text) > 1800:
            function_response["response"] = {
                "compacted": response_text[:1800]
            }

    return compacted


def validate_submission(report, tool_calls, rejection_count):
    """Check whether the report meets the research depth requirements."""
    missing_fields = []
    empty_count = 0

    for field, label in INSIGHT_FIELDS.items():
        value = report.get(field)
        is_empty = (
            value is None
            or (isinstance(value, str) and not value.strip())
            or value == []
            or value == {}
        )

        if is_empty:
            empty_count += 1
            missing_fields.append(label)

    insufficient_steps = tool_calls < 8

    if insufficient_steps:
        missing_fields.append(
            f"Minimum 8 tool calls required; completed {tool_calls}"
        )

    needs_more_research = insufficient_steps or empty_count >= 4

    # Allow a maximum of two rejections, as specified in the research flow.
    if needs_more_research and rejection_count < 2:
        return {
            "accepted": False,
            "report": report,
            "missing": missing_fields,
            "rejection_count": rejection_count + 1,
        }

    return {
        "accepted": True,
        "report": report,
        "missing": missing_fields,
        "rejection_count": rejection_count,
    }


def handle_submission(args, tool_calls, rejection_count):
    """Validate Gemini's report before accepting submission."""

    if not isinstance(args, dict):
        return {
            "accepted": False,
            "error": "Submission arguments must be a dictionary.",
        }

    # The tool schema defines report fields directly in args.
    report = args

    return validate_submission(
        report=report,
        tool_calls=tool_calls,
        rejection_count=rejection_count,
    )


def research_company(company, system_instruction, gemini=None):
    """Research one company using Gemini function calling."""
    try:
        if gemini is None:
            gemini = Gemini()
    except (GeminiUnavailable, ValueError) as error:
        return {
            "accepted": False,
            "error": str(error),
            "tool_calls": 0,
            "rejection_count": 0,
        }

    contents = [
        {
            "role": "user",
            "parts": [{"text": f"Research this company: {company}"}],
        }
    ]

    # Track which model generated each conversation turn.
    turn_models = [None]

    tool_calls = 0
    rejection_count = 0
    text_only_turns = 0

    while tool_calls < 24:
        try:
            response = gemini.generate(
                contents=contents,
                models=RESEARCH_MODELS,
                tools=TOOLS,
                return_response=True,
                turn_models=turn_models,
                system_instruction=system_instruction,
            )
        except GeminiUnavailable as error:
            return {
                "accepted": False,
                "error": str(error),
                "tool_calls": tool_calls,
            }

        model_content, function_calls, text_response = extract_response(
            response
        )

        if model_content is None:
            return {
                "accepted": False,
                "error": "Gemini returned no valid response.",
                "tool_calls": tool_calls,
            }

        # Preserve the complete model response, including signatures.
        contents.append(model_content)
        turn_models.append(gemini.last_model)

        if not function_calls:
            text_only_turns += 1

            if text_only_turns >= 3:
                return {
                    "accepted": False,
                    "error": "Gemini did not request a research tool.",
                    "text_response": text_response,
                    "tool_calls": tool_calls,
                }

            contents.append(
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                "Continue the research using the available tools. "
                                "Do not provide a final answer yet. "
                                "Submit your report using submit_report when ready."
                            )
                        }
                    ],
                }
            )
            turn_models.append(None)
            continue

        text_only_turns = 0
        function_response_parts = []

        for call in function_calls:
            if tool_calls >= 24:
                break

            if not isinstance(call, dict):
                continue

            name = call.get("name")
            args = call.get("args", {})
            tool_calls += 1

            if name == "submit_report":
                result = handle_submission(
                    args=args,
                    tool_calls=tool_calls,
                    rejection_count=rejection_count,
                )
                rejection_count = result.get(
                    "rejection_count", rejection_count
                )

                if result.get("accepted"):
                    result["tool_calls"] = tool_calls
                    result["model_calls"] = dict(gemini.calls)
                    return result
            else:
                result = execute_tool(name, args)

            function_response_parts.append(
                {
                    "functionResponse": {
                        "name": name,
                        "response": {
                            "result": result
                        },
                    }
                }
            )

        if function_response_parts:
            contents.append(
                {
                    "role": "user",
                    "parts": function_response_parts,
                }
            )
            turn_models.append(None)

        contents = _compact(contents)

        # Remind Gemini to submit when two tool calls remain in the budget.
        if tool_calls >= 22:
            contents.append(
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                "You are approaching the 24-tool-call limit. "
                                "Submit your report now using submit_report. "
                                "Ensure all core research fields are populated."
                            )
                        }
                    ],
                }
            )
            turn_models.append(None)

    return {
        "accepted": False,
        "error": "The 24-tool-call research budget was exhausted.",
        "tool_calls": tool_calls,
        "rejection_count": rejection_count,
        "model_calls": dict(gemini.calls),
    }

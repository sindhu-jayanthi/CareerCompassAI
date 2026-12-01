
import os
import json
import time
import httpx
from collections import defaultdict, deque
from dotenv import load_dotenv

"""1. Initializes the client: Loads the API key and prepares call tracking.
2. Builds the endpoint: Uses the selected Gemini model.
3. Authenticates: Sends the key through the x-goog-api-key header.
4. Sends the request: Posts the conversation contents and optional generation settings.
5. Handles errors: Converts unsuccessful API responses into _ApiError.
6. Tracks calls: Counts  API request attempts by model.
Important: This is only the basic request layer. We have implemented model switching, retries, quota handling or pacing."""

load_dotenv()

API_KEY = os.getenv("GEMINI_API_KEY")

BASE_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models"
)
THOUGHT_SIGNATURE_PLACEHOLDER = "context_engineering_is_the_way_to_go"

RESEARCH_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
]

WRITER_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
]

SHORTLIST_MODELS = WRITER_MODELS


class GeminiUnavailable(Exception):
    """Raised when all available Gemini models fail."""
    pass


class _ApiError(Exception):
    """Represents an error returned by the Gemini API."""

    def __init__(self, status_code, message, details=None):
        self.status_code = status_code
        self.message = message
        self.details = details or {}
        super().__init__(message)

    def kind(self):
        """
        Classify Gemini API errors into:
        daily, minute, retry, or fatal.
        """

        # Check Google's quota details
        details = self.details.get("details", [])

        for detail in details:
            if not isinstance(detail, dict):
                continue

            # Check quota violation information
            violations = detail.get("violations", [])

            for violation in violations:
                if not isinstance(violation, dict):
                    continue

                quota_id = str(violation.get("quotaId", "")).lower()

                if "perday" in quota_id or "per_day" in quota_id:
                    return "daily"

                if "perminute" in quota_id or "per_minute" in quota_id:
                    return "minute"

            # A retryDelay indicates a temporary quota restriction
            if detail.get("retryDelay"):
                return "minute"

        # Classify based on HTTP status
        if self.status_code in (500, 502, 503, 504):
            return "retry"

        if self.status_code in (400, 401, 403, 404):
            return "fatal"

        if self.status_code == 429:
            return "minute"

        return "fatal"

class Gemini:

    def __init__(self, api_key=API_KEY):
        self.last_model = None
        if not api_key:
            raise ValueError("GEMINI_API_KEY is missing from .env")

        self.api_key = api_key
        self.calls = defaultdict(int)
        self.exhausted_models = set()
        self.last_call = {}
        self.token_usage = defaultdict(deque)
        self.min_token_limit = 200_000
        self.client = httpx.Client(timeout=60.0)

    def _request(self, model, contents, generation_config=None, tools=None,system_instruction=None,):

        url = f"{BASE_URL}/{model}:generateContent"
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }

        payload = {
            "contents": contents,
        }
        if system_instruction:
            payload["systemInstruction"] = {
                "parts": [
                    {"text": system_instruction}
                ]
            }
        if tools:
            payload["tools"] = tools

        if generation_config:
            payload["generationConfig"] = generation_config
        self._pace(model, payload)
        self.calls[model] += 1
        response = self.client.post(
            url,
            headers=headers,
            json=payload,
        )

        try:
            data = response.json()
        except ValueError:
            data = {}

        if response.status_code != 200:
            error_data = data.get("error", {})

            raise _ApiError(
                status_code=response.status_code,
                message=error_data.get("message", response.text),
                details=error_data,
            )


        return data

    def _retry_delay(self, error):
        """Read Google's requested retry delay, capped at 65 seconds."""

        details = error.details.get("details", [])

        for detail in details:
            if not isinstance(detail, dict):
                continue

            retry_delay = detail.get("retryDelay")

            if retry_delay:
                try:
                    seconds = float(
                        retry_delay.lower().replace("s", "")
                    )
                    return min(seconds, 65)
                except (ValueError, AttributeError):
                    pass

        return 8




    def generate(
            self,
            contents,
            models,
            generation_config=None,
            tools=None,
            return_response=False,
            turn_models=None,
            system_instruction=None,
    ):
        """
        Try models in order.

        Pass 1: One retry after 8 seconds for temporary failures.
        Pass 2: If all models fail, retry after 30 and 90 seconds.
        """

        models = [
            model for model in models
            if model not in self.exhausted_models
        ]

        if not models:
            raise GeminiUnavailable("All Gemini models are exhausted.")

        last_error = None
        fatal_models = set()

        # Pass 1: Fast attempts
        for model in models:
            for attempt in range(2):
                try:
                    request_contents = (
                        self._strip_signatures(contents, turn_models, model)
                        if turn_models is not None
                        else contents
                    )
                    response = self._request(
                        model,
                        request_contents,
                        generation_config,
                        tools,
                        system_instruction=system_instruction,
                    )

                    if return_response:
                        candidates = response.get("candidates", [])

                        if candidates:
                            parts = candidates[0].get(
                                "content", {}
                            ).get("parts", [])

                            has_content = any(
                                isinstance(part, dict)
                                and (
                                        part.get("text")
                                        or part.get("functionCall")
                                )
                                for part in parts
                            )

                            if has_content:
                                self.last_model = model
                                return response

                    text = self._extract_text(response)

                    if not text:
                        raise _ApiError(
                            503,
                            "Gemini returned an empty answer",
                        )

                    self.last_model = model

                    if return_response:
                        return response

                    return text

                except _ApiError as error:
                    last_error = error
                    kind = error.kind()

                    if kind == "daily":
                        self.exhausted_models.add(model)
                        break

                    if kind == "fatal":
                        fatal_models.add(model)
                        break

                    if kind == "minute":
                        time.sleep(self._retry_delay(error))
                        continue

                    if kind == "retry" and attempt == 0:
                        time.sleep(8)
                        continue

                    break

                except httpx.HTTPError as error:
                    last_error = error
                    break

        # Pass 2: Patient retries
        for model in models:
            if model in self.exhausted_models or model in fatal_models:
                continue

            for delay in (30, 90):
                time.sleep(delay)

                try:
                    request_contents = (
                        self._strip_signatures(contents, turn_models, model)
                        if turn_models is not None
                        else contents
                    )

                    response = self._request(
                        model,
                        request_contents,
                        generation_config,
                        tools,
                        system_instruction=system_instruction,
                    )

                    if return_response:
                        candidates = response.get("candidates", [])

                        if candidates:
                            parts = candidates[0].get(
                                "content", {}
                            ).get("parts", [])

                            has_content = any(
                                isinstance(part, dict)
                                and (
                                        part.get("text")
                                        or part.get("functionCall")
                                )
                                for part in parts
                            )

                            if has_content:
                                self.last_model = model
                                return response

                    text = self._extract_text(response)

                    if not text:
                        raise _ApiError(
                            503,
                            "Gemini returned an empty answer",
                        )

                    self.last_model = model

                    if return_response:
                        return response

                    return text

                except _ApiError as error:
                    last_error = error
                    kind = error.kind()

                    if kind == "daily":
                        self.exhausted_models.add(model)
                        break

                    if kind == "fatal":
                        fatal_models.add(model)
                        break

                    if kind == "minute":
                        time.sleep(self._retry_delay(error))

                except httpx.HTTPError as error:
                    last_error = error

        raise GeminiUnavailable(
            f"All Gemini models failed. Last error: {last_error}"
        )

    def _extract_text(self, response):
        """Extract generated text from the Gemini response."""

        candidates = response.get("candidates", [])

        if not candidates:
            return ""

        content = candidates[0].get("content", {})
        parts = content.get("parts", [])

        return "".join(
            part.get("text", "")
            for part in parts
            if isinstance(part, dict)
        ).strip()

    def _pace(self, model, payload):
        """Respect per-minute request and token limits."""

        now = time.time()

        # Flash-Lite and Flash have different request intervals
        if "lite" in model.lower():
            min_interval = 4.5
        else:
            min_interval = 13

        # Enforce minimum time between requests to this model
        last = self.last_call.get(model, 0)
        elapsed = now - last

        if elapsed < min_interval:
            time.sleep(min_interval - elapsed)

        # Estimate tokens: request size divided by 3
        estimated_tokens = len(
            json.dumps(payload, ensure_ascii=False)
        ) / 3
        if estimated_tokens > self.min_token_limit:
            raise ValueError(
                "Request exceeds the 200,000-token safety limit."
            )

        usage = self.token_usage[model]

        # Remove requests older than 60 seconds
        now = time.time()

        while usage and now - usage[0][0] >= 60:
            usage.popleft()

        # Wait if the next request would exceed 200,000 tokens
        while sum(tokens for _, tokens in usage) + estimated_tokens > self.min_token_limit:
            if not usage:
                break

            wait_time = max(0, 60 - (time.time() - usage[0][0]))
            time.sleep(wait_time)

            now = time.time()

            while usage and now - usage[0][0] >= 60:
                usage.popleft()

        # Record this request
        self.last_call[model] = time.time()
        usage.append((time.time(), estimated_tokens))
    #Gemini should be instructed to return JSON using responseMimeType.
    @staticmethod
    def parse_json(text):
        """Parse JSON, including responses wrapped in Markdown fences."""

        text = text.strip()

        # Remove Markdown code fences
        if text.startswith("```"):
            lines = text.splitlines()

            if lines[-1].strip() == "```":
                lines = lines[1:-1]
            else:
                lines = lines[1:]

            text = "\n".join(lines).strip()

        # Extract JSON if extra text surrounds it
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            start = text.find("{")
            end = text.rfind("}")

            if start != -1 and end != -1:
                return json.loads(text[start:end + 1])

            start = text.find("[")
            end = text.rfind("]")

            if start != -1 and end != -1:
                return json.loads(text[start:end + 1])

            raise
    def json(self, contents, models, generation_config=None):
        """Generate and parse JSON, retrying invalid responses up to 3 times."""

        config = dict(generation_config or {})
        config["responseMimeType"] = "application/json"

        last_error = None

        for attempt in range(3):
            current_contents = contents

            if attempt > 0:
                current_contents = contents + [
                    {
                        "role": "user",
                        "parts": [
                            {
                                "text": "Return ONLY valid JSON. "
                                        "Do not include explanations "
                                        "or Markdown code fences."
                            }
                        ],
                    }
                ]

            try:
                response = self.generate(
                    current_contents,
                    models,
                    config,
                )

                return self.parse_json(response)

            except (json.JSONDecodeError, ValueError) as error:
                last_error = error

        raise ValueError(
                f"Gemini failed to return valid JSON after 3 attempts: {last_error}"
        )

    @staticmethod
    def _strip_signatures(contents, turn_models, current_model):
        """
        Replace thought signatures when conversation history
        switches from one Gemini model to another.

        turn_models contains the model that generated each
        corresponding conversation turn.
        """

        cleaned_contents = []

        for index, turn in enumerate(contents):
            # Copy the turn so the original history stays unchanged
            cleaned_turn = json.loads(json.dumps(turn))

            source_model = (
                turn_models[index]
                if index < len(turn_models)
                else None
            )

            if source_model and source_model != current_model:
                for part in cleaned_turn.get("parts", []):
                    if "thoughtSignature" in part:
                        part["thoughtSignature"] = (
                            THOUGHT_SIGNATURE_PLACEHOLDER
                        )

            cleaned_contents.append(cleaned_turn)

        return cleaned_contents

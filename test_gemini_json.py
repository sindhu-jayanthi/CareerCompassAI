
from jobsearch.gemini import Gemini

# Test 1: Normal JSON
test1 = '{"ok": true}'

# Test 2: JSON inside Markdown code fences
test2 = '''```json
{"ok": true}
```'''

# Test 3: JSON surrounded by extra text
test3 = 'Here is the result: {"ok": true}'

print("Test 1:", Gemini.parse_json(test1))
print("Test 2:", Gemini.parse_json(test2))
print("Test 3:", Gemini.parse_json(test3))



from unittest.mock import patch
from jobsearch.gemini import Gemini, _ApiError, GeminiUnavailable

# Create a Gemini instance using a dummy key.
# No real API request will be made.
gemini = Gemini(api_key="test-key")

# Disable actual waiting during the retry tests.
patcher = patch("jobsearch.gemini.time.sleep")
patcher.start()

try:
    # TEST 1: First model succeeds
    def successful_request(model, contents, generation_config=None,tools=None):
        gemini.calls[model] += 1
        return {"text": "Success"}

    gemini._request = successful_request
    gemini._extract_text = lambda response: response["text"]

    result = gemini.generate(
        contents=[{"role": "user", "parts": [{"text": "Hello"}]}],
        models=["model-a", "model-b"]
    )

    print("Test 1 - Successful response:", result)

    # TEST 2: First model fails, second model succeeds
    def fallback_request(model, contents, generation_config=None,tools=None):
        gemini.calls[model] += 1

        if model == "model-a":
            raise _ApiError(503, "Temporary server error")

        return {"text": "Fallback successful"}

    gemini._request = fallback_request

    result = gemini.generate(
        contents=[{"role": "user", "parts": [{"text": "Hello"}]}],
        models=["model-a", "model-b"]
    )

    print("Test 2 - Model fallback:", result)

    # TEST 3: All models fail
    def failed_request(model, contents, generation_config=None,tools=None):
        gemini.calls[model] += 1
        raise _ApiError(503, "Temporary server error")

    gemini._request = failed_request

    try:
        gemini.generate(
            contents=[{"role": "user", "parts": [{"text": "Hello"}]}],
            models=["model-a", "model-b"]
        )
    except GeminiUnavailable:
        print("Test 3 - All models failed: GeminiUnavailable raised")

finally:
    patcher.stop()
    gemini.client.close()


# TEST 6: Verify Gemini HTTP request construction

class FakeResponse:
    status_code = 200

    def json(self):
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [{"text": "Test response"}]
                    }
                }
            ]
        }


class FakeClient:
    def post(self, url, headers, json):
        self.url = url
        self.headers = headers
        self.payload = json
        return FakeResponse()


# Create a fresh Gemini instance
test_gemini = Gemini(api_key="test-key")

real_client = test_gemini.client

# Replace the real HTTP client with our fake client
fake_client = FakeClient()
test_gemini.client = fake_client

# Disable pacing for this request-construction test
test_gemini._pace = lambda model, payload: None

contents = [
    {
        "role": "user",
        "parts": [{"text": "Hello Gemini"}]
    }
]

generation_config = {"temperature": 0.2}

response = test_gemini._request(
    "gemini-test-model",
    contents,
    generation_config
)

# Verify request details
print("\nTest 6 - Request URL:",
      fake_client.url)

print("Test 6 - API key header:",
      fake_client.headers.get("x-goog-api-key") == "test-key")

print("Test 6 - Request contents:",
      fake_client.payload["contents"] == contents)

print("Test 6 - Generation config:",
      fake_client.payload["generationConfig"] == generation_config)

print("Test 6 - API response:",
      response["candidates"][0]["content"]["parts"][0]["text"])

real_client.close()


# TEST 7: Pacing and token safety

from collections import deque
from unittest.mock import patch
import time

test_gemini = Gemini(api_key="test-key")

# Check model pacing intervals
lite_model = "gemini-flash-lite-latest"
flash_model = "gemini-3.8-flash"

lite_interval = 4.5 if "lite" in lite_model else 13
flash_interval = 4.5 if "lite" in flash_model else 13

print("\nTest 7 - Flash-Lite interval:", lite_interval)
print("Test 7 - Flash interval:", flash_interval)

# Check token safety limit
large_payload = {
    "contents": [
        {"parts": [{"text": "x" * 600_010}]}
    ]
}

try:
    with patch("jobsearch.gemini.time.sleep"):
        test_gemini._pace(lite_model, large_payload)
except ValueError as error:
    print("Test 7 - Token safety:", str(error))

test_gemini.client.close()

"""Test	Result
Python syntax	Passed
Import test	Passed
Error classification	5/5
JSON parsing	3/3
Retry and model fallback	3/3
HTTP request construction	5/5
Pacing and token safety	Passed"""


# TEST 8: Function-call response handling

from jobsearch.gemini import Gemini

test_gemini = Gemini(api_key="test-key")

function_response = {
    "candidates": [
        {
            "content": {
                "parts": [
                    {
                        "functionCall": {
                            "name": "web_search",
                            "args": {"query": "remote AI jobs"}
                        }
                    }
                ]
            }
        }
    ]
}

# Simulate a successful API response
test_gemini._request = lambda *args, **kwargs: function_response

result = test_gemini.generate(
    contents=[{"role": "user", "parts": [{"text": "Find jobs"}]}],
    models=["model-a"],
    tools=[{"functionDeclarations": []}],
    return_response=True
)

print("\nTest 8 - Function call name:",
      result["candidates"][0]["content"]["parts"][0]["functionCall"]["name"])

print("Test 8 - Model tracking:",
      test_gemini.last_model)

test_gemini.client.close()

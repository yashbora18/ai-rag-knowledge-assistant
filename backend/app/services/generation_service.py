import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


# ---------------------------------------------------------
# Gemini configuration
# ---------------------------------------------------------

MODEL_NAME = os.getenv(
    "GEMINI_MODEL",
    "gemini-2.5-flash",
)

# Tried in order if the main model is busy or unavailable.
FALLBACK_MODELS = [
    m.strip()
    for m in os.getenv(
        "GEMINI_FALLBACK_MODELS",
        "gemini-2.5-flash-lite",
    ).split(",")
    if m.strip()
]

REQUEST_TIMEOUT_SECONDS = 20


# ---------------------------------------------------------
# Low-level Gemini call
# ---------------------------------------------------------

def _call_model(model: str, payload: dict, api_key: str) -> dict:
    url = (
        "https://generativelanguage.googleapis.com/"
        f"v1beta/models/{model}:generateContent"
    )

    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )

    with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        return json.loads(response.read().decode("utf-8"))


# ---------------------------------------------------------
# One try per model, then fall back to the next model
# ---------------------------------------------------------

def _generate_with_retry(payload: dict, api_key: str) -> dict:
    models = [MODEL_NAME] + [
        m for m in FALLBACK_MODELS if m != MODEL_NAME
    ]
    last_error = "unknown error"

    for model in models:
        try:
            return _call_model(model, payload, api_key)

        except HTTPError as error:
            try:
                body = error.read().decode("utf-8", errors="replace")
            except Exception:
                body = ""
            last_error = f"HTTP {error.code} on {model}: {body[:300]}"

        except (URLError, TimeoutError) as error:
            last_error = f"Network error on {model}: {error}"

        except json.JSONDecodeError:
            last_error = f"Invalid response from {model}"

    raise RuntimeError(
        "Gemini request failed. "
        f"Last error: {last_error}"
    )


# ---------------------------------------------------------
# Generate grounded

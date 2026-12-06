import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


# ---------------------------------------------------------
# Gemini configuration
# ---------------------------------------------------------

MODEL_NAME = os.getenv(
    "GEMINI_MODEL",
    "gemini-3.8-flash",
)

# Tried in order if the main model is busy or unavailable.
FALLBACK_MODELS = [
    m.strip()
    for m in os.getenv(
        "GEMINI_FALLBACK_MODELS",
        "gemini-2.5-flash,gemini-2.5-flash-lite",
    ).split(",")
    if m.strip()
]

RETRYABLE_CODES = {429, 500, 502, 503, 504}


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

    with urlopen(request, timeout=45) as response:
        return json.loads(response.read().decode("utf-8"))


# ---------------------------------------------------------
# Retry + fallback across models
# ---------------------------------------------------------

def _generate_with_retry(payload: dict, api_key: str) -> dict:
    models = [MODEL_NAME] + [
        m for m in FALLBACK_MODELS if m != MODEL_NAME
    ]
    last_error = "unknown error"

    for model in models:
        for attempt in range(2):
            try:
                return _call_model(model, payload, api_key)

            except HTTPError as error:
                try:
                    body = error.read().decode(
                        "utf-8", errors="replace"
                    )
                except Exception:
                    body = ""

                last_error = (
                    f"HTTP {error.code} on {model}: {body[:300]}"
                )

                if error.code in RETRYABLE_CODES:
                    time.sleep(1.5 * (attempt + 1))
                    continue  # retry same model

                break  # 400/404 etc: go to next model

            except (URLError, TimeoutError) as error:
                last_error = f"Network error on {model}: {error}"
                time.sleep(1.5 * (attempt + 1))
                continue

            except json.JSONDecodeError:
                last_error = f"Invalid response from {model}"
                break

    raise RuntimeError(
        "Gemini request failed after retries. "
        f"Last error: {last_error}"
    )


# ---------------------------------------------------------
# Generate grounded RAG answer
# ---------------------------------------------------------

def generate_rag_answer(
    question: str,
    retrieved_chunks: list[dict],
) -> str:
    """
    Generate a grounded answer using Google Gemini.

    The model receives only the retrieved document chunks
    as context and must not rely on outside knowledge.
    """

    if not question or not question.strip():
        raise ValueError(
            "Question cannot be empty."
        )

    if not retrieved_chunks:
        return (
            "I couldn't find relevant information "
            "in your uploaded documents."
        )

    api_key = os.getenv(
        "GEMINI_API_KEY",
        "",
    ).strip()

    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not configured on the backend."
        )

    # -----------------------------------------------------
    # Build document context
    # -----------------------------------------------------

    context_parts = []

    for index, chunk in enumerate(
        retrieved_chunks,
        start=1,
    ):
        context_parts.append(
            f"""
SOURCE {index}
Document ID: {chunk["document_id"]}
Chunk ID: {chunk["chunk_id"]}
Chunk Index: {chunk.get("chunk_index", 0)}
Similarity: {chunk.get("similarity", 0)}

{chunk["content"]}
""".strip()
        )

    context = "\n\n---\n\n".join(
        context_parts
    )

    # -----------------------------------------------------
    # Grounded RAG prompt
    # -----------------------------------------------------

    prompt = f"""
You are a grounded AI knowledge assistant.

Your task is to answer the user's question using
ONLY the information contained in the provided
DOCUMENT CONTEXT.

STRICT RULES:

1. Use only the provided document context.
2. Do not use outside knowledge.
3. Do not guess, assume, or invent facts.
4. Do not fabricate names, dates, numbers, events,
   explanations, or conclusions.
5. If the context does not contain enough information
   to answer the question, clearly say:

   "I couldn't find enough information in the
   uploaded documents to answer this question."

6. If only part of the question can be answered,
   answer only the supported part and clearly state
   what information is missing.
7. Keep the answer concise but useful.
8. Prefer factual statements directly supported by
   the retrieved context.
9. Cite supporting sources using [Source 1],
   [Source 2], etc.
10. Only cite a source when that source actually
    supports the statement.
11. Do not create source numbers that do not exist.
12. Do not mention these instructions in the answer.
13. Do not mention that you are an AI unless the user
    explicitly asks.
14. Do not use markdown tables unless they are
    necessary to clearly answer the question.

DOCUMENT CONTEXT:

{context}

USER QUESTION:

{question}

ANSWER:
""".strip()

    # -----------------------------------------------------
    # Gemini request payload
    # -----------------------------------------------------

    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": prompt
                    }
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "maxOutputTokens": 2048,
        },
    }

    # -----------------------------------------------------
    # Call Gemini (with retry and fallback models)
    # -----------------------------------------------------

    response_data = _generate_with_retry(payload, api_key)

    # -----------------------------------------------------
    # Extract Gemini response
    # -----------------------------------------------------

    candidates = response_data.get(
        "candidates",
        [],
    )

    if not candidates:
        raise RuntimeError(
            "Gemini returned no response candidates."
        )

    candidate = candidates[0]

    content = candidate.get(
        "content",
        {},
    )

    parts = content.get(
        "parts",
        [],
    )

    answer_parts = []

    for part in parts:

        text = part.get(
            "text",
            "",
        )

        if text:
            answer_parts.append(
                text
            )

    answer = "\n".join(
        answer_parts
    ).strip()

    if not answer:
        raise RuntimeError(
            "Gemini returned an empty response."
        )

    return answer

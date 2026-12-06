import json
import math
import os
import urllib.error
import urllib.request


EMBEDDING_MODEL_NAME = "gemini-embedding-001"
EMBEDDING_DIMENSION = 384

API_URL = (
    "https://generativelanguage.googleapis.com/v1beta/"
    f"models/{EMBEDDING_MODEL_NAME}:embedContent"
)


def generate_document_embedding(text: str) -> list[float]:
    """
    Generate a 384-dimensional embedding using the Gemini API.
    No model is loaded on this server.
    """

    if not text or not text.strip():
        raise ValueError(
            "Cannot generate an embedding for empty text."
        )

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set.")

    payload = {
        "model": f"models/{EMBEDDING_MODEL_NAME}",
        "content": {"parts": [{"text": text}]},
        "outputDimensionality": EMBEDDING_DIMENSION,
    }

    request = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise RuntimeError(
            f"Gemini embedding request failed: {error.code}"
        ) from error
    except Exception as error:
        raise RuntimeError(
            "Gemini embedding request failed."
        ) from error

    embedding_list = data["embedding"]["values"]

    # Normalize so cosine similarity works as before.
    norm = math.sqrt(sum(v * v for v in embedding_list)) or 1.0
    embedding_list = [v / norm for v in embedding_list]

    if len(embedding_list) != EMBEDDING_DIMENSION:
        raise RuntimeError(
            f"Expected {EMBEDDING_DIMENSION}-dimensional embedding, "
            f"but received {len(embedding_list)} dimensions."
        )

    return embedding_list

def generate_document_embeddings(
    texts: list[str],
    batch_size: int = 32,
) -> list[list[float]]:
    """
    Generate embeddings for many chunks.
    batch_size is accepted for compatibility with the caller.
    """
    return [generate_document_embedding(text) for text in texts]

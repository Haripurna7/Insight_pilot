
import logging
import time

from google import genai
from google.genai.errors import ServerError

from app.config import settings


logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
RETRY_DELAYS = (1, 2)


if not settings.gemini_api_key:
    raise RuntimeError(
        "GEMINI_API_KEY is missing. Check your backend .env file."
    )


client = genai.Client(api_key=settings.gemini_api_key)


def generate_content_with_retry(
    *,
    model: str,
    contents: str,
    config=None,
):
    """Generate Gemini content with bounded retries for HTTP 503."""

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return client.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            )

        except ServerError as exc:
            status_code = getattr(exc, "code", None)

            # Retry only temporary service-unavailable errors.
            if status_code != 503 or attempt == MAX_ATTEMPTS:
                raise

            delay = RETRY_DELAYS[attempt - 1]

            logger.warning(
                "Gemini returned HTTP 503. Retrying attempt %s/%s "
                "after %s seconds.",
                attempt + 1,
                MAX_ATTEMPTS,
                delay,
            )

            time.sleep(delay)


def generate_text(prompt: str) -> str:
    """Generate text using the configured Gemini model."""

    if not prompt or not prompt.strip():
        raise ValueError("Prompt cannot be empty.")

    response = generate_content_with_retry(
        model=settings.gemini_model,
        contents=prompt,
    )

    if not response.text:
        raise RuntimeError("Gemini returned an empty response.")

    return response.text

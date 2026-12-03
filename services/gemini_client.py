import asyncio
import logging
import os
from typing import Any, Dict, Optional, Sequence, Tuple

from google import genai
from google.genai import types
from google.genai.errors import ClientError, ServerError

from services.log_utils import describe_bytes, truncate

logger = logging.getLogger(__name__)

GEMINI_MODEL = 'gemini-3.5-flash'
# Prefer GA / currently available models. Preview IDs (e.g. gemini-3-flash-preview)
# are omitted — a mid-chain 404 aborts the request before later fallbacks run.
GEMINI_GENERAL_MODEL_FALLBACK_CHAIN: Tuple[str, ...] = (
    'gemini-3.5-flash',
    'gemini-2.5-flash',
    'gemini-3.1-flash-lite',
    'gemini-2.5-flash-lite',
)
# Receipt vision uses the same capacity/quota fallback chain (starts at 3.5 flash).
GEMINI_RECEIPT_IMAGE_MODEL_FALLBACK_CHAIN = GEMINI_GENERAL_MODEL_FALLBACK_CHAIN
# Native image generation / restyle (monthly report). Quality-first; not text models.
GEMINI_IMAGE_MODEL_FALLBACK_CHAIN: Tuple[str, ...] = (
    'gemini-3-pro-image',
    'gemini-nano-banana-2.1',
    'gemini-3.1-flash-image',
    'gemini-2.5-flash-image',
)
# Same-model retries before advancing (total attempts = this + 1). Keep low so
# 503 high-demand fails over to the next model quickly instead of hammering one.
GEMINI_MAX_RETRIES = 1
SERVER_RETRYABLE_STATUS_CODES = frozenset({500, 502, 503, 504})


def _env_image_model_chain() -> Tuple[str, ...]:
    raw = os.getenv('GEMINI_IMAGE_MODEL_CHAIN', '').strip()
    if not raw:
        return GEMINI_IMAGE_MODEL_FALLBACK_CHAIN
    parts = tuple(p.strip() for p in raw.split(',') if p.strip())
    return parts or GEMINI_IMAGE_MODEL_FALLBACK_CHAIN


class GeminiUsageLimitError(RuntimeError):
    """Gemini quota/rate limit reached with no viable model fallback."""


def _api_error_code(exc: Exception) -> Optional[int]:
    if isinstance(exc, (ServerError, ClientError)):
        return getattr(exc, 'code', None)
    return None


def _is_quota_error(exc: Exception) -> bool:
    return _api_error_code(exc) == 429


def _is_model_unavailable_error(exc: Exception) -> bool:
    """404 / not-found — model id missing or unsupported for generateContent."""
    return _api_error_code(exc) == 404


def _is_retryable_server_error(exc: Exception) -> bool:
    return _api_error_code(exc) in SERVER_RETRYABLE_STATUS_CODES


def _retry_delay_seconds(attempt: int) -> float:
    return min(2 ** (attempt - 1), 8)


class GeminiClient:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY environment variable is not set.")
        self.client = genai.Client(api_key=self.api_key)

    async def _generate_content_with_retry(
        self,
        *,
        label: str,
        contents: Any,
        context: str = '',
        config: Optional[types.GenerateContentConfig] = None,
        models: Optional[Sequence[str]] = None,
        allow_model_fallback: bool = True,
    ) -> str:
        model_chain = tuple(models) if models else (GEMINI_MODEL,)
        last_exc: Optional[Exception] = None

        for model_index, resolved_model in enumerate(model_chain):
            max_attempts = GEMINI_MAX_RETRIES + 1
            advance_to_next_model = False

            for attempt in range(1, max_attempts + 1):
                try:
                    kwargs: Dict[str, Any] = {
                        'model': resolved_model,
                        'contents': contents,
                    }
                    if config is not None:
                        kwargs['config'] = config
                    response = await asyncio.to_thread(
                        self.client.models.generate_content,
                        **kwargs,
                    )
                    text = response.text
                    if not text or not text.strip():
                        logger.warning('Gemini %s response was empty%s', label, context)
                        raise RuntimeError("Gemini returned an empty response.")
                    text = text.strip()
                    finish_reason = None
                    try:
                        candidates = getattr(response, 'candidates', None) or []
                        if candidates:
                            finish_reason = getattr(candidates[0], 'finish_reason', None)
                    except Exception:
                        finish_reason = None
                    if model_index > 0 or attempt > 1:
                        logger.info(
                            'Gemini %s succeeded with model=%s (model_try=%d attempt=%d)',
                            label,
                            resolved_model,
                            model_index + 1,
                            attempt,
                        )
                    logger.info(
                        'Gemini %s response: len=%d model=%s finish_reason=%s',
                        label,
                        len(text),
                        resolved_model,
                        finish_reason,
                    )
                    logger.debug('Gemini %s response body: %s', label, truncate(text, 1000))
                    return text
                except RuntimeError:
                    raise
                except Exception as exc:
                    last_exc = exc
                    if _is_quota_error(exc):
                        logger.warning(
                            'Gemini %s quota exceeded for model=%s%s',
                            label,
                            resolved_model,
                            context,
                        )
                        advance_to_next_model = True
                        break

                    if _is_model_unavailable_error(exc):
                        logger.warning(
                            'Gemini %s model unavailable (model=%s)%s: %s',
                            label,
                            resolved_model,
                            context,
                            exc,
                        )
                        advance_to_next_model = True
                        break

                    if _is_retryable_server_error(exc) and attempt < max_attempts:
                        delay = _retry_delay_seconds(attempt)
                        logger.warning(
                            'Gemini %s call failed (model=%s attempt %d/%d)%s: %s; retrying in %.1fs',
                            label,
                            resolved_model,
                            attempt,
                            max_attempts,
                            context,
                            exc,
                            delay,
                        )
                        await asyncio.sleep(delay)
                        continue

                    if _is_retryable_server_error(exc):
                        logger.warning(
                            'Gemini %s exhausted retries for model=%s%s: %s',
                            label,
                            resolved_model,
                            context,
                            exc,
                        )
                        advance_to_next_model = True
                        break

                    logger.exception(
                        'Gemini %s API call failed (model=%s attempt %d/%d)%s',
                        label,
                        resolved_model,
                        attempt,
                        max_attempts,
                        context,
                    )
                    raise RuntimeError("Unable to generate response from Gemini API") from exc

            if not advance_to_next_model:
                # Defensive: should not reach here without success or raise.
                break

            if not allow_model_fallback:
                if _is_quota_error(last_exc) if last_exc else False:
                    raise GeminiUsageLimitError(
                        f'Gemini usage limit reached for {label} (model={resolved_model})'
                    ) from last_exc
                raise RuntimeError("Unable to generate response from Gemini API") from last_exc

            if model_index < len(model_chain) - 1:
                next_model = model_chain[model_index + 1]
                reason = 'capacity/unavailable'
                if last_exc is not None and _is_quota_error(last_exc):
                    reason = 'quota'
                elif last_exc is not None and _is_model_unavailable_error(last_exc):
                    reason = 'not-found'
                logger.info(
                    'Gemini %s switching model after %s: %s -> %s',
                    label,
                    reason,
                    resolved_model,
                    next_model,
                )
                continue

        if last_exc is not None and _is_quota_error(last_exc):
            raise GeminiUsageLimitError(
                f'Gemini usage limit reached for {label} after trying {len(model_chain)} model(s)'
            ) from last_exc

        raise RuntimeError("Unable to generate response from Gemini API") from last_exc

    async def generate_reply(self, prompt: str) -> str:
        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        logger.info(
            'Gemini text request: models=%s prompt_len=%d max_retries=%d',
            GEMINI_GENERAL_MODEL_FALLBACK_CHAIN,
            len(prompt),
            GEMINI_MAX_RETRIES,
        )
        logger.debug('Gemini text prompt: %s', truncate(prompt, 1000))
        return await self._generate_content_with_retry(
            label='text',
            contents=prompt,
            models=GEMINI_GENERAL_MODEL_FALLBACK_CHAIN,
        )

    async def generate_json_reply(self, prompt: str) -> str:
        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        logger.info(
            'Gemini JSON request: models=%s prompt_len=%d max_retries=%d',
            GEMINI_GENERAL_MODEL_FALLBACK_CHAIN,
            len(prompt),
            GEMINI_MAX_RETRIES,
        )
        logger.debug('Gemini JSON prompt: %s', truncate(prompt, 1000))
        config = types.GenerateContentConfig(response_mime_type='application/json')
        return await self._generate_content_with_retry(
            label='json',
            contents=prompt,
            config=config,
            models=GEMINI_GENERAL_MODEL_FALLBACK_CHAIN,
        )

    async def generate_json_reply_with_image(
        self,
        prompt: str,
        image_bytes: bytes,
        mime_type: str = "image/jpeg",
    ) -> str:
        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be empty.")
        if not image_bytes:
            raise ValueError("Image bytes cannot be empty.")

        context = f' image={describe_bytes(image_bytes)} mime={mime_type}'
        logger.info(
            'Gemini receipt image JSON request: models=%s image=%s mime=%s prompt_len=%d',
            GEMINI_RECEIPT_IMAGE_MODEL_FALLBACK_CHAIN,
            describe_bytes(image_bytes),
            mime_type,
            len(prompt),
        )
        logger.debug('Gemini receipt image JSON prompt: %s', truncate(prompt, 1000))
        # Long grocery receipts need headroom for full line-item JSON.
        config = types.GenerateContentConfig(
            response_mime_type='application/json',
            max_output_tokens=8192,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        return await self._generate_content_with_retry(
            label='receipt-image-json',
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                prompt.strip(),
            ],
            context=context,
            config=config,
            models=GEMINI_RECEIPT_IMAGE_MODEL_FALLBACK_CHAIN,
            allow_model_fallback=True,
        )

    async def generate_reply_with_image(
        self,
        prompt: str,
        image_bytes: bytes,
        mime_type: str = "image/jpeg",
    ) -> str:
        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be empty.")
        if not image_bytes:
            raise ValueError("Image bytes cannot be empty.")

        context = f' image={describe_bytes(image_bytes)} mime={mime_type}'
        logger.info(
            'Gemini multimodal request: models=%s image=%s mime=%s prompt_len=%d',
            GEMINI_GENERAL_MODEL_FALLBACK_CHAIN,
            describe_bytes(image_bytes),
            mime_type,
            len(prompt),
        )
        logger.debug('Gemini multimodal prompt: %s', truncate(prompt, 1000))
        return await self._generate_content_with_retry(
            label='multimodal',
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                prompt.strip(),
            ],
            context=context,
            models=GEMINI_GENERAL_MODEL_FALLBACK_CHAIN,
        )

    async def generate_or_restyle_image(
        self,
        *,
        prompt: str,
        reference_image_png: Optional[bytes] = None,
        models: Optional[Sequence[str]] = None,
    ) -> Tuple[bytes, str]:
        """Generate/restyle an image; returns (png_bytes, model_id)."""
        if not prompt or not prompt.strip():
            raise ValueError('Prompt cannot be empty.')

        model_chain = tuple(models) if models else _env_image_model_chain()
        contents: Any
        if reference_image_png:
            contents = [
                types.Part.from_bytes(data=reference_image_png, mime_type='image/png'),
                prompt.strip(),
            ]
        else:
            contents = prompt.strip()

        config = types.GenerateContentConfig(
            response_modalities=['IMAGE', 'TEXT'],
        )
        last_exc: Optional[Exception] = None

        for model_index, resolved_model in enumerate(model_chain):
            max_attempts = GEMINI_MAX_RETRIES + 1
            for attempt in range(1, max_attempts + 1):
                try:
                    response = await asyncio.to_thread(
                        self.client.models.generate_content,
                        model=resolved_model,
                        contents=contents,
                        config=config,
                    )
                    png = _extract_image_bytes(response)
                    if not png:
                        # HTTP 200 without an image (safety/text-only). Try the next model.
                        last_exc = RuntimeError('Gemini returned no image bytes.')
                        logger.warning(
                            'Gemini image empty response model=%s; trying next model',
                            resolved_model,
                        )
                        break
                    logger.info(
                        'Gemini image ok model=%s bytes=%d attempt=%d',
                        resolved_model,
                        len(png),
                        attempt,
                    )
                    return png, resolved_model
                except Exception as exc:
                    last_exc = exc
                    if _is_quota_error(exc) or _is_model_unavailable_error(exc):
                        logger.warning(
                            'Gemini image model skip model=%s: %s',
                            resolved_model,
                            exc,
                        )
                        break
                    if _is_retryable_server_error(exc) and attempt < max_attempts:
                        delay = _retry_delay_seconds(attempt)
                        logger.warning(
                            'Gemini image retry model=%s attempt=%d: %s; sleep %.1fs',
                            resolved_model,
                            attempt,
                            exc,
                            delay,
                        )
                        await asyncio.sleep(delay)
                        continue
                    if _is_retryable_server_error(exc):
                        break
                    logger.exception('Gemini image generation failed model=%s', resolved_model)
                    raise RuntimeError('Unable to generate image from Gemini API') from exc

        if last_exc is not None and _is_quota_error(last_exc):
            raise GeminiUsageLimitError(
                f'Gemini image usage limit reached after trying {len(model_chain)} model(s)'
            ) from last_exc
        raise RuntimeError('Unable to generate image from Gemini API') from last_exc


def _extract_image_bytes(response: Any) -> Optional[bytes]:
    """Pull first inline image payload from a generate_content response."""
    try:
        parts = getattr(response, 'parts', None)
        if parts:
            for part in parts:
                inline = getattr(part, 'inline_data', None)
                if inline is None:
                    continue
                data = getattr(inline, 'data', None)
                if not data:
                    continue
                if isinstance(data, bytes):
                    return data
                import base64

                if isinstance(data, str):
                    return base64.b64decode(data)
        # Fallback: candidates[].content.parts
        for candidate in getattr(response, 'candidates', None) or []:
            content = getattr(candidate, 'content', None)
            for part in getattr(content, 'parts', None) or []:
                inline = getattr(part, 'inline_data', None)
                if inline is None:
                    continue
                data = getattr(inline, 'data', None)
                if isinstance(data, bytes):
                    return data
                if isinstance(data, str):
                    import base64

                    return base64.b64decode(data)
    except Exception:
        logger.exception('Failed extracting image bytes from Gemini response')
    return None

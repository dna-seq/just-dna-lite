"""The *Local model* settings over HTTP: where a report's fifth button sends its question.

The same store as the Reflex Reports tab's form (``LocalModelState``): ``LOCAL_LLM_BASE_URL``, ``LOCAL_LLM_MODEL``
and ``LOCAL_LLM_API_KEY`` in ``os.environ`` and the checkout's ``.env``, written through ``set_env_var``, read by
``just_dna_lite.local_llm`` on every request, so a save reaches the next report served without a restart. The API key
goes in and never comes out: every answer says only whether one is set, and nothing about it is logged. On a
public demo the settings are hidden (``available: false``) and every write and test is refused.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from eliot import log_message
from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response, StreamingResponse
from openai import OpenAIError
from just_dna_pipelines.module_config import is_immutable_mode
from pydantic import BaseModel, Field
from just_dna_lite.local_llm import (
    API_KEY_ENV,
    BASE_URL_ENV,
    MAX_PROMPT_CHARS,
    MODEL_ENV,
    LocalExplanation,
    LocalLlmConfig,
    LocalModelError,
    available_local_llm_config,
    check_connection,
    describe_local_llm_failure,
    inject_local_model_button,
    is_valid_base_url,
    local_llm_config,
)
from just_dna_lite.registry_identity import set_env_var

from just_dna_lite.api.guards import refuse_when_immutable
from just_dna_lite.api.site import as_public_page

#: The longest a Test connection waits for the model server's model list, whatever the SDK's own timeouts.
TEST_TIMEOUT_S: float = 15.0

#: Where a served report's Local model button posts its question.
EXPLAIN_PATH = "/api/explain-local"

router = APIRouter(tags=["settings"])


class LocalModelSettings(BaseModel):
    """What is saved. The API key itself is never sent, only whether one is set."""

    available: bool = Field(description="False on a public demo: the settings are hidden and cannot be changed")
    base_url: str = Field("", description="The OpenAI-compatible endpoint; empty means the button is off")
    model: str = Field("", description="Empty: the first model the server lists")
    api_key_set: bool = False
    configured: bool = Field(False, description="Reports served from now on carry the Local model button")


class LocalModelChange(BaseModel):
    """The form as saved. A ``null`` ``api_key`` keeps the saved key; ``clear_api_key`` removes it."""

    base_url: str = Field("", max_length=2000, description="http:// or https:// URL; empty turns the button off")
    model: str = Field("", max_length=200)
    api_key: str | None = Field(None, max_length=1000, description="Write-only")
    clear_api_key: bool = False


class LocalModelTest(BaseModel):
    """The form's values to try, saved or not; each field left ``null`` is the saved one."""

    base_url: str | None = Field(None, max_length=2000)
    model: str | None = Field(None, max_length=200)
    api_key: str | None = Field(None, max_length=1000, description="Write-only")


class ConnectionCheck(BaseModel):
    ok: bool = Field(description="The server answered and lists the model (or, with none named, any model)")
    message: str


def current_settings() -> LocalModelSettings:
    if is_immutable_mode():
        return LocalModelSettings(available=False)
    return LocalModelSettings(
        available=True,
        base_url=os.getenv(BASE_URL_ENV, "").strip(),
        model=os.getenv(MODEL_ENV, "").strip(),
        api_key_set=bool(os.getenv(API_KEY_ENV, "").strip()),
        configured=local_llm_config() is not None,
    )


def _not_a_url(base_url: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                         detail=f"{base_url!r} is not an http:// or https:// address.")


@router.get("/api/settings/local-model", operation_id="getLocalModelSettings")
def get_local_model_settings() -> LocalModelSettings:
    """The saved local model settings; ``available: false`` and nothing else on a public demo."""
    return current_settings()


@router.put(
    "/api/settings/local-model",
    operation_id="saveLocalModelSettings",
    dependencies=[refuse_when_immutable("Setting up a local model")],
)
def save_local_model_settings(body: LocalModelChange) -> LocalModelSettings:
    """Save to ``os.environ`` and ``.env``, as the Reflex form does; an empty address turns the button off."""
    base_url = body.base_url.strip()
    if base_url and not is_valid_base_url(base_url):
        raise _not_a_url(base_url)
    set_env_var(BASE_URL_ENV, base_url.rstrip("/"))
    set_env_var(MODEL_ENV, body.model.strip())
    key_changed = body.clear_api_key or bool(body.api_key and body.api_key.strip())
    if body.clear_api_key:
        set_env_var(API_KEY_ENV, "")
    elif body.api_key and body.api_key.strip():
        set_env_var(API_KEY_ENV, body.api_key.strip())
    log_message(message_type="api:local_model_saved", base_url=base_url, api_key_changed=key_changed)
    return current_settings()


@router.post(
    "/api/settings/local-model/test",
    operation_id="testLocalModelConnection",
    dependencies=[refuse_when_immutable("Setting up a local model")],
)
async def test_local_model_connection(body: LocalModelTest) -> ConnectionCheck:
    """List the models at the address (the body's, else the saved one) and say what came back, within
    ``TEST_TIMEOUT_S`` seconds."""
    base_url = (body.base_url if body.base_url is not None else os.getenv(BASE_URL_ENV, "")).strip()
    if not is_valid_base_url(base_url):
        raise _not_a_url(base_url)
    # The saved key goes only to the saved address: a test of another address sent it there (the review, 2026-12-22).
    saved_url = os.getenv(BASE_URL_ENV, "").strip()
    saved_key = os.getenv(API_KEY_ENV, "") if base_url.rstrip("/") == saved_url.rstrip("/") else ""
    config = LocalLlmConfig(
        base_url=base_url,
        model=(body.model if body.model is not None else os.getenv(MODEL_ENV, "")).strip(),
        api_key=(body.api_key if body.api_key is not None else saved_key).strip(),
    )
    try:
        ok, message = await asyncio.wait_for(check_connection(config), timeout=TEST_TIMEOUT_S)
    except TimeoutError:
        ok, message = False, f"The local model at {config.base_url} did not list its models within {TEST_TIMEOUT_S:g} seconds."
    return ConnectionCheck(ok=ok, message=message)


class ExplainRequest(BaseModel):
    """The question a report row's assistant links carry, sent to the local model instead."""

    prompt: str


@router.post(EXPLAIN_PATH, operation_id="explainWithLocalModel", response_model=None, responses={
    200: {"content": {"text/plain": {}}, "description": "The answer, streamed as plain text; X-Local-Model names the model"},
    403: {"description": "A public demo"}, 413: {"description": "The question is too long"},
    502: {"content": {"text/plain": {}}, "description": "The model could not start; the text names its address"},
    503: {"description": "No local model is set up"},
})
async def explain_with_local_model(body: ExplainRequest) -> Response:
    """Stream the configured local model's answer to one report question, as plain text.

    The Reflex app's route of the same path. The question goes to the saved address only (``LOCAL_LLM_BASE_URL``):
    nothing in the request chooses it. Refused on a public demo, where visitors' genotypes would go to the
    operator's model. A failure to start is a 502 whose text names the address; a failure halfway ends the
    streamed text with the reason. The question is never logged.
    """
    if is_immutable_mode():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Explaining with a local model is turned off on this public demo.")
    config = available_local_llm_config()
    if config is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="No local model is set up. Add its address on a sample's Reports tab under "
                                   "Local model, or set LOCAL_LLM_BASE_URL in .env.")
    prompt = body.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The question is empty.")
    if len(prompt) > MAX_PROMPT_CHARS:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                            detail=f"The question is {len(prompt)} characters long; the limit is {MAX_PROMPT_CHARS}.")
    explanation = LocalExplanation(config, prompt)
    try:
        model = await explanation.open()
    except (OpenAIError, LocalModelError) as exc:
        await explanation.aclose()
        log_message(message_type="api:local_model_explain_failed", endpoint=config.base_url,
                    model=explanation.model, error=repr(exc))
        return PlainTextResponse(describe_local_llm_failure(config, exc, explanation.model),
                                 status_code=status.HTTP_502_BAD_GATEWAY)
    return StreamingResponse(explanation.chunks(), media_type="text/plain; charset=utf-8",
                             headers={"X-Local-Model": model, "Cache-Control": "no-store"})


def serve_report(path: Path) -> Response:
    """A report or comparison for viewing: with the Local model button while a model is set up and this is no
    public demo, else the file byte for byte. Added here, never by the generator, so a report written earlier
    gains it and a downloaded copy, which has no backend, never shows it."""
    html = path.read_text(encoding="utf-8")
    with_button = inject_local_model_button(as_public_page(html, path.name), EXPLAIN_PATH)
    if with_button == html:
        return FileResponse(path, media_type="text/html")
    return HTMLResponse(with_button, headers={"Cache-Control": "no-store"})

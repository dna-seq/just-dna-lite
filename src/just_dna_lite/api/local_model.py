"""The *Local model* settings over HTTP: where a report's fifth button sends its question.

The same store as the Reflex Reports tab's form (``LocalModelState``): ``LOCAL_LLM_BASE_URL``, ``LOCAL_LLM_MODEL``
and ``LOCAL_LLM_API_KEY`` in ``os.environ`` and the checkout's ``.env``, written through ``set_env_var``, read by
``webui.local_llm`` on every request, so a save reaches the next report served without a restart. The API key
goes in and never comes out: every answer says only whether one is set, and nothing about it is logged. On a
public demo the settings are hidden (``available: false``) and every write and test is refused.
"""

from __future__ import annotations

import asyncio
import os

from eliot import log_message
from fastapi import APIRouter, HTTPException, status
from just_dna_pipelines.module_config import is_immutable_mode
from pydantic import BaseModel, Field
from webui.local_llm import (
    API_KEY_ENV,
    BASE_URL_ENV,
    MODEL_ENV,
    LocalLlmConfig,
    check_connection,
    is_valid_base_url,
    local_llm_config,
)
from webui.registry_identity import set_env_var

from just_dna_lite.api.guards import refuse_when_immutable

#: The longest a Test connection waits for the model server's model list, whatever the SDK's own timeouts.
TEST_TIMEOUT_S: float = 15.0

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

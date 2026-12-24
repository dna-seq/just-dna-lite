"""What every route module of the API shares: the public demo's refusal and the path-component check."""

from __future__ import annotations

from typing import Any

from eliot import log_message
from fastapi import Depends, HTTPException, status
from just_dna_pipelines.module_config import is_immutable_mode


# The one user directory a public demo serves; the web UI's `safe_user_id` in immutable mode.
PUBLIC_USER = "public"


def immutable_refusal(action: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"{action} is turned off on this public demo (immutable mode). Install just-dna-lite locally to do it.",
    )


def refuse_when_immutable(action: str) -> Any:
    """A route dependency: 403 with the reason while the installation is a public demo."""

    def check() -> None:
        if is_immutable_mode():
            log_message(message_type="api:immutable_refusal", action=action)
            raise immutable_refusal(action)

    return Depends(check)


def safe_component(value: str, what: str) -> str:
    """A single path component, or 400: no separators, no parent or hidden names, nothing empty."""
    if not value or value.startswith(".") or ".." in value or "/" in value or "\\" in value or "\x00" in value:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{value!r} is not a valid {what}")
    return value


def public_only(user: str) -> None:
    """403 on a public demo for any user's samples but the public one's."""
    if is_immutable_mode() and user != PUBLIC_USER:
        raise immutable_refusal(f"Reading the samples of {user!r}")

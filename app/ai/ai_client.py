"""Honest AI provider integration (Gemini / OpenAI) with explicit status reporting.

Never fabricates AI API responses when an API key is missing: returns a clear
configuration message so the UI informs the user transparently while falling back
to deterministic catalog-backed matching.
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from typing import Any

from flask import current_app


def get_ai_status() -> dict[str, Any]:
    """Return active external AI configuration status without exposing secrets."""
    gemini_key = (current_app.config.get("GEMINI_API_KEY") or "").strip()
    openai_key = (current_app.config.get("OPENAI_API_KEY") or "").strip()
    preferred = (current_app.config.get("AI_PROVIDER") or "auto").strip().lower()

    if preferred in ("gemini", "auto") and gemini_key:
        return {
            "configured": True,
            "provider": "gemini",
            "model": current_app.config.get("GEMINI_MODEL", "gemini-2.5-flash"),
            "message": "External AI Vision connected (Google Gemini API).",
        }
    if preferred in ("openai", "auto") and openai_key:
        return {
            "configured": True,
            "provider": "openai",
            "model": current_app.config.get("OPENAI_MODEL", "gpt-4o-mini"),
            "message": "External AI Vision connected (OpenAI API).",
        }

    return {
        "configured": False,
        "provider": "none",
        "model": None,
        "message": (
            "External AI Vision API key is not configured (set GEMINI_API_KEY or OPENAI_API_KEY). "
            "Running deterministic catalog matching, confirmed dimension checks, and local visual analysis."
        ),
    }


def call_vision_json(prompt: str, image_bytes: bytes | None, mime_type: str = "image/jpeg") -> dict[str, Any]:
    """Call configured AI Vision API requesting structured JSON, or return unconfigured status."""
    status = get_ai_status()
    if not status["configured"]:
        return {"ai_used": False, "status": status, "data": None}

    provider = status["provider"]
    try:
        if provider == "gemini":
            api_key = current_app.config["GEMINI_API_KEY"].strip()
            model = status["model"]
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent?key={api_key}"
            )
            parts: list[dict[str, Any]] = [{"text": prompt}]
            if image_bytes:
                parts.append(
                    {
                        "inline_data": {
                            "mime_type": mime_type,
                            "data": base64.b64encode(image_bytes).decode("ascii"),
                        }
                    }
                )
            body = {
                "contents": [{"parts": parts}],
                "generationConfig": {"responseMimeType": "application/json"},
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            text = raw["candidates"][0]["content"]["parts"][0]["text"]
            return {"ai_used": True, "status": status, "data": json.loads(text)}

        if provider == "openai":
            api_key = current_app.config["OPENAI_API_KEY"].strip()
            model = status["model"]
            content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
            if image_bytes:
                b64 = base64.b64encode(image_bytes).decode("ascii")
                content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime_type};base64,{b64}"},
                    }
                )
            body = {
                "model": model,
                "messages": [{"role": "user", "content": content}],
                "response_format": {"type": "json_object"},
            }
            req = urllib.request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=json.dumps(body).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            text = raw["choices"][0]["message"]["content"]
            return {"ai_used": True, "status": status, "data": json.loads(text)}

    except (urllib.error.URLError, KeyError, ValueError, TimeoutError) as exc:
        return {
            "ai_used": False,
            "status": {
                "configured": True,
                "provider": provider,
                "model": status["model"],
                "message": f"External AI request could not complete ({exc}); falling back to deterministic catalog matching.",
            },
            "data": None,
        }

    return {"ai_used": False, "status": status, "data": None}

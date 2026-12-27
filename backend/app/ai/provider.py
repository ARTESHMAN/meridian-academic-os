from __future__ import annotations

from typing import Optional

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.entities import AISettings
from app.security.crypto import decrypt_secret


async def generate_llm_response(
    db: Session,
    user_id: str,
    system_prompt: str,
    user_prompt: str,
) -> tuple[Optional[str], str]:
    """Optionally call Gemini, OpenAI-compatible, or Ollama if configured.

    Returns (text_or_None, engine_name). If no LLM is configured or reachable,
    returns (None, "meridian-hybrid") so callers seamlessly fall back to deterministic reasoning.
    """
    settings = get_settings()
    ai_cfg = db.query(AISettings).filter(AISettings.user_id == user_id).first()

    provider = ai_cfg.provider if ai_cfg else "hybrid"
    api_key = decrypt_secret(ai_cfg.encrypted_api_key) if (ai_cfg and ai_cfg.encrypted_api_key) else ""
    model_name = (ai_cfg.model_name if ai_cfg else "") or ""
    endpoint = (ai_cfg.endpoint_url if ai_cfg else "") or ""

    # Env var fallback if user picked hybrid
    if provider == "hybrid":
        if settings.gemini_api_key:
            provider, api_key = "gemini", settings.gemini_api_key
        elif settings.openai_api_key:
            provider, api_key = "openai", settings.openai_api_key
        else:
            return None, "meridian-hybrid"

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            if provider == "gemini" and api_key:
                model = model_name or "gemini-2.0-flash"
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                payload = {
                    "contents": [{"role": "user", "parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]}],
                    "generationConfig": {"temperature": 0.3, "maxOutputTokens": 900},
                }
                r = await client.post(url, json=payload)
                if r.status_code == 200:
                    data = r.json()
                    text = (
                        data.get("candidates", [{}])[0]
                        .get("content", {})
                        .get("parts", [{}])[0]
                        .get("text", "")
                    )
                    if text:
                        return text.strip(), f"gemini:{model}"

            elif provider == "openai" and api_key:
                model = model_name or "gpt-4o-mini"
                base = (endpoint or settings.openai_base_url).rstrip("/")
                r = await client.post(
                    f"{base}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": model,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                        "temperature": 0.3,
                    },
                )
                if r.status_code == 200:
                    text = r.json()["choices"][0]["message"]["content"]
                    if text:
                        return text.strip(), f"openai:{model}"

            elif provider == "ollama":
                model = model_name or "llama3.2"
                base = (endpoint or settings.ollama_base_url).rstrip("/")
                r = await client.post(
                    f"{base}/api/generate",
                    json={"model": model, "prompt": f"{system_prompt}\n\n{user_prompt}", "stream": False},
                )
                if r.status_code == 200:
                    text = r.json().get("response", "")
                    if text:
                        return text.strip(), f"ollama:{model}"
    except Exception:
        pass

    return None, "meridian-hybrid"

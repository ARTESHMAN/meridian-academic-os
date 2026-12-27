from __future__ import annotations

from app.lms.aut_moodle import AUTMoodleProvider
from app.lms.base import LMSProvider
from app.lms.mock_provider import AUTSandboxProvider

_PROVIDERS: dict[str, LMSProvider] = {
    AUTMoodleProvider.provider_id: AUTMoodleProvider(),
    AUTSandboxProvider.provider_id: AUTSandboxProvider(),
}


def get_provider(provider_id: str) -> LMSProvider:
    if provider_id not in _PROVIDERS:
        raise ValueError(f"Unsupported LMS provider: {provider_id}")
    return _PROVIDERS[provider_id]


def list_providers() -> list[dict]:
    return [
        {
            "provider_id": p.provider_id,
            "display_name": p.display_name,
            "default_base_url": p.default_base_url,
            "description": p.description,
            "supported_auth_methods": p.supported_auth_methods,
        }
        for p in _PROVIDERS.values()
    ]

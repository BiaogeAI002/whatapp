"""Provider adapter factory for connection services."""

from app.core.config import Settings
from app.integrations.providers.base import ProviderAdapter, ProviderError
from app.integrations.providers.evolution import EvolutionAdapter


def build_provider_adapter(settings: Settings) -> ProviderAdapter:
    if not settings.evolution_base_url or not settings.evolution_api_key:
        raise ProviderError("provider_not_configured")
    return EvolutionAdapter(
        base_url=settings.evolution_base_url,
        api_key=settings.evolution_api_key,
    )

"""Model discovery through each provider's `/models` listing. Listing never sends an inference request."""
import asyncio
import re
import time

from .config import validate_model
from .errors import Problem

# Listings mix chat models with image, audio and embedding services; drop what cannot answer in text.
NON_LANGUAGE = re.compile(
    r"(?:image|audio|speech|tts|asr|realtime|livetranslate|s2s|omni|embed|rerank|ocr|video|whisper|dall-e"
    r"|stable-diffusion|flux|wan\d|cosyvoice|fun-asr|qwen-mt|moderation|deep-research|deep-search|sre-gpu"
    r"|imagen|veo|sora|lyria|guard)", re.IGNORECASE)
CACHE_SECONDS = 300


def language_model(item: dict) -> bool:
    name = item.get("id")
    if not isinstance(name, str):
        return False
    try:
        validate_model(name)
    except ValueError:
        return False
    # Prefer declared capabilities; fall back to the name when a service lists IDs only.
    architecture = item.get("architecture") if isinstance(item.get("architecture"), dict) else {}
    output = item.get("output_modalities", architecture.get("output_modalities"))
    if isinstance(output, list):
        return bool(output) and all(modality == "text" for modality in output)
    return not NON_LANGUAGE.search(name)


def systemone_model(item: dict) -> bool:
    """Gateways that proxy several APIs tag the System One family through its endpoint types."""
    name = item.get("id")
    if not isinstance(name, str):
        return False
    try:
        validate_model(name)
    except ValueError:
        return False
    endpoints = item.get("supported_endpoint_types")
    return not isinstance(endpoints, list) or "typesafe-systemone" in endpoints


class ModelCatalog:
    def __init__(self, client):
        self.client = client
        self.cache: dict[tuple, tuple[float, dict]] = {}
        self.lock = asyncio.Lock()

    async def get(self, provider: dict, key: str, refresh: bool = False) -> dict:
        """List one provider's models, cached per endpoint for five minutes."""
        async with self.lock:
            slot = (provider["id"], provider["base_url"], key)
            cached = self.cache.get(slot)
            if cached and not refresh and time.monotonic() - cached[0] < CACHE_SECONDS:
                return cached[1]
            classify = systemone_model if provider["kind"] == "systemone" else language_model
            models = await self.collect(provider["base_url"], key, classify)
            result = {"provider_id": provider["id"],
                      "models": sorted(models, key=lambda item: item["id"].lower())}
            self.cache = {k: v for k, v in self.cache.items() if k[0] != provider["id"]}
            self.cache[slot] = (time.monotonic(), result)
            return result

    async def collect(self, base_url: str, key: str, classify) -> list[dict]:
        items, after, seen = [], None, set()
        headers = {"Authorization": "Bearer " + key} if key else {}
        for _ in range(20):
            # The same cursor under both names: OpenAI-style listings read `after`, Anthropic's `after_id`.
            response = await self.client.http.get(base_url + "/models", headers=headers,
                                                  params={"after": after, "after_id": after} if after else None)
            if response.status_code != 200:
                raise Problem("catalog_failed", f"Model list unavailable · HTTP {response.status_code}", 502,
                              http_status=response.status_code)
            try:
                data = response.json()
            except ValueError:
                data = None
            page = data.get("data") if isinstance(data, dict) else None
            if not isinstance(page, list):
                raise Problem("catalog_malformed", "Model list has an unexpected format", 502)
            for item in page:
                if isinstance(item, dict) and classify(item) and item["id"] not in seen:
                    seen.add(item["id"])
                    items.append({"id": item["id"]})
            if not data.get("has_more"):
                return items
            cursor = data.get("last_id")
            if not isinstance(cursor, str) or cursor == after:
                raise Problem("catalog_malformed", "Model list has an unexpected format", 502)
            after = cursor
        raise Problem("catalog_malformed", "Model list has an unexpected format", 502)

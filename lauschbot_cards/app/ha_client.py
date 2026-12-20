"""Home Assistant Core API client via Supervisor proxy."""

from __future__ import annotations

from typing import Any

import httpx

from .config import Settings


class HomeAssistantError(RuntimeError):
    """German-friendly HA / Supervisor API error."""


class HomeAssistantClient:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None):
        self.settings = settings
        self._client = client
        self._owns_client = client is None

    async def __aenter__(self) -> HomeAssistantClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30.0)
        return self

    async def __aexit__(self, *args: object) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()

    def _headers(self) -> dict[str, str]:
        token = self.settings.supervisor_token
        if not token:
            raise HomeAssistantError(
                "SUPERVISOR_TOKEN fehlt — Add-on braucht homeassistant_api: true."
            )
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        assert self._client is not None
        url = f"{self.settings.supervisor_core_api}{path}"
        try:
            response = await self._client.request(
                method, url, headers=self._headers(), **kwargs
            )
        except httpx.HTTPError as exc:
            raise HomeAssistantError(
                f"Home Assistant API nicht erreichbar: {exc}"
            ) from exc

        if response.status_code >= 400:
            detail = response.text[:300]
            raise HomeAssistantError(
                f"Home Assistant API-Fehler ({response.status_code}): {detail}"
            )

        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            return response.text

    async def get_state(self, entity_id: str) -> dict[str, Any]:
        data = await self._request("GET", f"/states/{entity_id}")
        if not isinstance(data, dict):
            raise HomeAssistantError("Unerwartete Antwort vom Status-Endpunkt")
        return data

    async def get_script_config(self, script_id: str) -> dict[str, Any]:
        script_id = script_id.removeprefix("script.")
        data = await self._request("GET", f"/config/script/config/{script_id}")
        if not isinstance(data, dict):
            raise HomeAssistantError("Unerwartete Script-Konfiguration")
        return data

    async def post_script_config(self, script_id: str, config: dict[str, Any]) -> None:
        script_id = script_id.removeprefix("script.")
        await self._request("POST", f"/config/script/config/{script_id}", json=config)

    async def call_service(
        self, domain: str, service: str, data: dict[str, Any] | None = None
    ) -> Any:
        return await self._request(
            "POST", f"/services/{domain}/{service}", json=data or {}
        )

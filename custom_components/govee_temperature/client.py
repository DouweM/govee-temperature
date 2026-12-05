"""Govee API client for Home Assistant integration."""

from __future__ import annotations

import logging

import httpx

from .models import GoveeDevice

_LOGGER = logging.getLogger(__name__)


class GoveeClientError(Exception):
    """Base exception for Govee client errors."""


class GoveeAuthenticationError(GoveeClientError):
    """Authentication error."""


class GoveeConnectionError(GoveeClientError):
    """Connection error."""


class GoveeClient:
    """Client for interacting with Govee API."""

    DEFAULT_API_URL = "https://app2.govee.com/bff-app/v1/device/list"
    DEFAULT_USER_AGENT = (
        "GoveeHome/7.0.12 (com.ihoment.GoVeeSensor; build:3; iOS 18.5.0) Alamofire/5.6.4"
    )
    DEFAULT_APP_VERSION = "7.0.12"
    DEFAULT_TIMEOUT = 30

    def __init__(
        self,
        auth_token: str,
        client_id: str,
        api_url: str | None = None,
        user_agent: str | None = None,
        app_version: str | None = None,
        timeout: int = DEFAULT_TIMEOUT,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        """Initialize the Govee client.

        Pass Home Assistant's shared `http_client` so no SSL context has to be
        created (which does blocking I/O) inside the event loop.
        """
        # Accept the Authorization header value as copied ("Bearer <token>")
        # as well as the bare token; the prefix is added in _headers.
        self.auth_token = auth_token.strip().removeprefix("Bearer ").strip()
        self.client_id = client_id
        self.api_url = api_url or self.DEFAULT_API_URL
        self.user_agent = user_agent or self.DEFAULT_USER_AGENT
        self.app_version = app_version or self.DEFAULT_APP_VERSION
        self.timeout = timeout
        self._http_client = http_client

    @property
    def _headers(self) -> dict[str, str]:
        """Get request headers."""
        return {
            "Authorization": f"Bearer {self.auth_token}",
            "clientId": self.client_id,
            "User-Agent": self.user_agent,
            "appVersion": self.app_version,
        }

    async def get_devices(self) -> list[GoveeDevice]:
        """Fetch all temperature/humidity devices from the API."""
        try:
            if self._http_client is not None:
                response = await self._http_client.get(
                    self.api_url, headers=self._headers, timeout=self.timeout
                )
            else:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.get(self.api_url, headers=self._headers)

            if response.status_code == 401:
                raise GoveeAuthenticationError("Authentication failed")

            response.raise_for_status()
            data = response.json()

            # Check for auth errors in response body (API returns HTTP 200 with status 401)
            response_status = data.get("status")
            if response_status == 401:
                message = data.get("message", "Authentication failed")
                _LOGGER.debug("API returned auth error: %s", message)
                raise GoveeAuthenticationError(message)

            devices = []
            for device_data in data.get("data", {}).get("devices", []):
                device = GoveeDevice.from_api_response(device_data)
                # Only include devices that have temperature data
                if device and device.data.temperature is not None:
                    devices.append(device)

            return devices

        except httpx.HTTPStatusError as err:
            if err.response.status_code == 401:
                raise GoveeAuthenticationError("Authentication failed") from err
            raise GoveeConnectionError(f"HTTP error: {err.response.status_code}") from err
        except httpx.RequestError as err:
            raise GoveeConnectionError(f"Connection error: {err}") from err

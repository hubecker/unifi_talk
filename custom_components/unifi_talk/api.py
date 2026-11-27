"""Small async client for the unofficial UniFi Talk local API."""
from __future__ import annotations

import aiohttp


class UniFiTalkApiError(Exception):
    """Raised when the console API cannot be used."""


class UniFiTalkApi:
    def __init__(self, host: str, username: str, password: str, verify_ssl: bool) -> None:
        self.base_url = f"https://{host.strip().rstrip('/')}"
        self.username = username
        self.password = password
        self.verify_ssl = verify_ssl
        self.session: aiohttp.ClientSession | None = None
        self.csrf_token: str | None = None
        self._authenticated = False

    async def async_login(self) -> None:
        if self.session is None or self.session.closed:
            connector = aiohttp.TCPConnector(ssl=self.verify_ssl)
            self.session = aiohttp.ClientSession(connector=connector)
        try:
            async with self.session.post(
                f"{self.base_url}/api/auth/login",
                json={"username": self.username, "password": self.password, "rememberMe": False},
                timeout=aiohttp.ClientTimeout(total=15),
            ) as response:
                if response.status >= 400:
                    raise UniFiTalkApiError(f"Login failed (HTTP {response.status})")
                self.csrf_token = response.headers.get("x-updated-csrf-token")
                if not self.csrf_token:
                    raise UniFiTalkApiError("UniFi OS did not return a CSRF token")
                self.session.headers.update({"X-CSRF-Token": self.csrf_token})
                self._authenticated = True
        except (aiohttp.ClientError, TimeoutError) as err:
            raise UniFiTalkApiError(str(err)) from err

    async def async_get(self, path: str):
        if self.session is None or self.session.closed or not self._authenticated:
            await self.async_login()
        assert self.session is not None
        try:
            async with self.session.get(
                f"{self.base_url}{path}", timeout=aiohttp.ClientTimeout(total=15)
            ) as response:
                if response.status in (401, 403):
                    self._authenticated = False
                    await self.async_login()
                    async with self.session.get(f"{self.base_url}{path}") as retry:
                        retry.raise_for_status()
                        return await retry.json(content_type=None)
                response.raise_for_status()
                return await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise UniFiTalkApiError(str(err)) from err

    async def async_close(self) -> None:
        if self.session and not self.session.closed:
            await self.session.close()

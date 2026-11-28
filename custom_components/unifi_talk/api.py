"""Small async client for the unofficial UniFi Talk local API."""
from __future__ import annotations

import asyncio
import base64
import json

import aiohttp
from yarl import URL


class UniFiTalkApiError(Exception):
    """Raised when the console API cannot be used."""

    def __init__(self, message: str, *, status: int | None = None, stage: str = "api") -> None:
        super().__init__(message)
        self.status = status
        self.stage = stage


class UniFiTalkApi:
    def __init__(self, host: str, username: str, password: str, verify_ssl: bool) -> None:
        self.base_url = f"https://{host.strip().rstrip('/')}"
        self.username = username
        self.password = password
        self.verify_ssl = verify_ssl
        self.session: aiohttp.ClientSession | None = None
        self.csrf_token: str | None = None
        self._authenticated = False
        self._login_lock = asyncio.Lock()

    async def async_login(self) -> None:
        """Authenticate once, even when several first requests arrive together."""
        async with self._login_lock:
            if self._authenticated and self.session and not self.session.closed:
                return
            if self.session is None or self.session.closed:
                connector = aiohttp.TCPConnector(ssl=self.verify_ssl)
                # UniFi consoles are commonly configured by IP address. aiohttp's
                # default cookie jar rejects cookies from IP hosts, including TOKEN.
                self.session = aiohttp.ClientSession(
                    connector=connector,
                    cookie_jar=aiohttp.CookieJar(unsafe=True),
                )
            try:
                async with self.session.post(
                    f"{self.base_url}/api/auth/login",
                    json={"username": self.username, "password": self.password, "rememberMe": False},
                    timeout=aiohttp.ClientTimeout(total=15),
                ) as response:
                    if response.status >= 400:
                        detail = await response.text()
                        raise UniFiTalkApiError(
                            f"UniFi OS login failed (HTTP {response.status}): {detail[:200]}",
                            status=response.status,
                            stage="login",
                        )
                    token_cookie = self.session.cookie_jar.filter_cookies(URL(self.base_url)).get("TOKEN")
                    if token_cookie is None:
                        raise UniFiTalkApiError(
                            "UniFi OS accepted the login but did not set a TOKEN session cookie",
                            stage="login",
                        )
                    self.csrf_token = response.headers.get("x-updated-csrf-token")
                    if not self.csrf_token:
                        try:
                            body = await response.json(content_type=None)
                        except (ValueError, aiohttp.ContentTypeError):
                            body = {}
                        self.csrf_token = body.get("csrf_token") or self._csrf_from_cookie()
                    if not self.csrf_token:
                        raise UniFiTalkApiError(
                            "Login succeeded but no CSRF token was found in the response header or TOKEN cookie"
                        )
                    self.session.headers.update({"X-CSRF-Token": self.csrf_token})
                    self._authenticated = True
            except (aiohttp.ClientError, TimeoutError) as err:
                raise UniFiTalkApiError(str(err)) from err

    def _csrf_from_cookie(self) -> str | None:
        """Read the csrfToken claim from UniFi OS's TOKEN JWT as a fallback."""
        if self.session is None:
            return None
        cookie = self.session.cookie_jar.filter_cookies(URL(self.base_url)).get("TOKEN")
        if cookie is None:
            return None
        try:
            payload = cookie.value.split(".")[1]
            payload += "=" * (-len(payload) % 4)
            return json.loads(base64.urlsafe_b64decode(payload)).get("csrfToken")
        except (IndexError, ValueError, json.JSONDecodeError):
            return None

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
                        if retry.status >= 400:
                            detail = await retry.text()
                            raise UniFiTalkApiError(
                                f"Talk API request {path} failed after re-login (HTTP {retry.status}): {detail[:200]}",
                                status=retry.status,
                                stage="api",
                            )
                        return await retry.json(content_type=None)
                response.raise_for_status()
                return await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise UniFiTalkApiError(str(err)) from err

    async def async_close(self) -> None:
        if self.session and not self.session.closed:
            await self.session.close()

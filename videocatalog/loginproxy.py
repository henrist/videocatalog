"""Let in this machine and one login proxy, such as oauth2-proxy, and nobody else."""

import base64
import secrets
from pathlib import Path

from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOCAL = ("127.0.0.1", "::1")


class LoginProxy:
    def __init__(self, ip: str, hostname: str, password_file: str) -> None:
        self.ip, self.hostname = ip, hostname
        self.password = Path(password_file).expanduser().read_text().strip()
        if not self.password:
            raise ValueError(f"{password_file} is empty")

    def protect(self, app: FastAPI) -> None:
        # Without this, a web page could point its own name at this machine and read everything.
        hosts = ["localhost", "127.0.0.1", self.hostname]
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)  # ty: ignore[invalid-argument-type]
        app.add_middleware(_OnlyKnown, proxy=self)  # ty: ignore[invalid-argument-type]


class _OnlyKnown:
    def __init__(self, app: ASGIApp, proxy: LoginProxy) -> None:
        self.app, self.proxy = app, proxy

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not self._known(scope):
            await PlainTextResponse("forbidden", 403)(scope, receive, send)
        else:
            await self.app(scope, receive, send)

    def _known(self, scope: Scope) -> bool:
        address = scope["client"][0]
        if address != self.proxy.ip:
            return address in LOCAL
        # The address alone proves nothing: another network may give it to another machine.
        sent = dict(scope["headers"]).get(b"authorization", b"").removeprefix(b"Basic ")
        try:
            password = base64.b64decode(sent).partition(b":")[2]
        except ValueError:
            return False
        return secrets.compare_digest(password, self.proxy.password.encode())

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException, status

PRIVATE_NET_ERRORS = "Private, loopback, multicast, link-local and reserved IPs are forbidden"


@dataclass(slots=True)
class SafeFetchConfig:
    timeout_seconds: float = 10.0
    max_response_bytes: int = 1_000_000
    max_redirects: int = 0
    allowed_schemes: tuple[str, ...] = ("https",)
    allowed_domains: tuple[str, ...] = ()


class SafeFetcher:
    """SSRF-hardened HTTP client: HTTPS-only, no redirects, blocks internal IPs."""

    def __init__(self, config: SafeFetchConfig | None = None):
        self.config = config or SafeFetchConfig()

    async def fetch_text(self, url: str) -> dict:
        parsed = urlparse(url)
        if parsed.scheme not in self.config.allowed_schemes:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Only HTTPS URLs allowed"
            )
        if not parsed.hostname:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Missing hostname")
        if self.config.allowed_domains and not self._host_allowed(parsed.hostname):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Domain not allowed")

        resolved_ips = self._resolve_and_validate(parsed.hostname)
        transport = httpx.AsyncHTTPTransport(retries=0)

        async with httpx.AsyncClient(
            timeout=self.config.timeout_seconds,
            follow_redirects=False,
            transport=transport,
        ) as client:
            response = await client.get(url, headers={"User-Agent": "AegisSafeFetcher/1.0"})
            if response.is_redirect:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Redirects are disabled")
            content = response.text
            if len(content.encode("utf-8")) > self.config.max_response_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Response too large"
                )
            return {
                "url": url,
                "status_code": response.status_code,
                "content_type": response.headers.get("content-type", ""),
                "resolved_ips": resolved_ips,
                "content": content,
            }

    def _host_allowed(self, host: str) -> bool:
        return any(host == domain or host.endswith(f".{domain}") for domain in self.config.allowed_domains)

    def _resolve_and_validate(self, hostname: str) -> list[str]:
        resolved: list[str] = []
        try:
            infos = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
        except socket.gaierror as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"DNS resolution failed: {exc}"
            ) from exc

        for info in infos:
            ip = info[4][0]
            addr = ipaddress.ip_address(ip)
            if (
                addr.is_private
                or addr.is_loopback
                or addr.is_multicast
                or addr.is_link_local
                or addr.is_reserved
                or addr.is_unspecified
            ):
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=PRIVATE_NET_ERRORS)
            resolved.append(ip)
        return sorted(set(resolved))

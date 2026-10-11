"""A frontend kizárólag HTTP-n keresztül kommunikál a backenddel."""

import httpx


class ApiClient:
    """Időkorlátos kérések a saját REST API-hoz."""

    def __init__(self, base_url: str, timeout: float = 5.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def health(self, *, database: bool = False) -> dict[str, str]:
        """Kérdezd le a backend vagy adatbázis állapotát."""
        path = "/health/db" if database else "/health"
        response = httpx.get(f"{self.base_url}{path}", timeout=self.timeout)
        response.raise_for_status()
        return response.json()

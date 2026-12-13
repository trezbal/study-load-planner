"""A frontend kizárólag HTTP-n keresztül kommunikál a backenddel."""

import httpx

MAINTENANCE_MESSAGE = "Az alkalmazás karbantartás alatt áll. Próbáld újra később."


def is_maintenance(error: httpx.HTTPStatusError) -> bool:
    """A többi 503-as hiba továbbra is a saját hibaüzenetét kapja."""
    response = error.response
    return response.status_code == 503 and response.headers.get("X-Maintenance-Mode") == "true"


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

    def list_subjects(self) -> list[dict[str, int | str]]:
        """Kérd le a tantárgyakat a backendtől, hálózati időkorláttal."""
        response = httpx.get(f"{self.base_url}/subjects", timeout=self.timeout)
        response.raise_for_status()
        return response.json()

    def create_subject(self, name: str) -> dict[str, int | str]:
        """Küldd el az új tantárgy nevét JSON-ként a backendnek."""
        response = httpx.post(
            f"{self.base_url}/subjects",
            json={"name": name},
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()

    def update_subject(self, subject_id: int, name: str) -> dict[str, int | str]:
        """Módosítsd az azonosítóval megadott tantárgy nevét."""
        response = httpx.patch(
            f"{self.base_url}/subjects/{subject_id}",
            json={"name": name},
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()

    def list_tasks(self) -> list[dict[str, int | str | bool]]:
        """Kérd le a ZH-kat és beadandókat a backendtől."""
        response = httpx.get(f"{self.base_url}/tasks", timeout=self.timeout)
        response.raise_for_status()
        return response.json()

    def create_task(self, data: dict[str, int | str | bool]) -> dict[str, int | str | bool]:
        """Küldd el az új feladat adatait JSON-ként a backendnek."""
        response = httpx.post(
            f"{self.base_url}/tasks", json=data, timeout=self.timeout
        )
        response.raise_for_status()
        return response.json()

    def update_task(
        self, task_id: int, data: dict[str, str | bool]
    ) -> dict[str, int | str | bool]:
        """Módosítsd a feladat hátralévő idejét és készültségét."""
        response = httpx.patch(
            f"{self.base_url}/tasks/{task_id}", json=data, timeout=self.timeout
        )
        response.raise_for_status()
        return response.json()

    def analyze_planning(
        self, data: dict[str, str]
    ) -> dict[str, list[dict[str, int | str | bool]]]:
        """Kérd a tárolt feladatok terheléselemzését a megadott időkerettel."""
        response = httpx.post(
            f"{self.base_url}/planning/analyze", json=data, timeout=self.timeout
        )
        response.raise_for_status()
        return response.json()

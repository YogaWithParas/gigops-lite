"""A small HTTP client for the GigOps API (the TypeScript service in api/).

The API stays the system of record: agents read facts from it and write `ai.*` audit
events to it. Every failure becomes one of two clear errors, so callers can degrade
gracefully instead of crashing a run.
"""

from __future__ import annotations

from typing import Any

import httpx

# Keep this short. A resume holds a claim for at most STALE_CLAIM_SECONDS (300 s) in
# front_desk/review.py, and audit writes happen during resumes.
DEFAULT_TIMEOUT_SECONDS = 5.0


class GigOpsApiError(RuntimeError):
    """The API answered with an error, or could not be reached."""


class ApiUnavailableError(GigOpsApiError):
    """Network error, timeout or a 5xx answer. Retrying later may help."""


class NotFoundError(GigOpsApiError):
    """The API says the thing does not exist (404)."""


class GigOpsApi:
    def __init__(
        self,
        base_url: str,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        # `transport` lets tests swap the network for httpx.MockTransport.
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport
        )

    def close(self) -> None:
        self._client.close()

    def _request(self, method: str, path: str, json: Any = None) -> Any:
        try:
            response = self._client.request(method, path, json=json)
        except httpx.HTTPError as exc:
            raise ApiUnavailableError(f"GigOps API unreachable: {type(exc).__name__}") from exc
        if response.status_code == 404:
            raise NotFoundError(f"{method} {path}: not found")
        if response.status_code >= 500:
            raise ApiUnavailableError(f"{method} {path}: server error {response.status_code}")
        if response.status_code >= 400:
            raise GigOpsApiError(f"{method} {path}: rejected ({response.status_code})")
        try:
            body = response.json()
        except ValueError as exc:
            raise GigOpsApiError(f"{method} {path}: answer was not JSON") from exc
        if not isinstance(body, dict) or "data" not in body:
            raise GigOpsApiError(f"{method} {path}: answer had no data field")
        return body["data"]

    def get_task(self, task_id: str) -> dict[str, Any]:
        data: dict[str, Any] = self._request("GET", f"/tasks/{_segment(task_id)}")
        return data

    def get_worker(self, worker_id: str) -> dict[str, Any]:
        # The API calls human gig workers "agents".
        data: dict[str, Any] = self._request("GET", f"/agents/{_segment(worker_id)}")
        return data

    def list_audit_for_entity(self, entity_id: str) -> list[dict[str, Any]]:
        data: list[dict[str, Any]] = self._request("GET", f"/audit/entities/{_segment(entity_id)}")
        return data

    def post_audit(
        self, event_type: str, entity_type: str, entity_id: str, summary: str
    ) -> dict[str, Any]:
        if not event_type.startswith("ai."):
            raise ValueError("agents may only write ai.* audit events")
        data: dict[str, Any] = self._request(
            "POST",
            "/audit",
            json={
                "eventType": event_type,
                "entityType": entity_type,
                "entityId": entity_id,
                "summary": summary[:500],
            },
        )
        return data


def _segment(value: str) -> str:
    """Make an id safe to put in a URL path (a model chooses these values)."""
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 80 or not all(c.isalnum() or c in "-_" for c in cleaned):
        raise NotFoundError(f"not a valid id: {value[:40]!r}")
    return cleaned

"""Monid gateway: one key, one endpoint, many providers.

POST {base}/v1/run with {provider, endpoint, input: {body, queryParams}}. A synchronous provider
answers with the finished run; an async one answers {runId, status} and is polled at
GET {base}/v1/runs/{runId}. The HTTP status mirrors the provider, so the run's own `status` and
`providerResponse.httpStatus` are read instead of raising on a 404 (a 404 is a normal "no match").
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Callable, Dict, Optional, Tuple

BASE_URL = "https://api.monid.ai"
TERMINAL = ("COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT")

Run = Dict[str, Any]
Transport = Callable[[str, str, Optional[Dict[str, Any]], Dict[str, str]],
                     Tuple[int, Dict[str, Any]]]


def _urllib_transport(method: str, url: str, body: Optional[Dict[str, Any]],
                      headers: Dict[str, str]) -> Tuple[int, Dict[str, Any]]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:  # the status mirrors the provider; the body is the run
        return e.code, json.loads(e.read() or b"{}")


class MonidGateway:
    """Runs one provider endpoint to completion. Returns (run, error); run is None on an outage."""

    def __init__(self, api_key: Optional[str] = None, transport: Optional[Transport] = None,
                 poll_seconds: float = 2.0, poll_timeout: float = 90.0) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("MONID_API_KEY", "")
        self._send = transport or _urllib_transport
        self.poll_seconds = poll_seconds
        self.poll_timeout = poll_timeout

    def run(self, provider: str, endpoint: str, *, body: Optional[Dict[str, Any]] = None,
            query: Optional[Dict[str, Any]] = None) -> Tuple[Optional[Run], str]:
        """Start a run and poll it until it finishes."""
        if not self.api_key:
            return None, "MONID_API_KEY not set"
        inp: Dict[str, Any] = {}
        if body:
            inp["body"] = body
        if query:
            inp["queryParams"] = query
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json",
                   "idempotency-key": str(uuid.uuid4())}
        payload = {"provider": provider, "endpoint": endpoint, "input": inp}
        try:
            code, data = self._send("POST", f"{BASE_URL}/v1/run", payload, headers)
        except Exception as e:  # noqa: BLE001 - any transport failure is an outage
            return None, f"gateway request failed: {type(e).__name__}"
        if code in (400, 401, 402, 403, 409, 422, 429) and "runId" not in data:
            return None, f"gateway HTTP {code}"
        deadline = time.time() + self.poll_timeout
        while data.get("status") not in TERMINAL:
            if time.time() > deadline:
                return None, "gateway poll timeout"
            time.sleep(self.poll_seconds)
            try:
                _, data = self._send("GET", f"{BASE_URL}/v1/runs/{data['runId']}", None,
                                     {"Authorization": f"Bearer {self.api_key}"})
            except Exception as e:  # noqa: BLE001
                return None, f"gateway poll failed: {type(e).__name__}"
        if data.get("status") != "COMPLETED":
            return None, f"run {data.get('status')}"
        return data, ""


def provider_status(run: Run) -> int:
    """The provider's own HTTP status inside a finished run (0 if missing)."""
    try:
        return int((run.get("providerResponse") or {}).get("httpStatus") or 0)
    except (TypeError, ValueError):
        return 0


def is_outage_status(code: int) -> bool:
    """Rate limits, server errors and missing statuses mean 'could not ask', not 'no match'."""
    return code == 0 or code == 429 or code >= 500


def output_data(run: Run) -> Dict[str, Any]:
    """The provider payload inside a finished run."""
    out = run.get("output") or {}
    data = out.get("data")
    return data if isinstance(data, dict) else out

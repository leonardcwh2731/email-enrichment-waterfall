"""Shared base for the three email finders that run through the Monid gateway."""

from __future__ import annotations

from typing import Optional

from email_waterfall.adapters.monid import MonidGateway, is_outage_status, provider_status
from email_waterfall.models import FinderResult


class GatewayFinder:
    """Common plumbing: call the gateway, map outages and misses."""

    name = ""
    billing = ""

    def __init__(self, gateway: Optional[MonidGateway] = None) -> None:
        self.gateway = gateway or MonidGateway()

    def _call(self, provider: str, endpoint: str, *, body=None, query=None):
        run, err = self.gateway.run(provider, endpoint, body=body, query=query)
        if run is None:
            return None, FinderResult(outage=True, reason=err)
        code = provider_status(run)
        if code == 404:
            return None, FinderResult(reason="no_match")
        if code != 200:
            return None, FinderResult(outage=is_outage_status(code), reason=f"http_{code}")
        return run, None

"""BounceBan via AnyAPI: deliverability verdict good | risky | bad. Billed on every call.

Chosen because it resolves catch-all domains instead of answering "accept all" for every
address on them. Only "good" counts as verified; "risky" is inconclusive.
"""

from __future__ import annotations

from typing import Optional

from email_waterfall.adapters.monid import MonidGateway, output_data, provider_status
from email_waterfall.models import VerifyResult
from email_waterfall.providers import PER_CALL


class BounceBanVerifier:
    """Calls AnyAPI `/email.verify` with route 'bounceban' through Monid."""

    name = "bounceban"
    billing = PER_CALL

    def __init__(self, gateway: Optional[MonidGateway] = None) -> None:
        self.gateway = gateway or MonidGateway()

    def verify(self, email: str) -> VerifyResult:
        """An unrecognised verdict is an outage, never a pass or a fail."""
        email = (email or "").strip().lower()
        run, _err = self.gateway.run("anyapi", "/email.verify",
                                     body={"email": email, "route": "bounceban"})
        if run is None:
            return VerifyResult(outage=True)
        code = provider_status(run)
        if code != 200:  # any non-answer from the verifier means we could not decide
            return VerifyResult(outage=True)
        data = output_data(run)
        items = data.get("items")
        if isinstance(items, list) and items:
            data = next((i for i in items if str(i.get("email", "")).lower() == email), items[0])
        status = str(data.get("status") or "").lower()
        if status not in ("good", "risky", "bad"):
            return VerifyResult(outage=True)
        return VerifyResult(status=status, score=int(data.get("score") or 0))

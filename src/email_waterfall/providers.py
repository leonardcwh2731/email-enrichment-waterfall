"""Provider interfaces and mock adapters.

Each finder declares how it bills, because billing decides its place in the waterfall:
  * FREE_ON_MISS  - charged only when it returns an address, so it is cheap to ask first;
  * PER_CALL      - charged on every request, hit or miss, so it is asked last.

The demo and the tests use the mock adapters, which read fixture data. A real adapter
would implement the same Protocol and read its key from the environment.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Mapping, Optional

try:  # Python 3.8+ has Protocol in typing
    from typing import Protocol
except ImportError:  # pragma: no cover
    from typing_extensions import Protocol  # type: ignore

from email_waterfall.models import Contact, FinderResult, VerifyResult

FREE_ON_MISS = "free_on_miss"
PER_CALL = "per_call"


@dataclass(frozen=True)
class Pricing:
    """How a provider charges. Costs here are fake example values, not real prices."""

    billing: str
    example_cost: float


# example values: fake costs in made-up units, only their ORDER matters to the demo.
EXAMPLE_PRICING: Dict[str, Pricing] = {
    "reverse_contact": Pricing(FREE_ON_MISS, 0.010),
    "hunter": Pricing(FREE_ON_MISS, 0.020),
    "prospeo_anyapi": Pricing(PER_CALL, 0.050),
    "bounceban": Pricing(PER_CALL, 0.005),
}


class EmailFinder(Protocol):
    """Finds a candidate address for one contact."""

    name: str
    pricing: Pricing

    def find(self, contact: Contact, domain: str) -> FinderResult:
        """Return a candidate address, a miss, or an outage."""
        ...


class Verifier(Protocol):
    """Checks whether an address is deliverable."""

    name: str
    pricing: Pricing

    def verify(self, email: str) -> VerifyResult:
        """Return 'good', 'bad', 'risky', or an outage."""
        ...


class MockFinder:
    """Finder backed by fixtures: {contact_id: {"email": ..., "outage": bool, ...}}."""

    def __init__(self, name: str, responses: Mapping[str, Mapping[str, object]],
                 pricing: Optional[Pricing] = None) -> None:
        self.name = name
        self.pricing = pricing or EXAMPLE_PRICING[name]
        self._responses = dict(responses)
        self.calls = 0

    def find(self, contact: Contact, domain: str) -> FinderResult:
        """Look the contact up in the fixtures."""
        self.calls += 1
        row = self._responses.get(contact.id) or {}
        if row.get("outage"):
            return FinderResult(outage=True, reason=str(row.get("reason") or "unreachable"))
        email = str(row.get("email") or "").lower()
        if not email:
            return FinderResult(reason="no_match")
        return FinderResult(email=email, provider_says_verified=bool(row.get("says_verified")))


class MockVerifier:
    """Verifier backed by fixtures: {email: "good" | "bad" | "risky" | "outage"}."""

    def __init__(self, verdicts: Mapping[str, str], name: str = "bounceban",
                 pricing: Optional[Pricing] = None) -> None:
        self.name = name
        self.pricing = pricing or EXAMPLE_PRICING[name]
        self._verdicts = {k.lower(): v for k, v in verdicts.items()}
        self.calls = 0

    def verify(self, email: str) -> VerifyResult:
        """Return the fixture verdict; unknown addresses are 'risky' (inconclusive)."""
        self.calls += 1
        verdict = self._verdicts.get(email.lower(), "risky")
        if verdict == "outage":
            return VerifyResult(outage=True)
        return VerifyResult(status=verdict, score=95 if verdict == "good" else 0)


def order_finders(finders):
    """Sort finders cheapest-on-miss first: free-on-miss before per-call, then by cost.

    With the example pricing this gives Reverse Contact -> Hunter -> Prospeo.
    """
    return sorted(finders, key=lambda f: (f.pricing.billing == PER_CALL, f.pricing.example_cost))

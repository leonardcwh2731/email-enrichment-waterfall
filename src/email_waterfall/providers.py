"""Provider interfaces and mock adapters.

Each tool declares how it bills, because billing decides its place in the waterfall:
  * FREE_ON_MISS  - charged only when it returns an address, so it is cheap to ask first;
  * PER_CALL      - charged on every request, hit or miss, so it is asked last.

The demo and the tests use the mock adapters, which read fixture data. The real adapters in
`email_waterfall.adapters` implement the same Protocols and read their keys from the environment.
"""

from __future__ import annotations

from typing import Dict, Mapping, Optional

try:  # Python 3.8+ has Protocol in typing
    from typing import Protocol
except ImportError:  # pragma: no cover
    from typing_extensions import Protocol  # type: ignore

from email_waterfall.models import Contact, FinderResult, VerifyResult

FREE_ON_MISS = "free_on_miss"
PER_CALL = "per_call"

# Billing model of each production tool. No prices are published, only how each one bills.
BILLING: Dict[str, str] = {
    "reverse_contact": FREE_ON_MISS,
    "hunter": FREE_ON_MISS,
    "prospeo_anyapi": PER_CALL,
    "bounceban": PER_CALL,
}

# The production waterfall. Prospeo via AnyAPI was dropped: on 60 live contacts it rescued no
# address the two free-on-a-miss finders had missed, while being the only per-call finder. Its
# adapter is kept as an OPTIONAL finder; if you pass it in, `order_finders` still puts it last.
PRODUCTION_ORDER = ("reverse_contact", "hunter")
OPTIONAL_FINDERS = ("prospeo_anyapi",)


class EmailFinder(Protocol):
    """Finds a candidate address for one contact."""

    name: str
    billing: str

    def find(self, contact: Contact, domain: str) -> FinderResult:
        """Return a candidate address, a miss, or an outage."""
        ...


class Verifier(Protocol):
    """Checks whether an address is deliverable."""

    name: str
    billing: str

    def verify(self, email: str) -> VerifyResult:
        """Return 'good', 'bad', 'risky', or an outage."""
        ...


class DomainLookup(Protocol):
    """Finds a company's own web domain from its name (the bootstrap step)."""

    name: str

    def find_domain(self, company_name: str) -> str:
        """Return a bare host, or '' when nothing usable was found."""
        ...


class MockFinder:
    """Finder backed by fixtures: {contact_id: {"email": ..., "outage": bool, ...}}."""

    def __init__(self, name: str, responses: Mapping[str, Mapping[str, object]],
                 billing: Optional[str] = None) -> None:
        self.name = name
        self.billing = billing or BILLING[name]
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

    def __init__(self, verdicts: Mapping[str, str], name: str = "bounceban") -> None:
        self.name = name
        self.billing = BILLING.get(name, PER_CALL)
        self._verdicts = {k.lower(): v for k, v in verdicts.items()}
        self.calls = 0

    def verify(self, email: str) -> VerifyResult:
        """Return the fixture verdict; unknown addresses are 'risky' (inconclusive)."""
        self.calls += 1
        verdict = self._verdicts.get(email.lower(), "risky")
        if verdict == "outage":
            return VerifyResult(outage=True)
        return VerifyResult(status=verdict, score=95 if verdict == "good" else 0)


class MockDomainLookup:
    """Domain lookup backed by fixtures: {company name: domain}."""

    name = "serper"

    def __init__(self, domains: Optional[Mapping[str, str]] = None) -> None:
        self._domains = {k.lower(): v for k, v in (domains or {}).items()}
        self.calls = 0

    def find_domain(self, company_name: str) -> str:
        """Return the fixture domain for this company, or ''."""
        self.calls += 1
        return self._domains.get(company_name.lower(), "")


def order_finders(finders):
    """Free-on-a-miss finders first, per-call finders last; production order breaks ties.

    Production: Reverse Contact -> Hunter. An optional per-call finder (Prospeo via AnyAPI)
    still sorts last if passed in.
    """
    def rank(f):
        known = f.name in PRODUCTION_ORDER
        pos = PRODUCTION_ORDER.index(f.name) if known else len(PRODUCTION_ORDER)
        return (f.billing == PER_CALL, pos)

    return sorted(finders, key=rank)

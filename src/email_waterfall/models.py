"""Data shapes shared by the waterfall, the guards and the tier rules."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

# Email status values.
VERIFIED = "verified"
VERIFIED_MANUAL = "verified (manual)"  # an address we vouch for, not one a provider confirmed
NOT_FOUND = "not_found"

# Outcome status values.
OUTCOME_VERIFIED = "verified"
OUTCOME_NOT_FOUND = "not_found"
OUTCOME_ERROR = "error"  # a provider or the verifier could not be asked; nothing written
OUTCOME_SKIPPED = "skipped"  # recover was asked about a contact that is not unreachable

# Tiers. A/B/C are reachable; D is "unreachable"; E is "do not contact".
REACHABLE_TIERS = ("A", "B", "C")
UNREACHABLE = "D"
DO_NOT_CONTACT = "E"


@dataclass
class Position:
    """One job on the contact's profile. `ended` is False for a role held now."""

    company: str
    ended: bool = True


@dataclass
class Contact:
    """A contact record as the enrichment step sees it."""

    id: str
    client_id: str
    full_name: str
    company_name: str = ""
    company_domain: str = ""
    linkedin_url: str = ""
    work_email: str = ""
    previous_work_email: str = ""
    alternate_emails: List[str] = field(default_factory=list)
    email_status: str = ""
    tier: str = ""
    intended_tier: str = ""
    do_not_contact: bool = False
    positions: List[Position] = field(default_factory=list)

    @property
    def first_name(self) -> str:
        parts = self.full_name.split()
        return parts[0] if parts else ""

    @property
    def last_name(self) -> str:
        parts = self.full_name.split()
        return parts[-1] if len(parts) > 1 else ""


@dataclass
class FinderResult:
    """What one email-finding provider returned.

    `outage` means the provider could not be asked (network, 5xx, missing key).
    It is NOT the same as a miss, and the waterfall treats it differently.
    """

    email: str = ""
    outage: bool = False
    reason: str = ""
    provider_says_verified: bool = False  # recorded, never trusted


@dataclass
class VerifyResult:
    """Deliverability verdict: 'good', 'bad', 'risky', or an outage."""

    status: str = ""
    outage: bool = False
    score: int = 0
    retryable: bool = False  # an empty/unrecognised verdict, worth one immediate re-check


@dataclass
class Outcome:
    """Result of one waterfall run, including the per-step attempt trace."""

    contact_id: str
    status: str = OUTCOME_NOT_FOUND
    email: str = ""
    source: str = ""
    confidence: int = 0
    attempts: List[str] = field(default_factory=list)
    tier_before: str = ""
    tier_after: str = ""
    stale_mode: bool = False
    note: Optional[str] = None

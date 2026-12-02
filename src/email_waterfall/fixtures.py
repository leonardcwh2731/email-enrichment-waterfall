"""Load the synthetic sample data into contacts, mock providers and a mock judge."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Tuple

from email_waterfall.models import Contact, Position
from email_waterfall.providers import MockDomainLookup, MockFinder, MockVerifier
from email_waterfall.stale import MockFamilyJudge

DEFAULT_DIR = Path(__file__).resolve().parents[2] / "data" / "sample"


def _read(directory: Path, name: str):
    return json.loads((directory / name).read_text())


def contact_from_dict(row: Dict[str, object]) -> Contact:
    """Build a Contact from one sample-data row (unknown keys are ignored)."""
    positions = [Position(company=str(p["company"]), ended=bool(p.get("ended", True)))
                 for p in row.get("positions") or []]  # type: ignore[union-attr]
    return Contact(
        id=str(row["id"]),
        client_id=str(row.get("client_id") or ""),
        full_name=str(row.get("full_name") or ""),
        company_name=str(row.get("company_name") or ""),
        company_domain=str(row.get("company_domain") or ""),
        linkedin_url=str(row.get("linkedin_url") or ""),
        work_email=str(row.get("work_email") or ""),
        email_status=str(row.get("email_status") or ""),
        tier=str(row.get("tier") or ""),
        intended_tier=str(row.get("intended_tier") or ""),
        do_not_contact=bool(row.get("do_not_contact")),
        positions=positions,
    )


def load(directory: Path = DEFAULT_DIR) -> Tuple[List[Contact], Dict[str, str], List[MockFinder],
                                                MockVerifier, MockFamilyJudge, MockDomainLookup]:
    """Return (contacts, scenario label per id, finders, verifier, judge, domain lookup)."""
    rows = _read(directory, "contacts.json")
    contacts = [contact_from_dict(r) for r in rows]
    scenarios = {str(r["id"]): str(r.get("scenario") or "") for r in rows}
    responses = _read(directory, "provider_responses.json")
    finders = [MockFinder(name, answers) for name, answers in responses.items()]
    verifier = MockVerifier(_read(directory, "verifier_verdicts.json"))
    judge = MockFamilyJudge(_read(directory, "corporate_families.json")["families"])
    lookup = MockDomainLookup(_read(directory, "search_domains.json"))
    return contacts, scenarios, finders, verifier, judge, lookup

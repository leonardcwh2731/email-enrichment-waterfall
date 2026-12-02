"""Stale-address detection: is the stored address at an employer the person has LEFT?

A provider can still mark that address "verified" (the old mailbox may even accept mail),
so deliverability alone cannot catch it. The test here is about ownership:

  1. Free-mail and empty addresses are out of scope (they follow the person).
  2. If the domain belongs to a company the person works at NOW, it is not stale.
  3. If the domain belongs to an ENDED past position, it is a stale candidate.
  4. A former-employer match is evidence, not a verdict: renames and moves inside one
     corporate group keep working addresses, so a `FamilyJudge` gets the last word.
"""

from __future__ import annotations

from typing import List, Mapping, Optional

try:
    from typing import Protocol
except ImportError:  # pragma: no cover
    from typing_extensions import Protocol  # type: ignore

from email_waterfall.guards import domain_belongs_to_company, domain_of, is_free_mail
from email_waterfall.models import Contact


class FamilyJudge(Protocol):
    """Decides whether two companies are the same corporate group (parent, rename, sibling)."""

    def same_group(self, company_a: str, company_b: str) -> Optional[bool]:
        """True / False, or None when unsure."""
        ...


class MockFamilyJudge:
    """Judge backed by a fixture list of company pairs known to be one group."""

    def __init__(self, groups: Optional[List[List[str]]] = None) -> None:
        self._groups = [{c.lower() for c in g} for g in (groups or [])]

    def same_group(self, company_a: str, company_b: str) -> Optional[bool]:
        """True if both names sit in the same fixture group, else False."""
        a, b = company_a.lower(), company_b.lower()
        return any(a in g and b in g for g in self._groups)


def current_companies(contact: Contact) -> List[str]:
    """The headline company plus every role still held."""
    names = [contact.company_name] + [p.company for p in contact.positions if not p.ended]
    return [n for n in names if (n or "").strip()]


def former_companies(contact: Contact) -> List[str]:
    """Companies from ended positions that the person does not also work at now."""
    current = {c.lower() for c in current_companies(contact)}
    return [p.company for p in contact.positions if p.ended and p.company.lower() not in current]


def stale_former_employer(contact: Contact, judge: Optional[FamilyJudge] = None) -> str:
    """Return the former employer the stored address belongs to, or '' if it is not stale."""
    dom = domain_of(contact.work_email)
    if not dom or is_free_mail(dom):
        return ""
    current = current_companies(contact)
    if any(domain_belongs_to_company(dom, c) for c in current):
        return ""
    for former in former_companies(contact):
        if not domain_belongs_to_company(dom, former):
            continue
        if judge is not None and any(judge.same_group(former, c) for c in current):
            return ""
        return former
    return ""


def is_stale(contact: Contact, judge: Optional[FamilyJudge] = None) -> bool:
    """True when the stored address belongs to an employer the person has left."""
    return bool(stale_former_employer(contact, judge))


def judge_from_fixture(data: Mapping[str, object]) -> MockFamilyJudge:
    """Build the mock judge from the sample-data `families` list."""
    return MockFamilyJudge(list(data.get("families") or []))  # type: ignore[arg-type]

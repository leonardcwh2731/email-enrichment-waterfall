"""Tier changes owned by the email step: unreachable, bounce, and recovery.

Rules:
  * "Do not contact" (E) always wins over "unreachable" (D). E is never touched here.
  * Before moving a reachable contact (A/B/C) to D, save its tier in `intended_tier`,
    and never overwrite an intended tier that is already set. Recovery restores it.
"""

from __future__ import annotations

from typing import Dict

from email_waterfall.models import DO_NOT_CONTACT, REACHABLE_TIERS, UNREACHABLE, Contact


def unreachable_changes(contact: Contact, reason: str) -> Dict[str, object]:
    """Fields that move a contact to the unreachable tier, or {} if the rule does not apply."""
    if contact.do_not_contact or contact.tier == DO_NOT_CONTACT:
        return {}
    changes: Dict[str, object] = {"tier": UNREACHABLE, "tier_reason": reason}
    if contact.tier in REACHABLE_TIERS and not contact.intended_tier:
        changes["intended_tier"] = contact.tier
    return changes


def bounce_changes(contact: Contact) -> Dict[str, object]:
    """A client's outreach to this contact bounced: the address is dead, move to D.

    Only reachable contacts move; a contact already in D or E is left alone.
    """
    if contact.tier not in REACHABLE_TIERS:
        return {}
    return unreachable_changes(contact, "outreach bounced")


def recovery_changes(contact: Contact, new_email: str) -> Dict[str, object]:
    """A verified address was found for an unreachable contact: restore its saved tier."""
    if contact.tier != UNREACHABLE or not contact.intended_tier:
        return {}
    return {"tier": contact.intended_tier, "intended_tier": "", "work_email": new_email}


def apply(contact: Contact, changes: Dict[str, object]) -> None:
    """Write a change dict onto a contact in place."""
    for key, value in changes.items():
        setattr(contact, key, value)

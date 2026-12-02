"""The waterfall: ask providers in cost order, guard and verify every candidate.

Per contact:
  1. Decide the mode: normal, stale (the stored address is at a former employer), or an
     operator re-check of an address they vouched for.
  2. Resolve a company domain that belongs to the CURRENT company: the stored domain, then the
     work-email domain, then a Serper (Google) search on the company name.
  3. Ask each finder, cheapest-on-miss first. Every candidate passes the shared guards,
     then the deliverability verifier. The first "good" address wins.
  4. If nothing verified: an outage writes nothing; otherwise apply the honest fallback
     (keep a vouched address, or move to "unreachable"). A stored address on the contact's own
     company domain is verified first: "good" counts as verified, "bad" means unreachable, and
     only an inconclusive verdict keeps it as "verified (manual)".

The waterfall never gives an unreachable contact its saved tier back, even when it finds a
good address. That is the job of `recover`, a separate step run on purpose for contacts in
the unreachable tier.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Tuple

from email_waterfall import tiers
from email_waterfall.costs import CostMeter
from email_waterfall.guards import (
    candidate_rejection,
    domain_belongs_to_company,
    domain_of,
    is_free_mail,
    is_shortener,
    normalize_domain,
)
from email_waterfall.models import (
    DO_NOT_CONTACT,
    NOT_FOUND,
    OUTCOME_ERROR,
    OUTCOME_NOT_FOUND,
    OUTCOME_SKIPPED,
    OUTCOME_VERIFIED,
    REACHABLE_TIERS,
    UNREACHABLE,
    VERIFIED,
    VERIFIED_MANUAL,
    Contact,
    Outcome,
)
from email_waterfall.providers import (
    PER_CALL,
    DomainLookup,
    EmailFinder,
    Verifier,
    order_finders,
)
from email_waterfall.stale import FamilyJudge, stale_former_employer


class ContactStore:
    """In-memory contact storage. Swap for a database-backed class in production."""

    def __init__(self, contacts: Iterable[Contact] = ()) -> None:
        self._rows: Dict[str, Contact] = {c.id: c for c in contacts}

    def get(self, contact_id: str) -> Contact:
        """Return the contact or raise KeyError."""
        return self._rows[contact_id]

    def all(self) -> List[Contact]:
        """Every stored contact, in insertion order."""
        return list(self._rows.values())

    def update(self, contact_id: str, changes: Dict[str, object]) -> None:
        """Apply a change dict to one contact."""
        tiers.apply(self._rows[contact_id], changes)


def rotate_email(contact: Contact, new_email: str) -> Dict[str, object]:
    """Newest address becomes work_email; older ones shift down, each kept exactly once."""
    new_email = new_email.lower()
    if new_email == (contact.work_email or "").lower():
        return {}
    history = [contact.work_email, contact.previous_work_email] + list(contact.alternate_emails)
    older: List[str] = []
    for addr in history:
        addr = (addr or "").lower()
        if addr and addr != new_email and addr not in older:
            older.append(addr)
    return {
        "work_email": new_email,
        "previous_work_email": older[0] if older else "",
        "alternate_emails": older[1:],
    }


class Waterfall:
    """Runs the email waterfall against a store, metering every call."""

    def __init__(self, store: ContactStore, finders: Iterable[EmailFinder], verifier: Verifier,
                 meter: CostMeter, judge: Optional[FamilyJudge] = None,
                 domain_lookup: Optional[DomainLookup] = None) -> None:
        self.store = store
        self.finders = order_finders(list(finders))
        self.verifier = verifier
        self.meter = meter
        self.judge = judge
        self.domain_lookup = domain_lookup

    # ── metering ────────────────────────────────────────────────────────────
    def _issue(self, provider: str, operation: str) -> None:
        """Count the call BEFORE it is made, so an error is still on the books."""
        self.meter.log(provider, operation, calls=1)

    def _bill(self, provider: str, operation: str, billed: bool) -> None:
        if billed:
            self.meter.log(provider, operation, calls=0, billed=1)

    # ── public entry points ────────────────────────────────────────────────
    def check_stale_and_fix(self, contact_id: str) -> Optional[Outcome]:
        """Re-run the waterfall in stale mode if the stored address is at a former employer.

        Returns None when the address is fine and nothing needed doing.
        """
        contact = self.store.get(contact_id)
        if contact.tier not in REACHABLE_TIERS:
            return None
        former = stale_former_employer(contact, self.judge)
        if not former:
            return None
        return self.enrich(contact_id, stale=True, stale_reason=former)

    def enrich(self, contact_id: str, *, stale: bool = False, operator_requested: bool = False,
               stale_reason: str = "") -> Outcome:
        """Find and verify one contact's current work address. See the module docstring."""
        contact = self.store.get(contact_id)
        self.meter.client = contact.client_id
        out = Outcome(contact_id=contact_id, tier_before=contact.tier, tier_after=contact.tier,
                      stale_mode=stale)

        refused_domain = ""
        manual_rerun = False
        if stale:
            refused_domain = domain_of(contact.work_email)
            out.attempts.append(f"stale_mode(old={refused_domain}, left={stale_reason or '?'})")
        elif contact.email_status == VERIFIED_MANUAL:
            fits = domain_belongs_to_company(domain_of(contact.work_email), contact.company_name)
            if not (operator_requested and not fits):
                out.status, out.email, out.confidence = OUTCOME_VERIFIED, contact.work_email, 100
                out.attempts.append("operator_vouched_skip(no calls)")
                return out
            manual_rerun = True
            out.attempts.append("operator_vouched_rerun(address no longer fits company)")

        domain = self._resolve_domain(contact, refused_domain, out)
        verdicts: Dict[str, str] = {}
        winner, outage = self._run_steps(contact, domain, refused_domain, out, verdicts)
        if winner:
            return out
        if outage:
            out.status = OUTCOME_ERROR
            out.attempts.append("outage_nothing_written")
            return out
        return self._fallback(contact, out, stale=stale, manual_rerun=manual_rerun,
                              verdicts=verdicts)

    def recover(self, contact_id: str) -> Outcome:
        """Re-check an unreachable contact; if a good address turns up, restore its saved tier.

        This is the only place a saved tier comes back. Contacts outside the unreachable tier
        are left alone with no calls. With no saved tier the address is still saved, and the
        tier is left for the next tiering pass.
        """
        contact = self.store.get(contact_id)
        if contact.tier != UNREACHABLE:
            return Outcome(contact_id=contact_id, tier_before=contact.tier,
                           tier_after=contact.tier, status=OUTCOME_SKIPPED,
                           note="not unreachable, nothing to recover")
        out = self.enrich(contact_id)
        if out.status != OUTCOME_VERIFIED:
            return out
        changes = tiers.recovery_changes(contact, out.email)
        if changes:
            self.store.update(contact_id, changes)
            out.attempts.append(f"recovered_saved_tier({contact.tier})")
            out.note = "saved tier restored"
        else:
            out.attempts.append("no_saved_tier(left for tiering)")
            out.note = "no saved tier; left for tiering"
        out.tier_after = contact.tier
        return out

    def record_bounce(self, contact_id: str) -> Dict[str, object]:
        """A client's email to this contact bounced: move it to the unreachable tier."""
        contact = self.store.get(contact_id)
        changes = tiers.bounce_changes(contact)
        self.store.update(contact_id, changes)
        return changes

    # ── steps ───────────────────────────────────────────────────────────────
    def _resolve_domain(self, contact: Contact, refused: str, out: Outcome) -> str:
        stored = normalize_domain(contact.company_domain)
        if stored:
            if is_shortener(stored):
                out.attempts.append(f"company_domain_is_shortener({stored})_dropped")
            elif not domain_belongs_to_company(stored, contact.company_name):
                out.attempts.append(f"company_domain_not_current_company({stored})_dropped")
            else:
                return stored
        email_dom = domain_of(contact.work_email)
        if (email_dom and email_dom != refused and not is_shortener(email_dom)
                and domain_belongs_to_company(email_dom, contact.company_name)):
            out.attempts.append(f"domain_from_work_email({email_dom})")
            return email_dom
        if self.domain_lookup is not None and contact.company_name:
            name = self.domain_lookup.name
            self._issue(name, "find_domain")
            self._bill(name, "find_domain", True)
            found = normalize_domain(self.domain_lookup.find_domain(contact.company_name))
            if (found and found != refused and not is_shortener(found)
                    and domain_belongs_to_company(found, contact.company_name)):
                out.attempts.append(f"domain_from_{name}({found})")
                self.store.update(contact.id, {"company_domain": found})
                return found
            out.attempts.append(f"domain_from_{name}=none")
        out.attempts.append("no_domain(LinkedIn-keyed steps still run)")
        return ""

    def _run_steps(self, contact: Contact, domain: str, refused: str, out: Outcome,
                   verdicts: Optional[Dict[str, str]] = None) -> Tuple[str, bool]:
        """Return (winning address or '', whether any provider or the verifier was down)."""
        tried = set()
        outage = False
        for finder in self.finders:
            step = finder.name
            self._issue(step, "find_email")
            found = finder.find(contact, domain)
            self._bill(step, "find_email", finder.billing == PER_CALL or bool(found.email))
            if found.outage:
                outage = True
                out.attempts.append(f"{step}=outage({found.reason})")
                continue
            if not found.email:
                out.attempts.append(f"{step}=miss")
                continue
            if found.email in tried:
                out.attempts.append(f"{step}=same_as_earlier({found.email})")
                continue
            tried.add(found.email)
            claim = ", provider said verified" if found.provider_says_verified else ""
            why = candidate_rejection(found.email, contact.full_name, contact.company_name,
                                      refused)
            if why:
                out.attempts.append(f"{step}=rejected:{why}({found.email}{claim})")
                continue
            good, down = self._verified(step, found.email, out, verdicts)
            outage = outage or down
            if good:
                self._mark_verified(contact, found.email, step, out)
                return found.email, outage
        return "", outage

    def _verified(self, step: str, email: str, out: Outcome,
                  verdicts: Optional[Dict[str, str]] = None) -> Tuple[bool, bool]:
        name = self.verifier.name
        self._issue(name, "verify")
        verdict = self.verifier.verify(email)
        self._bill(name, "verify", self.verifier.billing == PER_CALL)
        if verdict.outage:
            out.attempts.append(f"{step}=found({email}); {name}=outage")
            return False, True
        if verdicts is not None:
            verdicts[email.lower()] = verdict.status
        out.attempts.append(f"{step}=found({email}); {name}={verdict.status}")
        if verdict.status == "good":
            out.confidence = verdict.score
            return True, False
        return False, False

    def _mark_verified(self, contact: Contact, email: str, source: str, out: Outcome) -> None:
        changes: Dict[str, object] = {"email_status": VERIFIED}
        changes.update(rotate_email(contact, email))
        self.store.update(contact.id, changes)
        out.status, out.email, out.source = OUTCOME_VERIFIED, email, source
        out.tier_after = contact.tier

    def _fallback(self, contact: Contact, out: Outcome, *, stale: bool, manual_rerun: bool,
                  verdicts: Optional[Dict[str, str]] = None) -> Outcome:
        out.status = OUTCOME_NOT_FOUND
        if manual_rerun:
            out.status, out.email = OUTCOME_VERIFIED, contact.work_email
            out.note = "no newer address; operator-vouched one kept"
            return out
        if contact.do_not_contact or contact.tier == DO_NOT_CONTACT:
            self.store.update(contact.id, {"email_status": NOT_FOUND})
            out.note = "do-not-contact wins over unreachable"
            return out
        own = domain_of(contact.work_email)
        bounces = False
        if (not stale and contact.tier in REACHABLE_TIERS and own and not is_free_mail(own)
                and domain_belongs_to_company(own, contact.company_name)
                and contact.company_name):
            # The stored address sits on the person's own company domain. Ask the verifier
            # rather than assume it works: an address on the right domain can still bounce.
            stored = contact.work_email.lower()
            verdicts = verdicts if verdicts is not None else {}
            if stored not in verdicts:
                good, _down = self._verified("stored_address", stored, out, verdicts)
                if good:
                    self._mark_verified(contact, stored, "stored_address", out)
                    out.note = "stored address verified"
                    return out
            status = verdicts.get(stored, "")  # "" = verifier outage: inconclusive
            if status != "bad":
                self.store.update(contact.id, {"email_status": VERIFIED_MANUAL})
                out.note = "kept: stored address is on own company domain (verifier inconclusive)"
                return out
            bounces = True
        self.store.update(contact.id, {"email_status": NOT_FOUND})
        reason = ("stale address, no current one found" if stale
                  else "stored address bounces" if bounces else "no deliverable email")
        self.store.update(contact.id, tiers.unreachable_changes(contact, reason))
        out.tier_after = contact.tier
        out.note = f"unreachable, saved tier {contact.intended_tier or '-'}"
        return out

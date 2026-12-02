from __future__ import annotations

from email_waterfall.models import VERIFIED_MANUAL, Contact
from email_waterfall.providers import (
    BILLING,
    OPTIONAL_FINDERS,
    PER_CALL,
    PRODUCTION_ORDER,
    MockDomainLookup,
    MockFinder,
    order_finders,
)

GOOD = "dana.okafor@acmestudio.example"


def test_production_finders_are_reverse_contact_then_hunter():
    assert PRODUCTION_ORDER == ("reverse_contact", "hunter")
    assert "prospeo_anyapi" in OPTIONAL_FINDERS and "prospeo_anyapi" not in PRODUCTION_ORDER


def test_order_is_free_on_miss_first_then_per_call():
    finders = [MockFinder(n, {}) for n in ("prospeo_anyapi", "hunter", "reverse_contact")]
    assert [f.name for f in order_finders(finders)] == [
        "reverse_contact", "hunter", "prospeo_anyapi"]
    assert BILLING["prospeo_anyapi"] == PER_CALL


def test_first_good_address_wins_and_later_steps_are_not_asked(make_wf, contact):
    wf, store, _ = make_wf(contact, {"reverse_contact": {"email": GOOD},
                                     "hunter": {"email": "other@acmestudio.example"}},
                           {GOOD: "good"})
    out = wf.enrich("x1")
    assert out.status == "verified" and out.source == "reverse_contact"
    assert store.get("x1").work_email == GOOD
    hunter = next(f for f in wf.finders if f.name == "hunter")
    assert hunter.calls == 0


def test_bad_verdict_falls_through_to_next_provider(make_wf, contact):
    wf, _, _ = make_wf(contact, {"reverse_contact": {"email": "dana@acmestudio.example"},
                                 "hunter": {"email": GOOD}},
                       {"dana@acmestudio.example": "bad", GOOD: "good"})
    out = wf.enrich("x1")
    assert out.source == "hunter"
    assert any("bounceban=bad" in a for a in out.attempts)


def test_provider_verified_former_employer_is_rejected(make_wf, contact):
    old = "dana.okafor@northwindmedia.example"
    wf, _, _ = make_wf(contact, {"reverse_contact": {"email": old, "says_verified": True}},
                       {old: "good"})
    out = wf.enrich("x1")
    assert out.status == "not_found"
    assert "rejected:not_current_company" in out.attempts[0]
    assert "provider said verified" in out.attempts[0]
    assert wf.verifier.calls == 0  # never even paid to verify it


def test_total_failure_moves_to_unreachable_and_saves_tier(make_wf, contact):
    wf, store, _ = make_wf(contact)
    out = wf.enrich("x1")
    c = store.get("x1")
    assert (out.tier_after, c.tier, c.intended_tier, c.email_status) == ("D", "D", "A", "not_found")


def test_outage_writes_nothing(make_wf, contact):
    wf, store, _ = make_wf(contact, {"hunter": {"outage": True, "reason": "http_503"}})
    out = wf.enrich("x1")
    assert out.status == "error"
    assert store.get("x1").tier == "A" and store.get("x1").email_status == ""


def test_verifier_outage_is_also_not_a_miss(make_wf, contact):
    wf, store, _ = make_wf(contact, {"reverse_contact": {"email": GOOD}}, {GOOD: "outage"})
    assert wf.enrich("x1").status == "error"
    assert store.get("x1").tier == "A"


def test_do_not_contact_wins_over_unreachable(make_wf, contact):
    contact.tier, contact.do_not_contact = "E", True
    wf, store, _ = make_wf(contact)
    wf.enrich("x1")
    assert store.get("x1").tier == "E"


def test_own_domain_address_is_kept_when_nothing_new(make_wf, contact):
    contact.work_email = "dana@acmestudio.example"
    wf, store, _ = make_wf(contact)
    out = wf.enrich("x1")
    assert store.get("x1").tier == "A" and store.get("x1").email_status == VERIFIED_MANUAL
    assert out.note.startswith("kept")


def test_own_domain_address_that_bounces_is_unreachable(make_wf, contact):
    contact.work_email = "dana@acmestudio.example"
    wf, store, _ = make_wf(contact, verdicts={"dana@acmestudio.example": "bad"})
    out = wf.enrich("x1")
    assert store.get("x1").tier == "D" and store.get("x1").intended_tier == "A"
    assert store.get("x1").email_status != VERIFIED_MANUAL
    assert "bounces" in out.note or out.tier_after == "D"


def test_own_domain_address_that_verifies_is_verified(make_wf, contact):
    contact.work_email = "dana@acmestudio.example"
    wf, store, _ = make_wf(contact, verdicts={"dana@acmestudio.example": "good"})
    out = wf.enrich("x1")
    assert out.status == "verified" and out.source == "stored_address"
    assert store.get("x1").tier == "A"


def test_own_domain_address_already_checked_is_not_rechecked(make_wf, contact):
    contact.work_email = "dana@acmestudio.example"
    wf, store, _ = make_wf(contact, {"reverse_contact": {"email": "dana@acmestudio.example"}},
                           verdicts={"dana@acmestudio.example": "bad"})
    wf.enrich("x1")
    assert wf.verifier.calls == 1
    assert store.get("x1").tier == "D"


def test_operator_vouched_address_skips_providers_by_default(make_wf, contact):
    contact.work_email, contact.email_status = "dana@other.example", VERIFIED_MANUAL
    wf, _, meter = make_wf(contact, {"reverse_contact": {"email": GOOD}}, {GOOD: "good"})
    out = wf.enrich("x1")
    assert out.attempts == ["operator_vouched_skip(no calls)"]
    assert meter.rows() == []


def test_operator_recheck_keeps_vouched_address_when_nothing_found(make_wf, contact):
    contact.work_email, contact.email_status = "dana@other.example", VERIFIED_MANUAL
    wf, store, _ = make_wf(contact)
    out = wf.enrich("x1", operator_requested=True)
    assert out.status == "verified" and out.email == "dana@other.example"
    assert store.get("x1").tier == "A"


def test_shortener_company_domain_is_dropped(make_wf):
    c = Contact(id="x1", client_id="c", full_name="Dana Okafor", company_name="Acme Studio",
                company_domain="bit.ly", tier="B")
    wf, _, _ = make_wf(c)
    out = wf.enrich("x1")
    assert out.attempts[0].startswith("company_domain_is_shortener")


def test_new_address_rotates_older_ones_without_duplicates(make_wf, contact):
    contact.work_email = "d.okafor@acmestudio.example"
    contact.previous_work_email = "dana@northwindmedia.example"
    wf, store, _ = make_wf(contact, {"reverse_contact": {"email": GOOD}}, {GOOD: "good"})
    wf.enrich("x1")
    c = store.get("x1")
    assert c.work_email == GOOD
    assert c.previous_work_email == "d.okafor@acmestudio.example"
    assert c.alternate_emails == ["dana@northwindmedia.example"]


def test_waterfall_alone_never_restores_a_saved_tier(make_wf, contact):
    contact.tier, contact.intended_tier = "D", "B"
    wf, store, _ = make_wf(contact, {"reverse_contact": {"email": GOOD}}, {GOOD: "good"})
    out = wf.enrich("x1")
    c = store.get("x1")
    assert out.status == "verified" and c.work_email == GOOD
    assert (c.tier, c.intended_tier, out.tier_after) == ("D", "B", "D")


def test_recover_restores_saved_tier_when_a_good_address_is_found(make_wf, contact):
    contact.tier, contact.intended_tier = "D", "B"
    wf, store, _ = make_wf(contact, {"reverse_contact": {"email": GOOD}}, {GOOD: "good"})
    out = wf.recover("x1")
    c = store.get("x1")
    assert (out.status, out.tier_before, out.tier_after) == ("verified", "D", "B")
    assert (c.tier, c.intended_tier, c.work_email) == ("B", "", GOOD)
    assert "recovered_saved_tier(B)" in out.attempts


def test_recover_with_nothing_found_keeps_contact_unreachable(make_wf, contact):
    contact.tier, contact.intended_tier = "D", "B"
    wf, store, _ = make_wf(contact)
    out = wf.recover("x1")
    assert out.status == "not_found"
    assert (store.get("x1").tier, store.get("x1").intended_tier) == ("D", "B")


def test_recover_without_saved_tier_saves_address_but_leaves_tier(make_wf, contact):
    contact.tier = "D"
    wf, store, _ = make_wf(contact, {"reverse_contact": {"email": GOOD}}, {GOOD: "good"})
    out = wf.recover("x1")
    assert out.status == "verified" and store.get("x1").tier == "D"
    assert "no_saved_tier(left for tiering)" in out.attempts


def test_recover_skips_a_reachable_contact_with_no_calls(make_wf, contact):
    wf, store, meter = make_wf(contact, {"reverse_contact": {"email": GOOD}}, {GOOD: "good"})
    out = wf.recover("x1")
    assert out.status == "skipped" and store.get("x1").tier == "A"
    assert meter.rows() == []


def test_serper_bootstrap_used_only_when_no_domain_fits(make_wf):
    c = Contact(id="x1", client_id="c", full_name="Dana Okafor", company_name="Acme Studio",
                company_domain="bluepeak.example", tier="B")
    wf, store, meter = make_wf(c, {"hunter": {"email": GOOD}}, {GOOD: "good"})
    wf.domain_lookup = MockDomainLookup({"Acme Studio": "acmestudio.example"})
    out = wf.enrich("x1")
    assert "domain_from_serper(acmestudio.example)" in out.attempts
    assert store.get("x1").company_domain == "acmestudio.example"
    assert meter.breakdown()["serper"]["calls"] == 1


def test_serper_result_for_another_company_is_ignored(make_wf, contact):
    contact.company_domain = ""
    wf, _, _ = make_wf(contact)
    wf.domain_lookup = MockDomainLookup({"Acme Studio": "bluepeak.example"})
    assert "domain_from_serper=none" in wf.enrich("x1").attempts

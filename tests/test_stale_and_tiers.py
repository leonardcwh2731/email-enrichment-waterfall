from __future__ import annotations

from email_waterfall.models import Contact, Position
from email_waterfall.stale import MockFamilyJudge, is_stale
from email_waterfall.tiers import bounce_changes, unreachable_changes


def _moved() -> Contact:
    return Contact(id="x1", client_id="c", full_name="Dana Okafor", company_name="Hollis Group",
                   work_email="dana@wk.example", tier="B", email_status="verified",
                   positions=[Position("Whitfield & Kerr", ended=True)])


def test_address_at_ended_employer_is_stale():
    assert is_stale(_moved())


def test_free_mail_is_never_stale():
    c = _moved()
    c.work_email = "dana@gmail.com"
    assert not is_stale(c)


def test_still_held_role_is_not_stale():
    c = _moved()
    c.positions = [Position("Whitfield & Kerr", ended=False)]
    assert not is_stale(c)


def test_same_corporate_group_is_not_stale():
    judge = MockFamilyJudge([["Whitfield & Kerr", "Hollis Group"]])
    assert not is_stale(_moved(), judge)


def test_stale_mode_refuses_the_old_domain_even_if_deliverable(make_wf):
    c = _moved()
    old, new = "dana@wk.example", "dana@hollisgroup.example"
    wf, store, _ = make_wf(c, {"reverse_contact": {"email": old}, "hunter": {"email": new}},
                           {old: "good", new: "good"})
    out = wf.check_stale_and_fix("x1")
    assert out.stale_mode and out.email == new
    assert any("stale_domain_refused" in a for a in out.attempts)
    assert store.get("x1").previous_work_email == old


def test_stale_with_nothing_found_goes_unreachable_not_kept(make_wf):
    wf, store, _ = make_wf(_moved())
    wf.check_stale_and_fix("x1")
    assert store.get("x1").tier == "D" and store.get("x1").intended_tier == "B"


def test_check_stale_does_nothing_for_a_current_address(make_wf, contact):
    contact.work_email = "dana@acmestudio.example"
    wf, _, meter = make_wf(contact)
    assert wf.check_stale_and_fix("x1") is None
    assert meter.rows() == []


def test_intended_tier_is_never_overwritten():
    c = _moved()
    c.tier, c.intended_tier = "C", "A"
    assert "intended_tier" not in unreachable_changes(c, "test")


def test_bounce_moves_reachable_contact_only():
    c = _moved()
    assert bounce_changes(c) == {"tier": "D", "tier_reason": "outreach bounced",
                                 "intended_tier": "B"}
    c.tier = "E"
    assert bounce_changes(c) == {}

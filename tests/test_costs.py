from __future__ import annotations

from datetime import date

from email_waterfall.costs import CostMeter


def test_each_day_gets_its_own_row():
    m = CostMeter(today=date(2026, 3, 2))
    m.log("hunter", "find_email", billed=1)
    m.set_day(date(2026, 3, 3))
    m.log("hunter", "find_email", billed=1)
    assert [r["day"] for r in m.rows()] == ["2026-03-02", "2026-03-03"]
    assert m.billed_total(day="2026-03-03") == 1


def test_same_bucket_accumulates():
    m = CostMeter(today=date(2026, 3, 2))
    m.log("hunter", "find_email", billed=1)
    m.log("hunter", "find_email")
    (row,) = m.rows()
    assert row["calls"] == 2 and row["billed"] == 1


def test_stage_scope_restores_outer_stage_and_splits_rows():
    m = CostMeter(today=date(2026, 3, 2))
    with m.stage_scope("digest_send"):
        with m.stage_scope("digest_preview"):
            m.log("prospeo_anyapi", "find_email", billed=1)
        assert m.stage == "digest_send"
        m.log("prospeo_anyapi", "find_email", billed=1)
    assert m.stage == ""
    assert {r["stage"] for r in m.rows()} == {"digest_send", "digest_preview"}
    assert m.billed_total(stage_prefix="digest_send") == 1


def test_miss_is_metered_free_for_free_on_miss_but_billed_for_per_call(make_wf, contact):
    wf, _, meter = make_wf(contact, names=("prospeo_anyapi", "hunter", "reverse_contact"))
    wf.enrich("x1")
    b = meter.breakdown()
    assert b["reverse_contact"] == {"calls": 1, "billed": 0}
    assert b["hunter"] == {"calls": 1, "billed": 0}
    assert b["prospeo_anyapi"] == {"calls": 1, "billed": 1}


def test_outage_is_still_counted_as_an_issued_call(make_wf, contact):
    wf, _, meter = make_wf(contact, {"prospeo_anyapi": {"outage": True}},
                           names=("prospeo_anyapi", "hunter", "reverse_contact"))
    wf.enrich("x1")
    b = meter.breakdown(client="client-a")
    assert b["prospeo_anyapi"] == {"calls": 1, "billed": 1}

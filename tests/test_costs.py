from __future__ import annotations

from datetime import date

from email_waterfall.costs import CostMeter


def test_each_day_gets_its_own_row():
    m = CostMeter(today=date(2026, 3, 2))
    m.log("hunter", "find_email", 0.02)
    m.set_day(date(2026, 3, 3))
    m.log("hunter", "find_email", 0.02)
    assert [r["day"] for r in m.rows()] == ["2026-03-02", "2026-03-03"]
    assert m.total(day="2026-03-03") == 0.02


def test_same_bucket_accumulates():
    m = CostMeter(today=date(2026, 3, 2))
    m.log("hunter", "find_email", 0.02)
    m.log("hunter", "find_email", 0.02)
    (row,) = m.rows()
    assert row["calls"] == 2 and round(row["cost"], 3) == 0.04


def test_stage_scope_restores_outer_stage_and_splits_rows():
    m = CostMeter(today=date(2026, 3, 2))
    with m.stage_scope("digest_send"):
        with m.stage_scope("digest_preview"):
            m.log("prospeo_anyapi", "find_email", 0.05)
        assert m.stage == "digest_send"
        m.log("prospeo_anyapi", "find_email", 0.05)
    assert m.stage == ""
    assert {r["stage"] for r in m.rows()} == {"digest_send", "digest_preview"}
    assert m.total(stage_prefix="digest_send") == 0.05


def test_miss_is_metered_free_for_free_on_miss_but_billed_for_per_call(make_wf, contact):
    wf, _, meter = make_wf(contact)  # every provider misses
    wf.enrich("x1")
    b = meter.breakdown()
    assert b["reverse_contact"] == {"calls": 1, "cost": 0.0}
    assert b["hunter"] == {"calls": 1, "cost": 0.0}
    assert b["prospeo_anyapi"]["calls"] == 1 and b["prospeo_anyapi"]["cost"] > 0


def test_outage_is_still_counted_as_an_issued_call(make_wf, contact):
    wf, _, meter = make_wf(contact, {"prospeo_anyapi": {"outage": True}})
    wf.enrich("x1")
    b = meter.breakdown(client="client-a")
    assert b["prospeo_anyapi"]["calls"] == 1 and b["prospeo_anyapi"]["cost"] > 0

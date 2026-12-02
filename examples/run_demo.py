"""End-to-end demo on synthetic fixtures. No API keys, no network."""

from __future__ import annotations

from datetime import date

from email_waterfall import CostMeter, Waterfall
from email_waterfall.fixtures import load
from email_waterfall.waterfall import ContactStore

STALE_CHECK = ("c08", "c09", "c16")
OPERATOR_RECHECK = ("c12",)
TRACE = ("c04", "c08", "c13")


def main() -> None:
    contacts, scenarios, finders, verifier, judge = load()
    store = ContactStore(contacts)
    meter = CostMeter(today=date(2026, 3, 2))
    meter.run_id = "demo-run-1"
    wf = Waterfall(store, finders, verifier, meter, judge=judge)

    print("Provider order (cheapest on a miss first):",
          " -> ".join(f.name for f in wf.finders), f"| verifier: {verifier.name}\n")

    outcomes = {}
    with meter.stage_scope("enrichment"):
        for c in store.all():
            if c.id in STALE_CHECK:
                continue
            outcomes[c.id] = wf.enrich(c.id, operator_requested=c.id in OPERATOR_RECHECK)

    meter.set_day(date(2026, 3, 3))
    with meter.stage_scope("stale_check"):
        for cid in STALE_CHECK:
            outcomes[cid] = wf.check_stale_and_fix(cid)

    print(f"{'id':<4} {'scenario':<56} {'tier':<5} {'result':<10} detail")
    print("-" * 110)
    for c in store.all():
        o = outcomes.get(c.id)
        if o is None:
            print(f"{c.id:<4} {scenarios[c.id]:<56} {c.tier:<5} {'skipped':<10} address not stale")
            continue
        tier = o.tier_before if o.tier_before == o.tier_after else f"{o.tier_before}>{o.tier_after}"
        detail = f"via {o.source}" if o.source else (o.note or "nothing written")
        print(f"{c.id:<4} {scenarios[c.id]:<56} {tier:<5} {o.status:<10} {detail}")

    for cid in TRACE:
        print(f"\nAttempt trace for {cid} ({scenarios[cid]}):")
        for line in outcomes[cid].attempts:
            print(f"  - {line}")

    print("\nA client's email to c01 bounces:")
    changes = wf.record_bounce("c01")
    print(f"  tier A -> {changes.get('tier')}, saved tier {store.get('c01').intended_tier} "
          f"for recovery")

    print("\nCost by stage and provider (fake example units):")
    for stage in ("enrichment", "stale_check"):
        for provider, v in sorted(meter.breakdown(stage_prefix=stage).items()):
            print(f"  {stage:<12} {provider:<16} calls={int(v['calls']):>2}  cost={v['cost']:.3f}")
    print(f"  total={meter.total():.3f}  (day 2026-03-02: {meter.total(day='2026-03-02'):.3f}, "
          f"day 2026-03-03: {meter.total(day='2026-03-03'):.3f})")

    verified = sum(1 for o in outcomes.values() if o and o.status == "verified")
    unreachable = sum(1 for o in outcomes.values() if o and o.tier_after == "D")
    print(f"\nDemo output: {verified} verified, {unreachable} moved to unreachable, "
          f"{len(meter.rows())} cost rows for {len(store.all())} contacts.")


if __name__ == "__main__":
    main()

# Architecture

```mermaid
flowchart TD
    A[Contact record] --> M{Mode}
    M -->|stored address at an ENDED employer| S[Stale mode: refuse the old domain]
    M -->|operator-vouched address| V{Operator asked to re-check<br/>and address no longer fits?}
    V -->|no| K0[Keep vouched address, no calls]
    V -->|yes| D
    M -->|normal| D[Resolve a domain that belongs to the CURRENT company]
    S --> D
    D --> F1[Reverse Contact<br/>free on a miss]
    F1 -->|candidate| G
    F1 -->|miss / outage| F2[Hunter<br/>free on a miss]
    F2 -->|candidate| G
    F2 -->|miss / outage| F3[Prospeo via AnyAPI<br/>billed every call]
    F3 -->|candidate| G
    G{Guards: no shortener, no free-mail,<br/>current company domain, names the person}
    G -->|rejected| NEXT[Next provider]
    G -->|passes| BV{BounceBan verifier}
    BV -->|good| W[Write address, rotate older ones,<br/>restore saved tier if unreachable]
    BV -->|bad / risky| NEXT
    F3 -->|nothing verified| R{Any outage?}
    R -->|yes| E[Status error, write nothing]
    R -->|no| FB{Fallback}
    FB -->|do not contact| E1[Tier E kept]
    FB -->|operator re-check| E2[Vouched address kept]
    FB -->|stored address on own company domain| E3[Kept as verified manual]
    FB -->|otherwise| E4[Unreachable tier D,<br/>previous tier saved]
    BOUNCE[Client's email bounced] --> E4
    METER[(Cost meter<br/>client, provider, operation, run, day, stage)]
    F1 -.-> METER
    F2 -.-> METER
    F3 -.-> METER
    BV -.-> METER
```

## Data flow

1. **Mode.** `Waterfall.check_stale_and_fix` runs `stale.stale_former_employer`. If the stored
   address's domain belongs to an ended past position (and a corporate-family check does not
   say it is the same group), the waterfall runs in stale mode: the old domain is refused even
   if a provider returns it and the verifier says it is deliverable. An operator-vouched
   address (`verified (manual)`) is skipped with no calls unless the operator asks for a
   re-check and the address no longer fits the current company.
2. **Domain.** The stored company domain is used only if it belongs to the current company and
   is not a URL shortener. Next choice: the work-email domain, under the same tests. If neither
   passes, name-keyed lookups still run on the profile URL.
3. **Providers.** `order_finders` sorts by billing model, then cost: providers that charge only
   on a hit come first, the per-call provider last. Each provider returns a candidate, a miss,
   or an outage.
4. **Guards** (`guards.candidate_rejection`) run on every candidate before any verification
   spend. A provider saying "verified" is recorded in the trace and ignored.
5. **Verifier.** Only a `good` verdict wins. `bad` and `risky` fall through to the next provider.
6. **Fallback.** An outage anywhere means "we could not ask", not "nothing exists", so nothing
   is written. Otherwise the fallback order is: do-not-contact wins; an operator re-check keeps
   the vouched address; a stored address on the company's own domain is kept; everything else
   moves to the unreachable tier with the previous tier saved in `intended_tier`.
7. **Metering.** Every request is counted when it is issued. Cost is added by billing model:
   free-on-miss providers only on a hit, per-call providers always. Rows are keyed by
   `(client, provider, operation, run, day, stage)`.

## Modules

| Module | Job |
|---|---|
| `models.py` | `Contact`, `Position`, `FinderResult`, `VerifyResult`, `Outcome`, status constants |
| `guards.py` | Domain normalising, shortener/free-mail lists, company match, name match |
| `providers.py` | `EmailFinder` / `Verifier` protocols, mock adapters, example pricing, ordering |
| `waterfall.py` | `Waterfall` orchestration, `ContactStore`, address rotation |
| `stale.py` | Stale-address detection and the corporate-family judge protocol |
| `tiers.py` | Unreachable, bounce and recovery tier changes |
| `costs.py` | SQLite cost meter with nested stage scopes |
| `fixtures.py` | Loads `data/sample/` into contacts and mock providers |

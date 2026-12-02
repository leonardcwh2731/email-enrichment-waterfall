# Architecture

```mermaid
flowchart TD
    A[Contact record] --> M{Mode}
    M -->|"stored address at an<br/>ENDED employer"| S["Stale mode: refuse<br/>the old domain"]
    M -->|"operator-vouched<br/>address"| V{"Operator asked to<br/>re-check<br/>and address no<br/>longer fits?"}
    V -->|no| K0["Keep vouched<br/>address, no calls"]
    V -->|yes| D
    M -->|normal| D["Domain of the<br/>CURRENT company:<br/>stored domain, then<br/>work-email domain,<br/>then Serper search<br/>on the company name"]
    S --> D
    D --> F1["Reverse Contact via<br/>Monid<br/>free on a miss"]
    F1 -->|candidate| G
    F1 -->|miss / outage| F2[Hunter via Monid<br/>free on a miss]
    F2 -->|candidate| G
    G{"Guards: no<br/>shortener, no<br/>free-mail,<br/>current company<br/>domain, names the<br/>person"}
    G -->|rejected| NEXT[Next provider]
    G -->|passes| BV{"BounceBan via<br/>AnyAPI, through<br/>Monid<br/>billed every call"}
    BV -->|good| W["Write address,<br/>rotate older ones,<br/>restore saved tier<br/>if unreachable"]
    BV -->|bad / risky| NEXT
    F2 -->|nothing verified| R{Any outage?}
    R -->|yes| E["Status error, write<br/>nothing"]
    R -->|no| FB{Fallback}
    FB -->|do not contact| E1[Tier E kept]
    FB -->|operator re-check| E2[Vouched address kept]
    FB -->|"stored address on<br/>own company domain"| SB{"BounceBan on the<br/>stored address"}
    SB -->|good| W
    SB -->|"risky /<br/>outage"| E3["Kept as verified<br/>manual"]
    SB -->|bad| E4
    FB -->|otherwise| E4[Unreachable tier D,<br/>previous tier saved]
    BOUNCE["Client's email<br/>bounced"] --> E4
    METER[("Call meter: issued +<br/>billed<br/>client, provider,<br/>operation, run, day,<br/>stage")]
    F1 -.-> METER
    F2 -.-> METER
    D -.-> METER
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
   is not a URL shortener. Next choice: the work-email domain, under the same tests. Last: a
   Serper (Google) search on the company name, accepted only if the result passes the same
   tests, and saved back to the record. With no domain, the LinkedIn-keyed lookups still run.
3. **Providers.** Production runs Reverse Contact then Hunter (`PRODUCTION_ORDER`).
   `order_finders` sorts by billing model, so the optional per-call finder (Prospeo via AnyAPI,
   in `OPTIONAL_FINDERS`) sorts last if passed in. Everything is reached through one gateway,
   Monid, with one key. Reverse Contact gets the LinkedIn URL, name and domain; Hunter gets
   name, domain and LinkedIn handle; the optional Prospeo adapter gets the LinkedIn URL. Inside a gateway run, a provider 404 is a miss; a 429, 5xx or missing status
   is an outage. Each provider returns a candidate, a miss,
   or an outage.
4. **Guards** (`guards.candidate_rejection`) run on every candidate before any verification
   spend. A provider saying "verified" is recorded in the trace and ignored.
5. **Verifier.** BounceBan, chosen because it resolves catch-all domains instead of accepting
   every address on them. Only a `good` verdict wins; an empty or unrecognised verdict is
   retried once, then treated as an outage. `bad` and `risky` fall through to the next provider.
6. **Fallback.** An outage anywhere means "we could not ask", not "nothing exists", so nothing
   is written. Otherwise the fallback order is: do-not-contact wins; an operator re-check keeps
   the vouched address; a stored address on the company's own domain is sent to the verifier
   (unless a finder already returned it): `good` = verified, `bad` = unreachable, inconclusive =
   kept as `verified (manual)`; everything else moves to the unreachable tier with the previous
   tier saved in `intended_tier`.
7. **Metering.** Every request is counted when it is issued. A billed call is added by billing
   model: free-on-miss tools only on a hit, per-call tools always. Prices are applied outside
   this repo; none are stored. Rows are keyed by
   `(client, provider, operation, run, day, stage)`.

## Modules

| Module | Job |
|---|---|
| `models.py` | `Contact`, `Position`, `FinderResult`, `VerifyResult`, `Outcome`, status constants |
| `guards.py` | Domain normalising, shortener/free-mail lists, company match, name match |
| `providers.py` | `EmailFinder` / `Verifier` / `DomainLookup` protocols, mocks (the default), billing models, ordering |
| `adapters/monid.py` | Monid gateway: one key, start a run, poll to completion, read the provider status |
| `adapters/reverse_contact.py`, `hunter.py`, `prospeo_anyapi.py`, `bounceban.py` | Real request shapes for each tool, through Monid |
| `adapters/serper.py` | Company-domain bootstrap via the Serper Google search API |
| `waterfall.py` | `Waterfall` orchestration, `ContactStore`, address rotation |
| `stale.py` | Stale-address detection and the corporate-family judge protocol |
| `tiers.py` | Unreachable, bounce and recovery tier changes |
| `costs.py` | SQLite call meter (issued and billed) with nested stage scopes |
| `fixtures.py` | Loads `data/sample/` into contacts and mock providers |

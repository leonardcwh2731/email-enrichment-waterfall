# Email Enrichment Waterfall: a current, deliverable work address for every contact, or an honest "unreachable"

> Part of Relationship Digest, a system I built and run in production for B2B creative agencies. See the [hub repo](https://github.com/leonardcwh2731/relationship-digest).

## The problem

Contact data goes stale as people change jobs. Email-finding providers each cover a different
slice of people and bill differently: some charge only when they find an address, others charge
for every request. Ask them in the wrong order and you pay for answers you could have had free.
Worse, a provider can return a guessed address, or a "verified" one that belongs to the person's
former employer, and an agency that emails it looks careless. Contacts nobody can reach need an
honest label, not a guess.

## What this does

- **Asks providers in cost order:** free-on-a-miss providers first, the per-call provider last
  (Reverse Contact, then Hunter, then Prospeo via AnyAPI).
- **Checks every candidate** with shared guards (names the person, belongs to the current
  company, no free-mail, no URL shorteners, no role mailboxes), then an independent
  deliverability verifier (BounceBan). The first deliverable address wins.
- **Detects stale addresses** at an employer the person has left, and re-runs the waterfall
  refusing the old domain.
- **Labels failures honestly:** unreachable contacts move to tier D with their previous tier
  saved for recovery; a bounced send does the same; an outage changes nothing.
- **Meters every call** per client, day and stage, counted when issued, and records a
  step-by-step attempt trace on each result.

## How it works

```mermaid
flowchart LR
    C[Contact] --> M{Stale address?}
    M -->|yes: refuse old domain| D
    M -->|no| D[Domain of CURRENT company]
    D --> P1[Reverse Contact<br/>free on miss] --> P2[Hunter<br/>free on miss] --> P3[Prospeo via AnyAPI<br/>billed per call]
    P1 & P2 & P3 -->|candidate| G{Guards}
    G -->|pass| V{BounceBan}
    V -->|good| OK[Write address,<br/>rotate older ones]
    V -->|bad / risky| NEXT[next provider]
    P3 -->|nothing verified| F{Fallback}
    F --> E[outage: write nothing]
    F --> K[vouched / own-domain: keep]
    F --> U[tier D, previous tier saved]
```

1. **Mode.** If the stored address sits on the domain of an ended job, run in stale mode and
   refuse that domain, even if it is still deliverable.
2. **Domain.** Use a company domain only if it belongs to the current company. A two-letter
   domain counts only if it is the company's initials.
3. **Providers.** Sorted by billing model, then cost. Each returns a candidate, a miss or an
   outage.
4. **Guards, then verifier.** A provider saying "verified" is logged and ignored. Only the
   verifier's "good" wins.
5. **Fallback.** Do-not-contact wins; an operator-vouched address or an address on the
   person's own company domain is kept; everything else goes to tier D with its previous tier
   saved, and a later verified address restores it.

More detail: [docs/architecture.md](docs/architecture.md).

## Results in production

This runs for every contact during onboarding, nightly for contacts whose job changed, before
each digest send, and from an "Enrich email" button inside the CRM. In practice the
free-on-a-miss providers answer most contacts, so the per-call provider mostly runs for the hard
cases. The stale-address check and the company-domain guard exist because both failures were
seen in production: a provider-verified address at a former employer, and a stored company
domain left over from a previous job. No production figures are published here.

## Run it in 2 minutes

```bash
pip install -e . && python examples/run_demo.py
```

Sample output (synthetic data, fake example costs):

```
Provider order (cheapest on a miss first): reverse_contact -> hunter -> prospeo_anyapi | verifier: bounceban

id   scenario                                                 tier  result     detail
--------------------------------------------------------------------------------------------------------------
c01  first provider hits                                      A     verified   via reverse_contact
c02  second provider hits                                     B     verified   via hunter
c03  only the per-call provider hits                          B     verified   via prospeo_anyapi
c04  provider returns a former employer's address as verified A     verified   via hunter
c05  role mailbox rejected                                    B     verified   via hunter
c06  stored company domain is a URL shortener                 B     verified   via reverse_contact
c07  two-letter domain backed by initials                     A     verified   via reverse_contact
c08  stale address, new one found                             B     verified   via hunter
c09  stale address, nothing current found                     B>D   not_found  unreachable, saved tier B
c10  every provider misses                                    A>D   not_found  unreachable, saved tier A
c11  nothing new, stored address on own company domain        C     not_found  kept: stored address is on own company domain
c12  operator-vouched address re-checked, nothing better      B     verified   no newer address; operator-vouched one kept
c13  a provider is down                                       B     error      nothing written
c14  do-not-contact contact, nothing found                    E     not_found  do-not-contact wins over unreachable
c15  free-mail address rejected                               B     verified   via hunter
c16  former-employer domain, but same corporate group         B     skipped    address not stale
c17  unreachable contact recovered                            D>C   verified   via reverse_contact

Attempt trace for c04 (provider returns a former employer's address as verified):
  - reverse_contact=rejected:not_current_company(alisha.bradford@northwindmedia.example, provider said verified)
  - hunter=found(alisha.bradford@bluepeakfoods.example); bounceban=good

Attempt trace for c08 (stale address, new one found):
  - stale_mode(old=wk.example, left=Whitfield & Kerr)
  - no_domain(name-keyed steps rely on the profile URL)
  - reverse_contact=rejected:stale_domain_refused(bradley.george@wk.example, provider said verified)
  - hunter=found(bradley.george@hollisgroup.example); bounceban=good

Attempt trace for c13 (a provider is down):
  - reverse_contact=miss
  - hunter=outage(http_503)
  - prospeo_anyapi=miss
  - outage_nothing_written

A client's email to c01 bounces:
  tier A -> D, saved tier A for recovery

Cost by stage and provider (fake example units):
  enrichment   bounceban        calls= 9  cost=0.045
  enrichment   hunter           calls=10  cost=0.080
  enrichment   prospeo_anyapi   calls= 6  cost=0.300
  enrichment   reverse_contact  calls=14  cost=0.070
  stale_check  bounceban        calls= 1  cost=0.005
  stale_check  hunter           calls= 2  cost=0.020
  stale_check  prospeo_anyapi   calls= 1  cost=0.050
  stale_check  reverse_contact  calls= 2  cost=0.020
  total=0.590  (day 2026-03-02: 0.495, day 2026-03-03: 0.095)

Demo output: 11 verified, 2 moved to unreachable, 12 cost rows for 17 contacts.
```

Regenerate the fixtures with `python scripts/make_sample_data.py` and run the tests with
`pytest -q`.

## Design decisions

- **Order by what a miss costs, not by hit rate.** Free-on-miss providers go first, so a
  contact they can answer never reaches the per-call one. Costs some latency per contact.
  ([decision 1](docs/decisions.md#1-order-providers-by-what-a-miss-costs-not-by-hit-rate))
- **Never trust a provider's "verified"; short domains need evidence.** One verifier call per
  candidate, and a real short domain that is not the company's initials is rejected. A wrong
  "unreachable" can be recovered; an email to a former employer cannot be unsent.
  ([decisions 2-3](docs/decisions.md#2-never-trust-a-providers-own-verified))
- **An outage is not a miss, and unreachable is reversible.** Failures write nothing; a
  demotion saves the previous tier. A contact can stay on an old address one run longer.
  ([decisions 4-5](docs/decisions.md#4-an-outage-is-not-a-miss))

## What I'd do next

- Add a company-domain lookup step (search the company name) for contacts with no usable
  domain, so name-keyed providers have something to work with.
- Learn the provider order per segment from the cost log, instead of a fixed billing-model sort.
- Re-check kept own-domain addresses on a schedule with the verifier, rather than waiting for a
  bounce.

## Stack

Python 3.9+, standard library only (`sqlite3` for the cost log). Provider interfaces for Reverse
Contact, Hunter, Prospeo via AnyAPI and BounceBan, with mock adapters for the demo and tests.
pytest, ruff, Faker for synthetic data.

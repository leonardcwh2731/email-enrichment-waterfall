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

- **Asks providers in billing order:** Reverse Contact, then Hunter, both charged only when they
  find an address, all through one Monid gateway key. A third, per-call finder (Prospeo via
  AnyAPI) is available as an optional adapter but is not in the production order: it rescued
  no contact the first two had missed.
- **Checks every candidate** with shared guards (names the person, sits on the current
  company's domain, no URL shorteners, no role mailboxes; a personal webmail address fails
  the company-domain test like any other unrelated domain), then an independent
  deliverability verifier (BounceBan). The first deliverable address wins.
- **Detects stale addresses** at an employer the person has left, and re-runs the waterfall
  refusing the old domain.
- **Labels failures honestly:** unreachable contacts move to tier D with their previous tier
  saved, and only a separate recover step gives it back once a deliverable address turns up;
  a stored address the verifier says bounces does the same, even on the person's own company
  domain; a bounced send does the same; an outage changes nothing.
- **Meters calls** per client, day and stage, and records a step-by-step attempt trace on
  each result. In production the Monid tools are counted when a run is billed and the
  Serper search when it is sent; the demo counts both issued and billed calls.

## How it works

```mermaid
%%{init: {"htmlLabels": false, "flowchart": {"htmlLabels": false}}}%%
flowchart LR
    C["A contact"] --> M{"Address at<br/>an old job?"}
    M -->|"yes"| S["Refuse the<br/>old domain"] --> D
    M -->|"no"| D["Find company<br/>domain<br/>(Serper)"]
    D --> P1["Ask Reverse<br/>Contact<br/>(pay on hit)"] --> P2["Ask Hunter<br/>(pay on hit)"]
    P1 & P2 -->|"found one"| G{"Passes the<br/>checks?"}
    G -->|"yes"| V{"Delivers?<br/>(BounceBan)"}
    G -->|"no"| NEXT["Try next<br/>provider"]
    V -->|"yes"| OK["Save the<br/>address"]
    V -->|"no"| NEXT
    P2 -->|"nothing<br/>found"| F{"Any tool<br/>down?"}
    F -->|"yes"| E["Change<br/>nothing"]
    F -->|"no"| SV{"Old address<br/>on own<br/>domain?"}
    SV -->|"yes"| SB{"Old address<br/>delivers?<br/>(BounceBan)"}
    SB -->|"yes"| OK
    SB -->|"unsure"| K["Keep it"]
    SB -->|"no"| U["Mark<br/>unreachable"]
    SV -->|"no"| U
    U -.->|"later"| RC["Recover<br/>step"]
    RC -->|"good<br/>address"| RT["Saved tier<br/>restored"]
```

1. **Address at an old job?** If the stored address sits on the domain of an employer the
   person has left, refuse that domain for this run, even if it still delivers.
2. **Find company domain.** Use the stored company domain if it matches the company name,
   else the domain of the work email, else a Serper (Google) search on the company name.
3. **Ask the providers.** Reverse Contact, then Hunter. Both charge only when they find an
   address, so the order is set by billing model. All tools are reached through the Monid
   gateway with one key. Each one finds an address, finds nothing, or is down.
4. **Passes the checks? Delivers?** A provider saying "verified" is noted and ignored. The
   address must pass the shared checks (a found address on a two-letter domain counts only
   if the label is the company's initials), then BounceBan must say it delivers. BounceBan was
   chosen because it can tell real addresses apart on catch-all domains. An empty answer is
   retried once before it counts as the tool being down. If not, try the next provider.
5. **Any tool down?** If a tool could not be reached, nothing is changed and the result is an
   error, never a demotion. Otherwise: a do-not-contact contact stays do-not-contact; an
   address the team vouched for is kept; an address already on the person's own company
   domain is checked by BounceBan (delivers = saved, fails = unreachable, unsure = kept);
   everyone else is marked unreachable (tier D) with their previous tier saved. The waterfall
   never restores that tier itself, even if it finds a good address on a later run.
6. **Recover step.** A separate step, run on purpose for tier D contacts (an operator's
   Recover button or the tier D re-check), runs the waterfall again and, only if a deliverable
   address is found, restores the saved tier. In the demo this is `Waterfall.recover`.

More detail: [docs/architecture.md](docs/architecture.md).

## Results in production

This runs for every contact during onboarding, during the LinkedIn signal refresh for
contacts whose job changed or whose stored address belongs to a former employer, before each
digest send, and from an "Enrich email" button in the dashboard and inside the CRM. In practice the first
provider answers most contacts; the per-call finder was dropped after it rescued none of the
contacts the free-on-a-miss providers had missed. The stale-address check and the company-domain guard exist because both failures were
seen in production: a provider-verified address at a former employer, and a stored company
domain left over from a previous job. No production figures are published here.

## Run it in 2 minutes

```bash
pip install -e . && python examples/run_demo.py
```

Sample output (synthetic data, mock adapters; no prices, only issued and billed call counts):

```
Mock adapters (no keys, no network). Order: free on a miss first, per-call last:
  reverse_contact [free_on_miss] -> hunter [free_on_miss] | verifier: bounceban [per_call] | domain bootstrap: serper

id   scenario                                                 tier  result     detail
--------------------------------------------------------------------------------------------------------------
c01  first provider hits                                      A     verified   via reverse_contact
c02  second provider hits                                     B     verified   via hunter
c03  domain via Serper; Hunter hits on it                     B     verified   via hunter
c04  provider returns a former employer's address as verified A     verified   via hunter
c05  role mailbox rejected                                    B     verified   via hunter
c06  stored company domain is a URL shortener                 B     verified   via reverse_contact
c07  two-letter domain backed by initials                     A     verified   via reverse_contact
c08  stale address, new one found                             B     verified   via hunter
c09  stale address, nothing current found                     B>D   not_found  unreachable, saved tier B
c10  every provider misses                                    A>D   not_found  unreachable, saved tier A
c11  nothing new, stored own-domain address inconclusive      C     not_found  kept: stored address is on own company domain (verifier inconclusive)
c12  operator-vouched address re-checked, nothing better      B     verified   no newer address; operator-vouched one kept
c13  a provider is down                                       B     error      nothing written
c14  do-not-contact contact, nothing found                    E     not_found  do-not-contact wins over unreachable
c15  free-mail address rejected                               B     verified   via hunter
c16  former-employer domain, but same corporate group         B     skipped    address not stale
c17  unreachable contact recovered                            D>C   verified   via reverse_contact
c18  nothing new, stored own-domain address bounces           B>D   not_found  unreachable, saved tier B

Attempt trace for c04 (provider returns a former employer's address as verified):
  - reverse_contact=rejected:not_current_company(alisha.bradford@northwindmedia.example, provider said verified)
  - hunter=found(alisha.bradford@bluepeakfoods.example); bounceban=good

Attempt trace for c08 (stale address, new one found):
  - stale_mode(old=wk.example, left=Whitfield & Kerr)
  - domain_from_serper(hollisgroup.example)
  - reverse_contact=rejected:stale_domain_refused(bradley.george@wk.example, provider said verified)
  - hunter=found(bradley.george@hollisgroup.example); bounceban=good

Attempt trace for c13 (a provider is down):
  - reverse_contact=miss
  - hunter=outage(http_503)
  - outage_nothing_written

Recover step (separate from the waterfall) for unreachable contacts:
  c17: tier D -> C, saved tier restored
    - reverse_contact=found(jeremy.hernandez@northwindmedia.example); bounceban=good
    - recovered_saved_tier(C)

A client's email to c01 bounces:
  tier A -> D, saved tier A for recovery

Calls by stage and tool (issued / billed under each tool's billing model):
  enrichment   bounceban        issued=10  billed=10
  enrichment   hunter           issued=11  billed= 5
  enrichment   reverse_contact  issued=14  billed= 6
  enrichment   serper           issued= 3  billed= 3
  stale_check  bounceban        issued= 1  billed= 1
  stale_check  hunter           issued= 2  billed= 1
  stale_check  reverse_contact  issued= 2  billed= 2
  stale_check  serper           issued= 2  billed= 2
  recovery     bounceban        issued= 1  billed= 1
  recovery     reverse_contact  issued= 1  billed= 1
  billed calls: day 2026-03-02 = 24, day 2026-03-03 = 8

Demo output: 11 verified, 3 moved to unreachable, 13 meter rows for 18 contacts.
```

### Where the demo simplifies production

- **Domain choice:** the demo applies the two-letter initials rule when choosing the company
  domain as well. Production applies it only to addresses a provider found.
- **Stale check:** the demo uses a fixture list of corporate groups. Production also looks up
  who owns the address's domain and asks an LLM judge, with that evidence, whether the two
  companies are one group.
- **Metering:** see "Meters calls" above.

Regenerate the fixtures with `python scripts/make_sample_data.py` and run the tests with
`pytest -q`.

## Design decisions

- **Order by what a miss costs, not by hit rate.** Free-on-miss tools go first; a per-call
  finder, if switched on, always sorts last. Adds some latency per contact.
  ([decision 1](docs/decisions.md#1-order-providers-by-what-a-miss-costs-not-by-hit-rate))
- **Never trust a provider's "verified"; short domains need evidence.** One verifier call per
  candidate, and a real short domain that is not the company's initials is rejected. A wrong
  "unreachable" can be recovered; an email to a former employer cannot be unsent.
  ([decisions 2-3](docs/decisions.md#2-never-trust-a-providers-own-verified))
- **An outage is not a miss, and unreachable is reversible.** Failures write nothing; a
  demotion saves the previous tier. A contact can stay on an old address one run longer.
  ([decisions 4-5](docs/decisions.md#4-an-outage-is-not-a-miss))

## What I'd do next

- Check whether the Serper bootstrap result is really the company's site (not a reseller or
  a namesake) before trusting it for name-plus-domain lookups.
- Learn the provider order per segment from the call log, instead of a fixed billing-model sort.
- Re-check kept own-domain addresses on a schedule with the verifier, rather than waiting for a
  bounce.

## Stack

Python 3.9+, standard library only (`sqlite3` for the call log, `urllib` for the real adapters).
Monid gateway in front of Reverse Contact, Hunter and BounceBan (Prospeo via AnyAPI as an optional adapter); Serper for
the company-domain bootstrap. Mock adapters are the default for the demo and tests. pytest,
ruff, Faker for synthetic data.

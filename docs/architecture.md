# Architecture

```mermaid
%%{init: {"htmlLabels": false, "flowchart": {"htmlLabels": false}}}%%
flowchart TD
    A["A contact"] --> M{"Address at<br/>an old job?"}
    M -->|"yes"| S["Refuse the<br/>old domain"]
    M -->|"no"| V{"Vouched for,<br/>no re-check<br/>needed?"}
    V -->|"yes"| K0["Keep it,<br/>no lookups"]
    V -->|"no"| D
    S --> D["Find company<br/>domain<br/>(Serper)"]
    D --> F1["Ask Reverse<br/>Contact<br/>(pay on hit)"]
    F1 -->|"no match"| F2["Ask Hunter<br/>(pay on hit)"]
    F1 & F2 -->|"found one"| G{"Passes the<br/>checks?"}
    G -->|"no"| NEXT["Try next<br/>provider"]
    G -->|"yes"| BV{"Delivers?<br/>(BounceBan)"}
    BV -->|"yes"| W["Save the<br/>address"]
    BV -->|"no"| NEXT
    F2 -->|"nothing<br/>found"| R{"Any tool<br/>down?"}
    R -->|"yes"| E["Change<br/>nothing"]
    R -->|"no"| FB["Choose the<br/>fallback"]
    FB -->|"do not<br/>contact"| E1["Stays do<br/>not contact"]
    FB -->|"vouched"| E2["Keep stored<br/>address"]
    FB -->|"own domain"| SB{"Old address<br/>delivers?<br/>(BounceBan)"}
    SB -->|"yes"| W
    SB -->|"unsure"| E2
    SB -->|"no"| E4
    FB -->|"otherwise"| E4["Unreachable,<br/>old tier<br/>saved"]
    BOUNCE["Client's<br/>email<br/>bounced"] --> E4
    E4 -.->|"later"| RC["Recover<br/>step"]
    RC -->|"good<br/>address"| RT["Saved tier<br/>restored"]
    METER[("Count every<br/>call per<br/>client, day")]
    D -.-> METER
    F1 -.-> METER
    F2 -.-> METER
    BV -.-> METER
```

## Data flow

1. **Address at an old job?** If the stored address's domain belongs to a job that has ended
   (and a check of who owns the domain, plus a judge on corporate groups, does not say it is
   the same company), this run refuses
   that domain, even if a provider returns it and the checker says it delivers.
   **Vouched for, no re-check needed?** An address the team vouched for by hand is kept with
   no lookups, unless the team asks for a re-check and the address no longer fits the
   current company.
2. **Find company domain.** The stored company domain is used only if it belongs to the
   current company and is not a link shortener. Next choice: the work-email domain, under the
   same tests. Last: a Serper (Google) search on the company name, accepted only if the result
   passes the same tests, and saved back to the record. With no domain, the lookups keyed on
   the LinkedIn profile still run.
3. **Ask the providers.** Production asks Reverse Contact, then Hunter. Both charge only when
   they find something; an optional paid-per-call finder (Prospeo via AnyAPI) is kept as an
   adapter and would sort last if switched on. Every tool is reached through one gateway,
   Monid, with one key. Reverse Contact gets the LinkedIn profile, name and domain; Hunter
   gets name, domain and LinkedIn handle. "Not found" is a miss; a rate limit, a server error
   or no answer counts as the tool being down.
4. **Passes the checks?** Every candidate is checked before any money is spent on checking it
   delivers: no link shorteners, on the current company's domain (a two-letter label must be
   the company's initials), and it names the person, never a role mailbox. There is no
   separate free-mail check: a personal webmail address fails the company-domain test like
   any other unrelated domain. A provider saying "verified" is noted and ignored.
5. **Delivers? (BounceBan)** BounceBan was chosen because it can tell real addresses apart on
   catch-all domains instead of accepting every address on them. Only a clear "good" wins and
   is saved and an older address moves down the list. The waterfall never gives back a saved
   tier, even for a contact already in tier D. An answer it cannot read is retried once, then counts as the tool being
   down. "Bad" and "risky" move on to the next provider.
6. **Any tool down?** A tool being down means "we could not ask", not "nothing exists", so
   nothing is changed. **Choose the fallback.** Otherwise, in order: a do-not-contact contact
   stays do-not-contact; a vouched address being re-checked is kept; a stored address on the
   person's own company domain is sent to BounceBan (delivers = saved, fails = unreachable,
   unsure = kept); everyone else is marked unreachable with the previous tier saved. A
   client's email that bounces also marks the contact unreachable.
7. **Recover step.** Separate from the waterfall and run on purpose for tier D contacts (in
   production an operator's Recover button or the tier D re-check; in the demo
   `Waterfall.recover`). It runs the waterfall again; only if a deliverable address is found
   does it restore the saved tier. With no saved tier the address is saved and the tier is
   left for the next tiering pass. A contact outside tier D is skipped with no calls.
8. **Count every call.** Production counts each Monid run when it is billed (free-on-a-miss
   tools only when they find something, paid-per-call tools always) and the Serper search
   when it is sent. The demo records both: every request when it is sent, and the billed
   count by billing model. Prices are applied outside this repo; none are stored. Counts are kept per client,
   provider, task, run, day and stage.

## Modules

| Module | Job |
|---|---|
| `models.py` | `Contact`, `Position`, `FinderResult`, `VerifyResult`, `Outcome`, status constants |
| `guards.py` | Domain normalising, shortener list, company match, name match (the free-mail list is used only for addresses already on the record) |
| `providers.py` | `EmailFinder` / `Verifier` / `DomainLookup` protocols, mocks (the default), billing models, ordering |
| `adapters/monid.py` | Monid gateway: one key, start a run, poll to completion, read the provider status |
| `adapters/reverse_contact.py`, `hunter.py`, `prospeo_anyapi.py`, `bounceban.py` | Real request shapes for each tool, through Monid |
| `adapters/serper.py` | Company-domain bootstrap via the Serper Google search API |
| `waterfall.py` | `Waterfall` orchestration, the separate `recover` step, `ContactStore`, address rotation |
| `stale.py` | Stale-address detection and the corporate-family judge protocol |
| `tiers.py` | Unreachable, bounce and recovery tier changes |
| `costs.py` | SQLite call meter (issued and billed) with nested stage scopes |
| `fixtures.py` | Loads `data/sample/` into contacts and mock providers |

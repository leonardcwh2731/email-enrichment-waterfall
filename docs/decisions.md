# Design decisions

## 1. Order providers by what a miss costs, not by hit rate

Providers bill differently. Some charge only when they return an address; others charge every
request. Asking the free-on-miss providers first means a contact they can answer never reaches
a per-call provider, and a contact they cannot answer costs nothing extra. Production now runs
only the two free-on-miss finders (see decision 8). The order is
computed from each provider's declared billing model, so adding a provider means declaring how
it bills, not hand-editing a list.

**Trade-off:** a slower or lower-coverage free provider can run before a better paid one. That
adds latency per contact. For a nightly batch, latency is cheaper than spend.

## 2. Never trust a provider's own "verified"

Every candidate goes through the same guards and then one independent verifier, whatever its
source claims. In production one provider marked an address at the person's previous employer
as verified. An old employer's mailbox can still accept mail, so deliverability alone cannot be
trusted to catch it. The company-domain guard does.

**Trade-off:** one verifier call per candidate. The guards run first, so obviously wrong
candidates (shortener, role mailbox, wrong company) are rejected before any verification
spend. A personal webmail address is caught by the wrong-company test; there is no separate
free-mail rule to keep in step with it.

## 3. Short domains need positive evidence

A domain label under three characters says almost nothing on its own. Passing every short
label would let a two-letter former-employer domain through for anyone. Rejecting every short
label would drop real initials domains. The rule: a short label must be the company's
initials (`wk` for "Whitfield & Kerr"). Longer labels may also be an in-order abbreviation of
one company word.

**Trade-off:** a real short domain that is not the initials (a brand nickname) is rejected and
the contact falls through to the next provider or the unreachable tier. A false "unreachable"
can be recovered; an email sent to a former employer cannot be unsent.

## 4. An outage is not a miss

If any provider or the verifier could not be asked, the run returns `error` and writes nothing.
Treating an outage as "no address exists" would push reachable contacts into the unreachable
tier every time a vendor had a bad hour.

**Trade-off:** a contact can stay on an old address until the next run. That is the safer
failure.

## 5. Unreachable is a label you can undo

Total failure moves a contact to tier D, but the previous tier is saved in `intended_tier` and
never overwritten by a second demotion. The waterfall itself never restores it: a separate
recover step, run on purpose for tier D contacts, does that once a verified address turns up.
Keeping the two apart means a routine run cannot quietly move a contact back into the
selection pool; putting someone back is always a deliberate action. "Do not contact"
always wins over unreachable. An operator-vouched address is kept on re-check. A stored
address on the person's own company domain is no longer kept on faith: "we could not find a
new address" is not evidence the one we hold is wrong, but it is not evidence it works either,
so it goes to the verifier. "good" counts as verified, "bad" means unreachable, and only an
inconclusive verdict keeps it as vouched.

**Trade-off:** one extra verifier call for each contact that ends on an own-domain address.
That is cheaper than discovering the bounce on a client's real send, which is how the old
"keep it" rule corrected itself.

## 6. Meter on issue, keyed down to the day and stage

The demo meter counts a call when it is issued, before the response, so a request that errors
is still on the books, and separately counts the calls each tool's billing model would charge.
Production follows the issue rule for most tools, but counts the Monid finders and verifier
only when a run is billed, because the finders charge nothing on a miss. Rows are keyed by client, provider, operation, run, day and stage. A
preview and a real send are different stages, so "what did delivery cost" stays answerable.

**Trade-off:** more rows than a single running total. SQLite or Postgres handles that easily,
and windowed reports become one `WHERE` clause.

## 7. One gateway for four tools

Reverse Contact, Hunter and BounceBan (and the optional Prospeo-via-AnyAPI adapter) are all called through Monid. One
key, one request shape, one place to handle polling and errors. The gateway passes the
provider's own HTTP status through, so the adapters read it instead of raising: a 404 is a
normal "no match", not an error.

**Trade-off:** the gateway is a single point of failure. That is why an outage writes nothing
(decision 4): when the gateway is down, every contact stays exactly as it was.

## 8. Keep a provider only while it earns its place

The per-call finder was dropped after a live test on real contacts: it rescued no contact the
two free-on-a-miss finders had missed, and on contacts nobody had data for it was the only step
that cost anything. Its adapter stays in the repo so it can be re-tested without rewriting the
request and response handling.

**Trade-off:** a hard contact that only the dropped finder knows is lost. The test found none,
and the optional adapter means the decision is cheap to revisit.

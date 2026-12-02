# Changelog

Production lessons behind this design, anonymised. Dates are when the change shipped in the
private system.

## 2026-08-19: Cost log keyed by day and stage
A cost-logging bug left the day out of the writer's lookup, so every call updated the first
row ever written for that client and provider. Every windowed report (per day, per run) was
wrong. Rows are now keyed by (client, provider, operation, run, day, stage), and the stage
separates a preview's spend from a real send's.

## 2026-08-26: Keep an address on the person's own company domain
Contacts whose stored address sat on their current employer's domain were being moved to
unreachable just because no provider returned a new address. Those addresses are reachable.
They are now kept and marked as vouched rather than provider-verified.

## 2026-10-12: Stored company domains must match the current company
A contact's stored company domain was sometimes left over from a previous job, so a
name-plus-domain lookup found and verified an address at the old employer. The stored domain
is now dropped when it does not belong to the current company name, and a candidate's domain
is checked the same way.

## 2026-10-16: An operator-vouched address is re-checked only on request
An operator-confirmed address used to be skipped forever. If the operator asks for a re-check
and the address no longer fits the current company, the waterfall now runs. If nothing new is
found, the vouched address stays.

## 2026-10-17: Stale-address detection
Some contacts had a provider-verified address at an employer they had left. A stale check now
compares the address domain with ended past positions and re-runs the waterfall in stale mode,
refusing the old domain. A former-employer match is treated as evidence, not a verdict, because
renames and moves within one corporate group keep working addresses.

## 2026-10-27: Found addresses must name the person
A provider returned an address for a different person at the right company. Every candidate
now has to contain a name token, the person's initials or a known nickname. Role mailboxes
never qualify. Two-letter domains now need to be the company's initials.

## 2026-11-02: A bounced send moves the contact to unreachable
When a client's outreach bounces, the contact moves to the unreachable tier with the previous
tier saved, so it drops out of the selection pool until a new address is found.

## 2026-12-02: Provider swap, independent verifier
The waterfall moved to Reverse Contact, then Hunter, then Prospeo via AnyAPI, ordered by what
a miss costs. Every candidate is now checked by one independent deliverability verifier,
BounceBan, after a provider was seen marking a former employer's address as verified. A
provider or verifier outage now writes nothing instead of demoting the contact.

# ensemble-orchestration

Patterns studied 27 Dec 2026 from a public listicle of agent-ensemble
repositories (@0xMovez, 26 Dec 2026; research note
x-leads-2026-12-27-0xmovez). The list's claims — savings figures,
ensemble sizes, even repo existence and licences — are unverified
author hype; nothing was fetched, installed or copied, and this pack
is own-written. The hard conflict is named up front: that stack runs
on paid, keyed models, and Lille's brain is keyless. Patterns
transfer; dependencies do not. Any repo ever adopted from such a list
passes the normal audit first (skill-safety: licence read in the repo
itself, code read, permissions checked, one at a time, held-out test)
— a listicle is a lead, never an approval.

This pack governs how several seats work one task together. It does
not restate its neighbours: plan annotation and loop budgets are
harness-discipline, evidence standards are verification-proof, tree
isolation is worktree-discipline, code-specific factory gates are
software-factory, graph state and layered memory are
agent-architecture-patterns, the error ledger is ops-checking. Where
they overlap, the neighbour's rule stands and this pack adds only the
ensemble layer.

## 1. Skills on demand (progressive disclosure)

Context is a budget, spent like steps. Three disclosure levels:
the catalogue (pack names and triggers — always cheap, always
available), the pack body (loaded only when a trigger matches the
task in hand), and a pack's deep references (opened only when the
loaded body names a need the current step actually has). The loader
already enforces the shape — trigger-matched selection, best match
first, a small cap on packs per task; the discipline is to respect
it: never paste whole packs into a brief "just in case", never load
a sibling pack because it is adjacent, and write triggers narrowly
so a pack earns its slot instead of crowding out the one the task
needs. A worker seat receives the packs its own slice needs, not
the orchestrator's full set. If a seat finishes without using a
loaded pack, that is pruning evidence (section 4), recorded, not
shrugged off.

## 2. Orchestrator and worker seats

One lead seat owns the outcome; worker seats own slices. The lead
decomposes the task into slices that are independently checkable,
writes each worker a brief that stands alone — goal, inputs, exact
boundaries (files, surfaces, spend: none unless named), acceptance
criteria, and what proof to return — and keeps the seat ledger:
who holds what, state, budget allocated, proof received. Workers
report to the lead, not sideways into each other's slices; a worker
that discovers work outside its slice reports it up instead of
expanding silently. Parallel seats only where slices genuinely do
not touch: shared files, shared accounts and shared rate limits are
serial resources however parallel the thinking is (worktree-
discipline governs the file case). The lead integrates and answers
for the whole; "a worker said so" is never the final report — the
lead reads the proof itself. Small tasks stay single-seat: an
ensemble for work one seat finishes in a few steps is ceremony
wearing a costume.

## 3. Second-model done-verification

The builder does not grade its own finish. Before anything ships,
merges, sends or is reported done, a checker seat that did not
build it verifies against the acceptance criteria as written —
fresh context, the artefact and the criteria, not the builder's
narration of either. Where routes allow, the checker runs a
different model or route family than the builder, so shared blind
spots do not rubber-stamp themselves; keyless routes make this a
preference, not a guarantee — when only the same route is
available, the check still runs fresh-context and is labelled the
weaker form, plainly, in the report. The verdict is one of three:
done with proof named, not done with the failing criterion named,
or cannot verify with the missing evidence named. No proof, no
ship: a finish claim whose artefact, test output or live read the
checker cannot inspect is not done, whatever the builder believes.
Deterministic checks outrank model judgement wherever they exist —
files exist, tests pass, hashes match, the live surface answers —
and the checker seat runs those first, spending model judgement
only on what determinism cannot settle. This is verification-proof
applied between seats; its evidence standards govern.

## 4. Subagent pruning

Every seat must earn its keep. Before spawning, the necessity test:
what does this seat produce that the lead, or an existing seat,
cannot produce inside its own budget — parallelism that shortens
wall time, a fresh context that catches what the author cannot
see, a capability or surface the lead lacks? A seat with no named
answer is not spawned. After the run, the ledger is read honestly:
seats that returned nothing the lead used, duplicated another
seat's findings, or spent budget re-deriving what the brief already
said are pruned from the shape for that task class, and the lesson
is recorded (self-improvement-loop) so the next run starts leaner.
Pruning is not failure and not punishment; the default shape is the
smallest ensemble that covers the work, grown only by evidence.
Watch the quiet costs: each extra seat multiplies route calls,
cooldown exposure and integration reading — on keyless routes with
shared rate limits, an oversized ensemble can starve itself.

## 5. Sandbox limits per seat

Each seat runs inside named limits, enforced mechanically where the
harness can, never by politeness. Files: a seat touches only its
slice's paths — its own task directory or worktree — and reads
outside that boundary are named in the brief, writes outside it do
not happen. Network: only the hosts the slice needs, official
routes first, rate limits respected; executed code runs with no
network and a scrubbed environment unless the brief names otherwise
and the sandbox reports what isolation actually held. Tools: the
seat's allowlist is its brief's tool list; money and identity
actions are never inside a worker's allowlist — they stay with the
lead and still need their own explicit approval on the exact call
(harness-discipline). Time, steps and output size are capped per
seat from the task budget, and a seat that hits a cap stops and
reports state — partial work labelled partial, never dressed as
complete. Limits are stated in the brief before the seat starts,
so a refusal at the boundary is the system working, not a surprise
to route around.

## 6. Cost accounting

Count what the ensemble actually spends, per seat and per task, in
the units keyless operation really pays: route calls by route,
tokens where the route reports them (labelled unreported where it
does not — never estimated into existence), cooldowns burned and
waited out, wall time, data bytes, and steps. The ledger entry is
written as the work runs, not reconstructed from memory after.
Accounting has three uses, in order: stop decisions while there is
still budget to protect (a seat burning calls without proof
progress is paused, re-briefed or pruned mid-run, not mourned
after); shape decisions for the next run of the task class
(section 4 reads this ledger); and honest reporting — the final
report names what the run cost in these units alongside what it
produced. Dollars appear only where a route genuinely charges the
user's own key, and then as a labelled line, never as the headline
metric and never as invented savings. A run that cannot say what
it spent cannot claim it was efficient.

## 7. Escalation: agents investigate, humans ship

Some steps are the human's alone: identity proofs, signing,
payment approval, live-camera checks, decisions only the owner can
make. The ensemble's job at such a wall is to arrive prepared, not
to push through it or to stop empty-handed. The investigating
seats do every doable part first — reproduce, localise, prepare
the exact artefact, draft the exact words — then escalate one
packet: what was found with evidence, what remains, the single
human step stated as one action doable from the human's screen,
and what happens immediately after it. The task parks in a named
waiting state with its checkpoint intact (taskstore's
parked_at_wall shape), so the human step resumes the work instead
of restarting it. Escalate once, completely; a drip of partial
asks is the ensemble failing at its one job here. And the boundary
holds both ways: a human step is never simulated, approximated or
reported as done by a seat, and work that needs no human is never
parked waiting for one.

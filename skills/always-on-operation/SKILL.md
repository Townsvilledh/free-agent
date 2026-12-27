# always-on-operation

Pattern studied 27 Dec 2026 from Anthropic's "Building always-on agents"
guide (claude.com, William Hu, 13 Nov 2026; a published guide, no code
licence — pattern only). Own-written, adapted to keyless operation:
no hosted agent platform, no shipped keys, free routes only.

Always-on is a user experience, not a process that never sleeps. The
agent wakes on an event, does one bounded unit of work, records what
matters, and sleeps again. Five pieces wrap the loop; each exists
because unattended operation fails in a specific way without it.

## The five pieces
1. Event inbox. Nothing calls the agent directly. Every trigger —
   user message, schedule, webhook, background job finishing — writes
   one durable record to a single inbox. One worker drains it, groups
   a burst into one run, and marks records done only after the run
   that handled them completes. This kills competing parallel runs
   and lost events on crash: an unmarked record is simply re-read.
2. Timers, two kinds kept apart. Follow-up timers are deadlines the
   agent sets for itself ("check whether that reply landed in 3h");
   schedules are fixed cadence the user approved. Both live in their
   own store, survive restart, and fire into the inbox — never
   straight into execution. A timer whose reason no longer holds is
   cancelled, not obeyed out of habit.
3. Memory with a loading discipline. Store only what cannot be
   looked up again: user instructions, facts about the user, task
   progress, decisions and their reasons. Load the small always-on
   layer every run; load topic memory only when the run touches that
   topic. Periodically curate ("dreaming"): merge duplicates, retire
   stale entries, surface patterns across runs — curation edits
   memory, it never invents facts to fill it.
4. Permissions, the highest-risk piece. An unattended run holds the
   user's access with nobody watching, so authority is tiered before
   the run starts: read freely; act reversibly inside standing
   approvals; anything irreversible, identity-bearing or money-moving
   outside standing cover pauses as a deferred decision for the user
   instead of executing or silently dropping. Credentials never sit
   inside the agent's own context or files where a prompt can leak
   them; they are injected at the point of use by the layer that
   owns them. A run that cannot tell whether it is allowed stops
   that step and continues the rest.
5. Outbox. Finished work waits in an outbox until a dispatcher
   delivers it. The user receives outcomes and the few details that
   need them, not a step-by-step stream. Batch routine results;
   interrupt immediately only for what is time-critical or blocked
   on the user. An undelivered outbox item is never reported as told.

## Run discipline
- One run = one event group, one session record: what woke it, what
  it read, what it changed, what it deferred, what it queued next.
- Idempotence: re-running a crashed run must not double-send,
  double-post or double-spend; check the record before repeating an
  outward action.
- Budgets per run (steps, time, data, route calls) with an honest
  stop that names what remains open; exhaustion of every free route
  is the only resting state, and it is reported as such.
- Status is read from the inbox/timer/outbox records,
  deterministically — never narrated from a model's impression.

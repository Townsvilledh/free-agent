# agent-architecture-patterns

Patterns studied 27 Dec 2026 from eight agent repositories;
licence audit per repo, nothing installed or copied, own-written:
LangGraph (MIT, verified), Mem0 / Unstructured / ScrapeGraphAI
(pattern only — licences not re-verified this pass, so no code may
be taken until each repo's licence is read in the repo itself;
ScrapeGraphAI's paid/
keyed model routes are cut under keyless operation), Open WebUI
(custom licence with branding terms — pattern only, never ship),
n8n (Sustainable Use License, fair-code, not OSI — rejected as a
dependency; concept of trigger-node workflows only), Oxylabs MCP
(paid scraping API — rejected under spending freeze/keyless),
Exa MCP (already held as a route; no new dependency).

## Patterns worth keeping
1. Stateful graph workflows (LangGraph pattern). Model a long task
   as explicit state plus nodes and edges, not as one long prompt:
   each node does one step, reads and writes named state fields,
   and the graph checkpoints after every node so a crash or a
   pause resumes from the last completed step instead of restarting
   or guessing. Human-in-the-loop is an edge that pauses the graph
   with state intact, not a restart with a summary. If you cannot
   draw the state, the task is not understood yet.
2. Layered memory (Mem0 pattern). Separate what is remembered by
   lifetime: working memory for this run, episodic notes of what
   happened, semantic facts that stay true. Extract candidate
   memories at write time, deduplicate against what is already
   stored, and let newer verified facts replace older ones with
   the replacement recorded. Retrieval is by relevance to the
   current step, capped — memory dumped whole into context is
   noise wearing a lab coat.
3. Document extraction as a pipeline (Unstructured pattern).
   Documents become typed elements (title, paragraph, table, list,
   image caption) with source position kept, before any model
   reads them. Chunk on element boundaries, never mid-table;
   keep page/section provenance on every chunk so a claim can be
   traced to its page. Extraction failures are reported per file,
   never silently skipped into a confident summary.
4. Structured extraction from pages (ScrapeGraphAI pattern, keyless
   cut). State the schema first, extract to the schema, validate
   types and required fields deterministically, and treat a page
   that does not fit the schema as a finding, not a prompt to
   improvise. Only public pages, official routes first, rate
   limits respected; paid scraping proxies are never the route.
5. Local-first interface shape (Open WebUI pattern, concept only).
   The chat surface, model routes and stored history belong to the
   user on their device; a hosted account is an option, never the
   price of entry. Any interface that cannot work offline with
   local state is a demo, not a tool.

## Rejected, with reasons
- Fair-code/source-available workflow platforms (n8n class): the
  licence bars the uses a shipped product needs; learn the
  trigger/node concept, build the small own version.
- Paid scraping/search APIs as a dependency: breaks keyless and
  the spending freeze; a personal key in the user's vault is the
  only exception, never shipped, never required.
- Any framework whose memory, state or history lives only in a
  vendor cloud: continuity the user cannot export is lock-in
  dressed as convenience.

## Lead/sub-agent framework patterns (DeerFlow study, 28 Dec)
Patterns worth studying from multi-agent frameworks: a lead agent
that plans and delegates to parallel sub-agents with bounded
briefs, skills packaged as audited units, a sandbox per session
so tool effects are contained and inspectable, and cross-session
long-term memory the user can read and delete. Adoption bound:
frameworks assuming paid model APIs are pattern sources only —
Lille's brain stays keyless, memory stays local/exportable, and
star counts in posts are unverified claims, not evidence.

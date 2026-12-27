# local-rag-patterns

Folded in 27 Dec 2026 from the nine open-source AI repos lead
(Flowise, Oxylabs Web API MCP, AutoGen, Chroma, CrewAI, Haystack,
Ollama, Ragas, ComfyUI). Own-written; pattern-only, audit-first, no
dependency adopted and no architecture swapped — Lille's own design
stays hers. Each named tool is a candidate to audit individually
(licence in-repo, code read, telemetry checked) before any use;
note ComfyUI is GPL-family, which shapes how it may be combined
and distributed. Paid scraping (Oxylabs class) is cut: no paid
keys, no scraping-as-a-service in a keyless brain; source-reach
already governs how Lille reads the web.

## The useful patterns
- Vector store (Chroma class): embeddings kept local, in a store
  the user owns, with source and date on every chunk. Retrieval
  returns provenance, not just text — an answer built on retrieved
  chunks cites which chunk, from where, read when.
- RAG pipeline (Haystack class): ingest, chunk, embed, retrieve,
  rerank, answer as separable stages, each testable alone. Chunking
  respects document structure (headings, tables, code blocks)
  instead of slicing blindly by character count.
- RAG evaluation (Ragas class): retrieval quality and answer
  faithfulness are measured, not vibes — a fixed question set with
  known answers, scored for whether the right chunks came back and
  whether the answer stayed inside them. No eval set, no claim the
  memory works.
- Local models (Ollama class): a model the user runs on their own
  hardware is a legitimate route beside keyless hosted routes,
  labelled as such, with the same honesty rules. Weights licence
  read separately from the runner's licence, every time.
- Visual workflows (ComfyUI class): node-graph pipelines for image
  and video generation are a directing surface worth studying for
  TALA — graph visible, each stage inspectable, seeds recorded so
  a result is reproducible. Pattern only until licence combination
  with AGPL distribution is worked through in writing.

## Cut, and why
- Paid scraping APIs: cut above — spending freeze, keyless rule,
  and terms-of-service risk the user did not choose.
- Orchestration frameworks (AutoGen/CrewAI/Flowise class) as
  dependencies: pattern-only. Multi-agent shapes are studied and
  re-derived in Lille's own architecture; importing a framework
  to become the brain trades her design for theirs and inherits
  their licence, telemetry and abandonment risk.
- Any component that phones home, requires an account to run
  locally, or cannot work with networking off: refused for the
  core, whatever the demo shows.

## Adoption bar (each tool, separately)
Licence verified in-repo and compatible with how it would ship;
runs offline or the network need is explicit and user-chosen;
measured on Lille's own tasks against the current route, not the
vendor benchmark; removable without taking user data with it —
embeddings, chunks and eval sets export in open formats.

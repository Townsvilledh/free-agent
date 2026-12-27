# codebase-navigation

Patterns studied 27 Dec 2026 from codebase-understanding tools;
licences checked per repo: tree-sitter (MIT), ast-grep (MIT),
Zoekt (Apache-2.0), Aider (repo-map pattern only; licence not
re-verified this pass), Serena (GPL-3.0-or-later,
SolidLSP part MIT — pattern only, no code taken). Nothing installed
or copied; this pack is own-written method for reading code you did
not write, before changing it.

## Pick the instrument by the question
- "Where is this string / name used?" — plain text search first,
  respecting ignore files; it is fast and honest about its limits.
- "Where is this shape of code?" (every call with two arguments,
  every catch that swallows, every function returning this type) —
  structural search over the syntax tree (ast-grep pattern), not
  regex over text: text matches comments, strings and lookalikes.
- "What defines this symbol, who calls it, what breaks if it moves?"
  — symbol-level navigation via a language server (the Serena
  pattern): definitions, references, rename as one checked edit.
- "Search many repos / a huge tree repeatedly" — a trigram index
  (the Zoekt pattern): index once, rank by symbol signal, query in
  milliseconds; do not re-scan the world per question.
- "Understand an unfamiliar repo before touching it" — build a repo
  map (the Aider pattern): the most-referenced files, classes and
  functions ranked by how much of the graph points at them, sized
  to the context you actually have. Read the map, then the few
  files the task truly touches, whole.

## Method
1. Map before reading: entry points, build/test commands, the
   module that owns the behaviour, its tests. A change made without
   the map is a guess with a diff attached.
2. Parse, don't eyeball: syntax trees (tree-sitter pattern) give
   exact spans for functions, classes and calls even in broken or
   half-edited files; use them to extract, count and compare
   structure instead of scrolling.
3. Trace the real flow for the change: callers, callees, data
   shapes at each boundary, every place the change must reach
   (exports, fixtures, config, docs, mirrors). List them before
   editing; check them off after.
4. Codemods are structural rewrites with a preview: show the match
   count and a sample diff, apply, then run the tests that cover
   the matched shape. A rewrite you cannot enumerate is not ready.
5. Keep context small and relevant: ranked map + touched files
   whole beats dumping the tree. What you did not read, say so —
   never claim coverage the map does not support.
6. Verify by running: the repo's own tests and build after the
   edit, plus one exercised path through the changed code. Reading
   is understanding; only running is proof.

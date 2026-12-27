# code-quality-gate

Folded in 27 Dec 2026 from the engineering-verification repos lead
(Semgrep, Gitleaks, Trivy, Ruff, Biome, OpenRewrite). Own-written;
no code taken. Semgrep/Gitleaks/Trivy already run in the Night Shift
Clerk over Fluid/Lille/TALA — that coverage is not duplicated here.
The new slice is the fast local gate an agent runs on its own output
before calling work done: Ruff and Biome for lint/format, OpenRewrite
for mechanical refactoring. software-factory governs the build loop;
this pack is the gate inside it. Licences are permissive-family for
all three named tools; verify the exact licence in-repo at adoption,
as with every tool, before wiring it in.

## The gate, in order (fast first)
1. Format and lint the touched files only, with the project's own
   config: Ruff for Python (lint + format, one fast binary, rules
   pinned in pyproject), Biome for JS/TS/JSON/CSS (lint + format,
   config pinned in biome.json). A gate with no committed config is
   an opinion, not a gate — pin the rule set in the repo so every
   run, human or agent, judges by the same rules.
2. Type and test where the project has them; the gate never
   substitutes for the test suite, it runs before it to fail cheap.
3. Secrets and dependency scan on the diff (Gitleaks/Trivy class,
   already in the nightly clerk; run locally when the diff touches
   config, CI or dependencies).
4. Report the gate result with the work: command, scope (files
   checked), findings fixed vs waived. A waived finding carries a
   written reason in the diff, never a silent suppression comment
   with no explanation.

## Rules for agent-written code specifically
- Fix findings in the code you wrote; never loosen the config to
  make your own output pass. Config changes are their own reviewed
  change with their own reason.
- Dead code, unused imports and unreachable branches agents leave
  behind are gate findings, not style nits — remove them.
- Suppression comments name the rule and the reason; blanket
  file-level disables need owner sign-off.
- The gate runs on the final state of the diff, not an earlier
  draft: re-run after the last edit, and quote that run.

## OpenRewrite for mechanical refactoring
Automated refactoring recipes (rename, migrate API, upgrade
framework idioms) beat hand-editing the same change across fifty
files — but a recipe is code that rewrites code. Dry-run first,
read the full diff it produces, run the test suite on the result,
and land it as its own commit separate from behaviour changes.
Never run a recipe whose diff you have not read; a mass rewrite
nobody reviewed is how subtle breakage ships. Prefer the smallest
recipe that does the job, and write the recipe's name and version
into the commit message so the change is reproducible.

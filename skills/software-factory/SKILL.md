# software-factory

Spec before code: turn the brief into a written spec and task list, explain the architecture before splitting work. One worktree/branch per parallel job so agents never collide. Gates block bad patterns: lint fast, ban known-bad code shapes, find dead code agents leave, scan every diff for secrets before it lands. The reviewer never reviews its own code — a separate pass checks the diff against the spec. No proof, no merge: run the feature, capture evidence it works, attach it. Production errors become the next task automatically. Small verified increments beat one big unverified landing.

## Engineering discipline checklists (28 Dec)
Pre-build interrogation (mattpocock plan-questioning pattern):
question the plan until unknowns are named before code starts.
Checklist discipline (addyosmani agent-skills pattern): named
checklists for spec, build, test, review, ship — audited and
own-written into the workflow, not bulk-installed; star counts
in posts are unverified. Scientific/marketplace skill bundles
with no named job are rejected as sprawl.

# Lille skill pack — 25 Dec X-batch audit (Ethuram order 25 Dec 2026)

Hub verified live 1.0.69/vc92 before work. Licence read from GitHub primary
(repo licence field / LICENSE file) 25 Dec; blank = no licence found at root.
Rule: study patterns, write own; no code imported from any repo below.

## Audit table
| Source | Licence (primary) | Verdict |
|---|---|---|
| mukul975/Anthropic-Cybersecurity-Skills | Apache-2.0 | Pattern only — 817 bulk skills not imported; own bug-bounty/security packs written |
| promptfoo/promptfoo | MIT | Pattern: red-team probe discipline → security-self-audit |
| NVIDIA/garak | Apache-2.0 | Pattern: probe categories → security-self-audit |
| NVIDIA/SkillSpector | Apache-2.0 | Pattern: skill scanner → skills.py scan_pack, own implementation |
| GreyDGL/PentestGPT | MIT | Rejected as dependency: offensive framework, keyed-model assumptions; authorised-gate pattern kept |
| SnailSploit/Claude-Red | MIT | Rejected bulk import: offensive skill dump; authorised-only rule kept |
| 0xSteph/pentest-ai-agents | MIT (LICENSE file) | Rejected bulk import: 50 pentest subagents, supply-chain + lane risk |
| Tencent/AI-Infra-Guard | Apache-2.0 | Pattern noted (MCP/skill audit); not wired, no dependency |
| elder-plinius/T3MP3ST | AGPL-3.0 | Rejected: multi-agent offensive automation, lane risk outweighs value |
| Sycun/CyberStrikeAI | Apache-2.0 | Rejected as dependency: full security-agent platform, duplicates Lille; dashboard pattern noted |
| google/magika | Apache-2.0 (LICENSE read) | Pattern: content-not-extension file ID → file-type-safety; binary not bundled (APK size) |
| Atlas-Agents-Hub/muse-hub | MIT | Rejected bulk install: 5,242 third-party skills sight-unseen = supply-chain risk; per-skill audit rule adopted |
| anthropics/skills | none at root (per-skill varies) | Format studied (SKILL.md front matter loads in Lille); no content imported |
| cursor/plugins | none found | Rejected: unclear licence |
| poteto/noodle, brainmaxxing, how | MIT | Patterns: orchestration/memory/architecture-first → software-factory |
| poteto/verification-skill-example | none found | Rejected content; proof-before-merge pattern written own → verification-proof |
| github/spec-kit | MIT | Pattern: spec→tasks → software-factory |
| max-sixty/worktrunk | Apache-2.0 | Pattern: worktree per agent |
| sverweij/dependency-cruiser | MIT | Pattern: module-boundary gate |
| oxc-project/oxc, dmmulroy/anti-slop, webpro-nl/knip (ISC), ast-grep (MIT), reviewdog (MIT) | MIT/ISC | Patterns: fast lint, anti-slop, dead-code, shape-ban, review comments; no deps added |
| gitleaks/gitleaks | MIT | Pattern: secret scan before merge (already lane law) |
| ChromeDevTools/chrome-devtools-mcp | BSD-3-Clause | Not wired: Lille browser is on-phone; pattern noted |
| vercel-labs/agent-browser | Apache-2.0 | Not wired: same reason |
| millionco/react-doctor | NOASSERTION | Rejected: unclear licence |
| getsentry/toolkit | NOASSERTION | Rejected: unclear licence; error→task pattern written own |
| github/github-mcp-server | MIT | Not wired: connector lane, scout proposes never installs |
| FixTweet/FxTwitter | repo moved, licence unverified | Already proven mirror route; nothing imported |
| alibaba/opencode-review | not found at that path | Rejected: unverifiable |
| Haidra-Org/AI-Horde | AGPL-3.0 | Already a Lille route; privacy tier unchanged (public relay) |
| scrolltide.co (design) | paid $39/mo, pro-gated | Rejected assets: paid licence, spending freeze; design-taste pattern own-written |
| AllAirdropPost anti-duplicate skill | gated behind Telegram, unverified | Rejected download; anti-duplicate discipline own-written |
| mdp_sec bug-hunting checklist | post, no licence | Method distilled own-words → bug-bounty-discipline |
| didi-pentest-toolkit (75 tools) | unverified site | Rejected: do not run blind |

## Built
- `free_agent/skills.py` — format-blind loader (manifest.json+SKILL.md, or
  bare front-matter SKILL.md from other agents), licence allowlist
  (NC/ND/BUSL/SSPL/unclear refused), safety scanner (rule-override,
  exfiltration, hidden behaviour, proxy bidding, offensive-without-
  authorised-gate all refused), trigger selection, prompt injection into
  task loop (`loop.py` wiring, uncommitted with other in-flight work).
- 8 own-written packs in `skills/`: bug-bounty-discipline,
  security-self-audit, software-factory, design-taste, hackathon-entry,
  file-type-safety, skill-safety, verification-proof. Licence: own-work.
- User packs drop into `~/.freeagent/skills/` and pass the same scanner.

## Evidence
- tests/test_skills.py 4 tests OK (builtin load/select, held-out phrasings,
  5 refusal classes + authorised offensive allowed, foreign format loads).
- Relevant subsets green: skills+rules/redact+toolrepair/compute+lanes
  41 tests OK. Full suite exceeds 100s locally; CI/battery gate still owed
  before any publish. No APK bump claimed; hub stays 1.0.69.
- Android loop does not yet mirror skill selection — next gated publish,
  with phone verdicts (copy/reply, multitasking, stuck-thinking, browser,
  X flow) still owed and her X profile still absent.

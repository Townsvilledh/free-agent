# 2d-motion-toolbox

Fourteen animation/UI-motion repositories audited one by one
27 Dec 2026 (licence read in each repo itself via its LICENSE /
GitHub licence record). Nothing bulk-installed, nothing imported;
this pack is the audited menu to adopt from, one tool at a time,
when a build actually needs it. Own-written.

## The audited menu (licence verified 27 Dec 2026)
- Motion (motiondivision/motion) — MIT. UI animation, springs,
  gestures. First choice for interface motion.
- anime.js (juliangarnier/anime) — MIT. Lightweight timeline /
  stagger animation for web surfaces.
- Konva (konvajs/konva) — MIT (LICENSE read directly; GitHub
  reports NOASSERTION). Canvas scene graph: editors, posters,
  interactive diagrams.
- two.js (jonobr1/two.js) — MIT. 2D drawing/animation across
  SVG/canvas/WebGL.
- lottie-web (airbnb/lottie-web) — MIT. Plays Lottie JSON:
  mascot and micro-animation assets, small and crisp.
- motion-canvas (motion-canvas/motion-canvas) — MIT. Programmatic
  explainer motion, code-driven scenes.
- Manim (ManimCommunity/manim) — MIT. Mathematical/explainer
  animation; heavy Python stack, adopt only for that genre.
- gifenc (mattdesl/gifenc) — MIT. GIF encoding/export.
- TweenJS (CreateJS/TweenJS) — MIT. Classic tween engine.
- shifty (jeremyckahn/shifty) — MIT. Small tweening core.
- ola (franciscop/ola) — MIT. Smooth value interpolation.
- lume (lume/lume) — MIT. WebGL/DOM 3D UI elements; niche.
- affectui (flohoeller/affectui) — MIT. Agent-UI React components
  (trees, tool calls, approvals) — interface pattern source, not
  an animation engine.
- Remotion (remotion-dev/remotion) — CUSTOM source-available
  licence, NOT open source. See the trap below.

MIT adoption still carries duties: keep the copyright/licence
notice in distributions, pin versions, and re-read the licence at
adoption time — a menu entry is dated evidence, not a perpetual
clearance.

## The Remotion trap
Remotion's licence (read 27 Dec 2026) is two-tier: free for
individuals, non-profits, and for-profit organisations with up to
3 employees — commercial video creation included — but a paid
company licence is required beyond that size, and redistribution
terms are restricted. Eligibility therefore changes as the
organisation grows, and embedding it in a distributed product
(Lille, TALA) is a different question from one person rendering a
video. Rule: never build a shipped/commercial pipeline on Remotion
without re-reading the current licence against the exact use and
entity size that day; prefer the MIT tools above for anything
productised. "Source available" is not "free".

## 2D only — what this toolbox is not
These are 2D/UI motion tools: interface animation, canvas scenes,
explainer graphics, GIF export. They do not replace diffusion,
character consistency or lip-sync for film work (Townsville Treep
stays on the native-diffusion route); at most they serve as
timing-rig / pattern references there. Motion craft rules
(springs, duration budgets, reduced-motion, interruptibility)
live in ui-motion-physics; moving-picture coherence lives in
video-motion. This pack only answers: which audited tool, under
what licence, for which 2D job.

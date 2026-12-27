# Anti-AI-slop design taste gate (27 Dec 2026)

Source leads: ten anti-slop design repos (affectui,
design-anti-slop, impeccable, ui-ux-pro-max-skill, taste-skill,
no-slop-ui, anthropics/skills, no-slop-design, hallmark,
emilkowalski/skills) plus unslop/Impeccable from the plugin list.
Licence audit: pbakaus/impeccable Apache-2.0 and Nutlope/hallmark
MIT were verified in-repo for the interface-craft pack;
anthropics/skills is licensed per skill folder (mostly Apache-2.0,
at least one folder with no licence file — read the folder, never
assume the repo). The remaining repos' licences were not verified
this pass, so they are reference names only: nothing installed,
nothing copied, no bulk import. The craft method already lives in
design-taste + interface-craft + design-reference; this spec is
the pass/fail gate a surface must clear before it is called done.
Own-written.

## The gate (every item pass, or the surface is not done)
1. One primary action per screen; hierarchy carried by size and
   weight, colour only confirming. If everything shouts, fail.
2. No generic tells: identical feature-card grids, gradient text,
   purple-blue AI gradient, glassmorphism as decoration, emoji as
   icons, stock illustration standing in for the product.
3. Real content only: no fabricated stats, testimonials, logos or
   placeholder text shipped as content. Every number traces to a
   live read or is labelled with its date.
4. The product's own tokens: colour roles, type scale, spacing
   rhythm, radius family from the existing design system. A second
   visual language introduced by a polish pass is a regression.
5. Type discipline: few sizes, clear ratios, 45–75 character lines
   for reading text, tabular numbers where figures align or move.
6. Contrast proven, both themes: 4.5:1 body text, 3:1 large;
   colour never the only signal.
7. Every state designed: hover, focus-visible, pressed, disabled,
   loading, empty, error — met on purpose, not discovered by users.
8. Brand assets exact: approved logos/marks as files, never
   regenerated, approximated or substituted.
9. Small-phone proof: screenshot at small-phone width, first
   screen carries the whole offer, tap targets one-handed, no
   horizontal scroll, no wall of text.
10. One deliberate break: a place where the surface is unmistakably
    this product and no template — owned, not random.
11. Motion earns its place: short press/enter timings, celebration
    only on verified completion, reduced-motion respected.
12. Copy verbs on buttons; errors say what happened and what to
    do next; no internal detail (splits, ops, revenue mechanics)
    on any public surface.

## How it runs
Apply at design time (checklist beside the work), again on the
live surface as a first-time user, and record the verdict with the
screenshot. A failed item blocks the "done" claim; it is fixed or
named open, never averaged away. New anti-slop repos enter only
through the same audit as any skill: licence read in the repo,
one at a time, held-out test, no bulk install.

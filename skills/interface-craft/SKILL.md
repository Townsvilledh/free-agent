# interface-craft

Pattern studied 27 Dec 2026 from the Stringers design-skills catalogue;
licences verified in each repo itself (jakubkrehel/skills MIT,
pbakaus/impeccable Apache-2.0, Nutlope/hallmark MIT). Nothing imported,
installed or copied — this pack is own-written.

Refine the interface that exists before inventing a new theme. Work from
the product's own design tokens: colour roles, type scale, spacing
rhythm, corner radius, shadow depth. A polish pass that introduces a
second visual language is a regression, not an upgrade.

## Order of a craft pass
1. Hierarchy first: one primary action per screen, size and weight carry
   the ranking, colour only confirms it. If everything shouts, nothing
   is heard.
2. Typography: a real scale (few sizes, clear ratios), line length
   45-75 characters for reading text, line height loosens as size drops,
   tabular numbers wherever figures align or change.
3. Colour: roles, not decoration — surface, ink, muted, accent, danger,
   success. Check every text/background pair for contrast (4.5:1 body,
   3:1 large) in both themes; colour is never the only signal.
4. Layout: spacing on one rhythm, optical alignment over mathematical
   where shapes differ (icons, round letters), consistent corner radius
   family, shadows from one light source.
5. States: hover, focus-visible, pressed, disabled, loading, empty,
   error — every control, every state, designed before it is met.
6. Copy in the interface: verbs on buttons, errors that say what
   happened and what to do next, no placeholder text shipped as content.

## Anti-slop gate
Reject the generic tells: identical feature-card grids, gradient text,
purple-blue AI gradient, fabricated stats, emoji as icons, walls of
text. Break the template deliberately in one place the product owns.
Finish with a prioritised change list — biggest hierarchy win first —
and a screenshot at small-phone width before calling it done.

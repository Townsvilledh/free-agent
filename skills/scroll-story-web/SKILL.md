# scroll-story-web

Pattern studied 27 Dec 2026 from the Stringers catalogue; licences
verified in each repo itself (nateherkai/scroll-craft MIT,
oso95/scroll-world MIT, darkroomengineering/lenis MIT,
greensock/gsap-skills MIT). Nothing imported or installed —
own-written; no paid asset generation is assumed.

Scroll is the timeline the reader already knows how to play. Use it to
sequence one story, not to animate everything that exists.

## Structure
- One narrative line: hook in the first screen, each pinned section
  advances exactly one idea, the close is one action. Sections that
  could swap order without loss are not a story yet.
- Pinned scenes: headline assembles, visual transforms, then release —
  pin duration matched to content, never a scroll trap. Progress is
  visible; the reader always knows how much remains.
- Frame-scrubbed media is preloaded progressively with a poster frame
  first; on slow networks the story still reads as text and stills.
- Background colour and type shift with scroll position to mark
  chapters; contrast re-checked at every stop, not just the ends.

## Performance and access gates
Budget: first screen interactive fast on a small phone, animation on
transform/opacity, media decoded off the main thread where possible.
Reduced-motion and keyboard readers get the same content in document
order — scroll-jacking that breaks find-in-page, anchors or the back
button fails. Test the full scroll on the weakest target device;
jank in the hero is the product's first impression.

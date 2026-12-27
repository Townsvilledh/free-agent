# shader-3d-web

Pattern studied 27 Dec 2026 from the Stringers catalogue; licences
verified in each repo itself (CloudAI-X/threejs-skills MIT,
paper-design/shaders Apache-2.0, shader-effects-inc/shaders MIT).
Nothing imported or installed — own-written.

A shader or 3D scene is a living surface, not a screenshot with
ambition. It must run on the phone in the user's hand, not only on the
machine that authored it.

## Craft
- One effect, fully committed: gradient field, glass, grain, particles
  or geometry — chosen because the product's story needs it, tuned in
  uniform parameters (colour stops, speed, distortion) the brief can
  name, not magic numbers.
- Light and material before geometry count: a simple form lit well
  beats a detailed mesh lit flat. Cap pixel ratio, reuse geometries and
  materials, instance repeated objects.
- Motion is slow and continuous for backgrounds; interactive 3D answers
  the pointer with damped, interruptible movement. Text over the effect
  keeps contrast at the brightest frame, checked, not hoped.

## Performance and fallback gates
Frame budget measured on a low-end Android: if it cannot hold a smooth
frame rate, reduce resolution, particle count or effect complexity —
in that order — before shipping. Pause rendering off-screen and when
the tab hides; respect reduced-motion and data-saver with a static
poster frame of equal composition. WebGL failure shows the poster,
never a black box. Licence of every shader, texture and model verified
in its own repo before it ships in a product.

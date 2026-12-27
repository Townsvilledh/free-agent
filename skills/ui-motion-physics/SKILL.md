# ui-motion-physics

Pattern studied 27 Dec 2026 from the Stringers catalogue; licences
verified in each repo itself (emilkowalski/skills MIT,
Subhan-code/Amicro--Micro-transitions- MIT,
Jakubantalik/transitions-dev MIT, barvian/number-flow MIT). Nothing
imported or installed — own-written.

Motion is physics the hand believes. An interface element that moves
must answer: where did it come from, where is it going, and can the
user interrupt it mid-flight?

## Rules
- Springs over fixed durations for anything touch-driven: stiffness and
  damping tuned so it settles fast without overshoot wobble; interruptible
  always — a new gesture takes over from the current position and velocity.
- Duration budget: press feedback instant, micro-transitions 120-250ms,
  screen changes under 400ms. If the user waits for the animation, it is
  too long.
- Animate transform and opacity only; layout-thrashing properties
  (width, top, margin) break the 60fps frame budget on a small phone.
- Origin matters: menus and popovers grow from their trigger, drawers
  follow the finger and fling with its velocity, numbers roll to the new
  value instead of blinking.
- Stagger entrances by 20-40ms per item, capped — the tenth item does
  not wait half a second.
- Celebration only on verified completion; a success animation over an
  unconfirmed action is a lie with easing.

## Accessibility and performance gates
Reduced-motion setting honoured: crossfade or instant, never vestibular
triggers (large parallax, spinning, zooming backgrounds). Measure on the
weakest target phone: dropped frames during the busiest transition fail
the build. Every animation has a non-animated path that reaches the same
state — motion decorates state change, it never gates it.

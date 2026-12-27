# diagram-data-viz

Pattern studied 27 Dec 2026 from the Stringers catalogue; licences
verified in each repo itself (cathrynlavery/diagram-design MIT,
caylent/tufte-data-viz MIT). Nothing imported or installed —
own-written.

A diagram is an argument. Every box, arrow and axis must earn its place
by carrying a relationship the words alone would fumble.

## Diagrams
- Name the one question the diagram answers; cut every element that
  does not serve it. Flow reads one direction; crossings are redesigned,
  not decorated.
- Consistent grammar: same shape = same kind of thing, arrowheads only
  where direction matters, labels on the line they describe, never in a
  legend the eye must commute to.
- Editable source kept (SVG or native shapes), text as text — a raster
  of words is a dead end for the next edit and for accessibility.

## Data graphics
- Honest scales: bar charts start at zero, truncated axes are labelled
  as such, area encodes value only when area is the value.
- Data-ink discipline: remove chartjunk, gridlines fade to a whisper,
  direct-label series instead of legends, sort by value unless time or
  category order is the story.
- Show the denominator, the date range and the source on the graphic
  itself; a number without provenance is decoration.
- Colour encodes one variable at a time and survives colour-blind
  simulation; annotations explain the anomaly, not the obvious.

## Gate
A stranger answers the diagram's question in ten seconds, aloud,
without the author present. If they narrate the decoration instead,
redraw.

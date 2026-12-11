# Future acquisition bounds — 2026-12-02

The v3 acquisition helper now rejects inconsistent aggregate/per-seed
capacity before creating its output or initializing a network acquisition.
It requires explicit positive max_seeds, max_candidates and
max_candidates_per_seed values. Because discovery visits every declared
seed, the declared aggregate must cover the declared pool's maximum capacity.
No limit is silently raised.

Existing metadata is checked for known seed identity, immutable membership,
per-seed size and aggregate size. Newly discovered candidate names are
checked before the image-info fetch or metadata persistence.

The unchanged historical v3 protocol declares 140 seeds, 14 candidates per
seed and an inherited aggregate 408. It is now refused before output/network
initialization. Its SHA remains
`15c1f56068c96cf068b5f6acb6ca4811abd11c9dacd441af35955af9e3368425`.
This fix does not retroactively make the completed acquisition conforming.
Its 1,048 metadata entries, original protocol, disclosed deviation, frozen
80 inputs and all resulting scores remain unchanged.

Five no-network controls passed: actual CLI rejection before output/network;
a consistent exact-bound fixture; oversized pending seed rejection; immutable
resumed membership; and oversized resumed metadata rejection. There were
zero network calls, acquisition initializations, model calls or image loads.
The receipt is
`tools/filter-quality/evidence/sixth80-acquisition-bound-controls-20261202.json`.

No new source acquisition, model evaluation or production activation occurred.
Future acquisition would require its own explicit consistent frozen protocol;
this change does not authorize any replacement of the consumed independent80.

# Network acceptance evidence — 2026-12-02

## Accepted scope: bounded opaque-white SVG masks

The public Wikimedia footer SVG failed because the renderer rejected every mask.
The fix accepts only a bounded subset of explicit opaque white vector masks whose
alpha and luminance agree. It rejects nonwhite paint, external or ambiguous
references, inherited opacity/CSS/strokes, unsupported geometry/units and namespace
conflicts. Existing renderer resource and network restrictions remain in place.

A qualified mask always carries the existing rasterized-allow marker. An ALLOW
response therefore delivers the exact PNG inspected by the image pipeline.
Original masked SVG bytes are never substituted for that inspected output.
Classifier protection still takes precedence; the BLUR delivery contract passed.
No model, bank, threshold, label or deadline was changed.

The eight pixel fixtures and tolerances were frozen in3566836a4935e04941e460af24d4bf3cc86f7bc1
before the candidate. An independently built native WK renderer produced16
reference renders (two per fixture), completed at14:52:17.495 UTC. The candidate
implementation is b4ef07febd3b9c06ade7040a60e751cf978bf63d. The37 focused checks
passed:8 independent pixel comparisons,26 rejection controls and3 delivery
contracts. These controls used no model inference. The highest mean RGB error
was0.41734/255 and every fixture had zero pixels above the fixed32-channel-error
threshold; the frozen allowed mean/fraction bounds were3 and0.02.

The public integration check then used the real full-model pipeline over WireGuard.
Both Wikipedia visits delivered the known gzip SVG as ALLOW/rasterized_allow.
The delivered PNG SHA256 was
7924f974bfc8f98ccd941f1a60e36e1ff59f6c2ef7e6d16192c7b357e7911257,
exactly matching the PNG inspected in the focused fixture. Header observations
show image/png and removed content encoding, with2803 output bytes.
The new helper is covered by the actual runtime manifest with SHA256
5a497a889a5e91aa8cffa9882cbab641417eb46e18004edd370f401703e14f07.
The candidate stager copies the entire downstream directory, so this import
dependency is included automatically; final production packaging remains separate.

## Wikipedia integration results

Baseline source110505d79acdd28c299ac218cde307a1bd4789ac recorded4 operational
replacements:2 SVG renderer failures and2 Pangea execution timeouts. Both
browser-level display predicates passed, at76.162s and54.104s.

Candidate source04afb853ee98e8a4349389c3afc1acd92556c2a5 recorded2 operational
replacements, both the same Pangea timeout. There were119 ALLOW and2 BLUR
observations. Both display predicates passed, at77.412s and52.436s. These are
observations rather than a paired performance experiment. The SVG issue is
resolved in this scope; public-page filtering acceptance remains open because
the animation is still replaced on timeout.

This transport used a real local x86 WireGuard client and Google filtering
runtime, reached by macOS WKWebView through a loopback-only SSH carrier.
It is not physical iPad/Safari, direct public UDP or browser HTTP/3 evidence.
Both owned proxy pools closed, browser and tunnel processes were reaped, and
terminal records show no survivors. No production process was changed.

## Rejected scope: original FP32 intra2 on one two-CPU worker

The retained historical six-embedding thread comparison justified one full
Pangea candidate. Its plan was committed before inference. A first telemetry
setup stopped before runtime imports because optional cpuset telemetry was
absent; that failure and log remain in this directory. The corrective harness
commit715f5a00ab32d37f75de72484f195baa6ae8ffb9 only allowed null optional telemetry.
Required CPU/memory assertions remained strict. The final preregistered plan
SHA256 is fc3ceb2c80fda4f622bc5e0c1d9c83fbf90889504d04e9fd732c3b1a7bffbed4.

Exactly one model attempt used original FP32 assets and policy, one synchronous
runtime, intra2/inter1, CPUQuota200%, MemoryMax1GiB and the original18s animation
bound. Three ORT sessions and3 warmups were followed by25 calls to each model.
It reached25 of38 distinct composited frames; all25 observed decisions were
ALLOW. The cooperative animation deadline raised at18.44468s, using34.03184 CPU
seconds. Peak memory was524468224 bytes, with zero OOM/memory pressure events.
The process exited with failure and no owned cgroup or live process remained.

During inspection, MobileCLIP consumed11.20666s wall, NudeNet2.02227s and the
person model2.05689s; remaining pipeline work consumed about3.16s. This is not
an18s success and no configuration was promoted. OpenCV YuNet remained unchanged
and is not included in the three ORT model counters.

The host has4 logical CPUs but only2 physical cores. Pinned MobileCLIP and YOLOX
exports have fixed batch1 shapes. NudeNet supports a dynamic batch, but is not
the dominant measured cost. Retained Pangea preprocessing evidence already
shows38 unique CLIP tensors; this attempt made one CLIP forward per frame.
A safe structural batch optimization would need an existing pinned source
export toolchain and a separately qualified adapter. Blind graph shape edits,
additional dependency/model downloads, deadline increases, skipped frames and
policy changes are excluded.

## Retention and next gate

This directory contains source-bound summaries, complete focused-control and
Pangea receipts, public fixture PNGs and original failed setup evidence.
Full raw browser receipts and reference RGBA files remain in the owned lab at
/mnt/development/projects/agent-workspaces/pureline-network-lab-20261202-convcab85.
The original Pangea GIF is retained by its frozen SHA256:
21de2a3e19a60fd4d933919f6aa491a775fa1a42d0709aa3e677fac51d712bdd.

The performance task remains open. Next work is read-only inventory of the
existing pinned MobileCLIP2 export source/toolchain, followed only if feasible
by one separately preregistered batch candidate and numerical/decision parity
gates. No new model execution is authorized by this evidence document itself.

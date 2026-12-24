# Detection engine with SigLIP 2

Replaces the MobileCLIP2 classifier, whose weights may not be used commercially, with Google's SigLIP 2 base
(Apache-2.0). NudeNet, YOLOX and YuNet stay. Live in release `20261224-v10-siglip2`. Why and what was measured: `docs/DECISIONS.md`.

On the filter server, next to a copy of `pureline-image-speed/downstream`, with the modal client's Python:

1. `prepare_model.py` exports the official weights and encodes `prompts.json` into `build/` (not in Git).
2. `modal deploy pureline_gpu.py` creates the separate app `pureline-siglip2-private-t4-20261224`.
3. `check_quality.py` and `check_video.py` compare engines on labelled pictures and clips.

A release switches engines by `NAME` in its `modal_relay.py`; the answer format is unchanged.

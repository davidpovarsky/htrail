# Detection engine with SigLIP 2

Replaces the MobileCLIP2 classifier, whose weights may not be used commercially, with Google's SigLIP 2 base
(Apache-2.0). NudeNet, YOLOX and YuNet stay. Live in release `20261224-v10-siglip2`. Why and what was measured: `docs/DECISIONS.md`.

On the filter server, next to a copy of `pureline-image-speed/downstream`, with the modal client's Python:

1. `prepare_model.py` exports the official weights and encodes `prompts.json` into `build/` (not in Git).
2. For v21 and v22, leave `PURELINE_ENGINE_APP` unset and keep `PURELINE_BATCH_CROPS` and
   `PURELINE_FP16` unset or `0`. The standard single-crop FP32 build of `pureline_gpu.py` targets
   `pureline-siglip2-private-t4-svg-20261227`.
3. `check_quality.py` and `check_video.py` compare engines on labelled pictures and clips.

Each release selects the engine by `NAME` in its own `modal_relay.py`. The v22 switch and the return
to v21 use the same app. Keep `pureline-siglip2-private-t4-updates-20261226` available for a further
rollback to v20.

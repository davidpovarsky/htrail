# Detection engine with SigLIP 2

Replaces the MobileCLIP2 classifier, whose weights may not be used commercially, with Google's SigLIP 2 base
(Apache-2.0). NudeNet, YOLOX and YuNet stay. Live in release `20261224-v10-siglip2`. Why and what was measured: `docs/DECISIONS.md`.

On the filter server, next to a copy of `pureline-image-speed/downstream`, with the modal client's Python:

1. `prepare_model.py` exports the official weights and encodes `prompts.json` into `build/` (not in Git).
2. For `20261227-v21-refused`, leave `PURELINE_ENGINE_APP` unset and keep `PURELINE_BATCH_CROPS` and
   `PURELINE_FP16` unset or `0`. The standard single-crop FP32 build of `pureline_gpu.py` targets
   `pureline-siglip2-private-t4-svg-20261227`.
3. `check_quality.py` and `check_video.py` compare engines on labelled pictures and clips.

Each release selects the engine by `NAME` in its own `modal_relay.py`. Keep the previous app
`pureline-siglip2-private-t4-updates-20261226` available. Rollback restores the relay command from
`20261227-v20-gateway`, which selects that app.

# Video in native apps

`media_route.py` (mitmproxy addon) sends media requests to `gateway.py`, a loopback service on port 18240.
`cleaner.py` (MP4) and `ts_cleaner.py` (MPEG-TS) decode, sample and judge; `h264_blank.py` and `h265_blank.py` hide
pictures without changing any size; `mp4_index.py` reads the file tables.

Tests need `av numpy aiohttp pillow pytest mitmproxy` and ffmpeg with x264/x265: `python -m pytest` in this folder.
What passes unfiltered and why: `docs/DECISIONS.md`.

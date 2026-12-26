# Load test

How many devices one proxy process can hold, on a machine of its own. The release, its add-ons and the
kernel WireGuard entrance are the real ones; websites and the engine are stand-ins, so no GPU is paid for
and nothing reaches the live service. **Never run it on the live server.**

Needs root on Linux with four cores or more, and one folder holding: `release/<name>/` (a copy of the
release), `src/source/CrossPlatformImageFilter`, `ext.tgz` (the `external_files` of `runtime-contract.json`),
`venv/` (the proxy's pinned packages), `wgpkg/usr/bin/wg`, and `load` (`GOOS=linux go build -o load .`).

    sudo RIG_USER=<ordinary user> unshare -m python3 -B rig.py FOLDER scenarios.json results.jsonl

A reader opens a page every 30 s: 1 document, 40 scripts, styles and fonts, 30 pictures, a third of them new.
The engine stand-in judges 33 pictures a second, the speed measured on the T4.

## Results, 2026-12-26, release 20261225-v15-pages, Xeon 2.2 GHz, proxy on one core

| At the same moment | Proxy core | Page, median | Pictures replaced by "unavailable" |
|---|---|---|---|
| 10 readers | 37% | 1.7 s | 0 |
| 20 readers, two runs | 67%, 65% | 2.2 s, 4.4 s | 0, 36 of 596 |
| 25 readers | 85% | 3.5 s | 0 |
| 30 readers | 97% | 6.8 s | 273 of 632 |
| 45 readers | 98% | 16 s | 291 of 333 |
| 15 readers and 7 videos of 4 Mbit/s | 71% | 2.6 s | 0 |

- The proxy is one Python process on one core, and it is the first limit. More cores do not help until
  devices are divided between several processes.
- Past the limit it collapses instead of slowing down evenly.
- Four unlimited downloads together got 132 Mbit/s and filled the core, so one large download slows everybody.
- The 28 picture places (`max_parallel_images` + `max_queued_images`) are shared by all devices, and "newest
  screen first" also compares screens of different people.

Not measured: the real engine under this load, judging of video frames, a newer processor, and ARM.

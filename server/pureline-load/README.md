# Load test

How many devices one proxy process can hold, on a machine of its own. The release, its add-ons and the
kernel WireGuard entrance are the real ones; websites and the engine are stand-ins, so no GPU is paid for
and nothing reaches the live service. **Never run it on the live server.**

Needs root on Linux with four cores or more, and one folder holding: `release/<name>/` (a copy of the
release), `src/source/CrossPlatformImageFilter`, `ext.tgz` (the `external_files` of `runtime-contract.json`),
`venv/` (the proxy's pinned packages), `wgpkg/usr/bin/wg`, `stand_in/`, and `load` (`GOOS=linux go build -o load .`).

    sudo RIG_USER=<ordinary user> unshare -m python3 -B rig.py FOLDER scenarios.json results.jsonl

`RIG_PARTS=2` divides the devices between two proxies. `RIG_CHECK=1` first checks that every device is filtered by its
own part, that a stopped part takes only its own devices offline, and that everything is removed at the end. A row whose
`not_ours` is far above the others was measured while something else used the machine, and says little.

A reader opens a page every 30 s: 1 document, 40 scripts, styles and fonts, 30 pictures, a third of them new.
The engine stand-in judges 33 pictures a second, the speed measured on the T4.

## Results, 2026-12-26, release 20261225-v15-pages, Xeon 2.2 GHz, proxy on one core

These rows are from the first version, with a stand-in also for the relay.

| At the same moment | Proxy core | Page, median | Pictures replaced by "unavailable" |
|---|---|---|---|
| 10 readers | 37% | 1.7 s | 0 |
| 20 readers, two runs | 67%, 65% | 2.2 s, 4.4 s | 0, 36 of 596 |
| 25 readers | 85% | 3.5 s | 0 |
| 30 readers | 97% | 6.8 s | 273 of 632 |
| 45 readers | 98% | 16 s | 291 of 333 |
| 15 readers and 7 videos of 4 Mbit/s | 71% | 2.6 s | 0 |

- The proxy is one Python process on one core, and it is the first limit. More cores help only when
  devices are divided between several processes, see below.
- Past the limit it collapses instead of slowing down evenly.
- Four unlimited downloads together got 132 Mbit/s and filled the core, so one large download slows everybody.
- The 28 picture places (`max_parallel_images` + `max_queued_images`) are shared by all devices, and "newest
  screen first" also compares screens of different people.

## One proxy against two, 2026-12-26, code of v16, the real relay, 4 vCPU (2 physical cores)

| At the same moment | Proxies | Core of each | Page, median | Pictures replaced |
|---|---|---|---|---|
| 20 readers | 1 | 68% | 3.9 s | 0 of 539 |
| 30 readers | 1 | 95% | 6.5 s | 78 of 245 |
| 30 readers | 2 | 59%, 58% | 2.5 s | 0 of 809 |
| 40 readers | 2 | 78%, 79% | 3.4 s | 70 of 989 |
| 50 readers | 2 | 92%, 95% | 4.0 s | 98 of 837 |

One run of 34 seconds for each row. The two proxies had a physical core each and shared it with the stand-in websites and
the devices. With two proxies the first limit at 40 readers is the 28 picture places of each proxy, not the core.

Not measured: videos with two proxies, more than two proxies, the real engine under this load, judging of video frames, a newer processor, and ARM.

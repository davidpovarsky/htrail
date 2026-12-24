# Decisions

Append-only.

## 2026-12-24: Video filtering for web pages (server/pureline-video, not live yet)

- **Choice:** the proxy adds a script to HTML pages. Videos start blurred, a hidden muted copy plays ahead at 2x,
  its frames go through the existing image models, and a moment opens only after it was allowed. Failures stay blurred.
- **Why not filter the video bytes in the proxy:** YouTube and similar players use private stream formats, blocked
  parts would need re-encoding, and the Oracle host has two ARM cores. It remains the option for native apps, which
  never run the page script and are therefore NOT covered.
- **Rejected:** checking only the visible picture (a new scene shows before its answer returns; kept as fallback);
  jumping the hidden copy from sample to sample (slower than real time on real sites); playing it above 2x (WebKit
  then shows only key frames of a file); 640 px frames (missed a small figure that 960 px caught, 17 test photos);
  CSP nonces (a cached page would stop matching, hashes do not).

## 2026-12-24: Video filtering for web pages is live (release 20261224-v8-video, approved by the owner)

- **Choice:** video frames use their own relay connection (`RelayPool.inspect_frame`), at most two at a time, as part
  of the newest screen.
- **Rejected:** sending frames through the shared image pool. Its places are counted, so a full page plus a video would
  turn images into placeholders, and unique frames would push the page's images out of the answer cache.

## 2026-12-24: Video in native apps, filtered in the file itself (release 20261224-v9-app-video, staged, NOT live)

- **Choice:** a loopback service (`server/pureline-video-apps`) fetches the media, judges sampled pictures and
  releases bytes only up to the last allowed one. Blocked parts are hidden in place, at the same size, by rewriting the
  slices (flat or frozen picture). No re-encoding; offsets, ranges and playlists stay valid. H.264 and H.265 in MP4,
  fragmented MP4 and MPEG-TS.
- **Failures hide.** Formats it cannot read yet pass as before and are counted: VP9, AV1, protected (DRM) video, and
  the private container of the YouTube app. Apps that refuse our certificate are not seen by the server at all.
- **Known gap:** DASH segments whose header the service never saw are refused, so such a video does not play.
- **Web pages** pass both this and the page guard; an app can show its own HTML that never got the page script. Cost:
  a page video opened after about 8 s instead of 5 s in one measurement.
- **Rejected:** re-encoding (two ARM cores); blocking video apps (the owner refused it as a solution); decoding inside
  the proxy process (would slow images and share its memory limit).

## 2026-12-24: App video, additions after the first activation attempt (rolled back by itself)

- **Correction:** VP9 and AV1 are now hidden in place too, with small grey pictures (`still_blank.py`), and DASH
  segments find their header through the manifest. The gap and format notes in the previous entry are outdated.
- **Why activation failed:** the image filter reserved an image place for every app video request and turned it into a
  placeholder after 24 s. `media_route.py` now marks such requests before the image filter sees them.
- **Whole-video rule (owner's request, off by default):** `video-policy.json` closes a video once enough judged moments
  were blocked. The part shown before the threshold was reached has already been seen. Not yet applied to the web page
  script, and meant to become a per-customer setting.
- **Hardware is not a design limit** (owner): the current server is for testing only.

## 2026-12-24: YouTube's private format is filtered in place

- YouTube answers one POST with parts of several files mixed together (UMP). `ump.py` sends every video part through the
  MP4 or WebM cleaner and returns the same number of bytes in the same order; encrypted or unknown media is refused.
- Checked on real traffic of the YouTube web player, not yet on the iPad app, whose requests may differ or refuse our
  certificate. Pages keep using the page guard; only requests without browser headers take this path.
- WebM inside YouTube's format is covered. Ordinary WebM files in apps are still not filtered.

## 2026-12-24: The whole-video rule also covers web pages

- Same file and default (off) as for apps. The server sends the rule with each verdict and the page script counts, since
  only the page knows which video a picture belongs to. The hidden look-ahead copy often reaches the limit before the
  viewer does. The count starts again when the page is reloaded; nothing about videos is stored on the server.

## 2026-12-24: App video release activated

- `20261224-v9-app-video` is live since 17:15 UTC, with the owner's approval, and includes YouTube's format, the relay
  restart fix and the whole-video rule (off). The production suite passed. Not yet checked on the owner's iPad.

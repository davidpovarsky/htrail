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

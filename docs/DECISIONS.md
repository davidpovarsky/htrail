# Decisions

Append-only. Major product and architecture choices, with the alternatives that were ruled out.

## 2026-12-24: The app opens on a quiet household home screen

- **Decision (owner):** the home screen is organised around the people in the household, in a quiet native look (system lists, one green accent, light and dark).
- **Rejected:** keeping the developer-style connection form as the first screen; a large on/off "shield" screen without people; a playful family look. Reasons beyond the owner's preference: not recorded.
- **"Filtering is on" needs evidence.** `PurelineDeviceSummary` says "on" only after a fresh answer from the filter. A connected VPN alone is shown as checking or not confirmed.
- **People, levels and per-app choices are not in shipped builds.** The server has one policy and no customer accounts, so the controls would change nothing. `PurelineHousehold` is nil outside DEBUG; rejected: showing disabled or simulated controls to customers.
- **The connection screen is kept, not deleted.** Profiles, certificates and on-device mode are reached from "Connection settings". The inherited capture and API tools are DEBUG only.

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

## 2026-12-24: SigLIP 2 instead of MobileCLIP2 (separate engine, NOT live, activation needs the owner's approval)

- **Choice:** Google SigLIP 2 base patch16-224 (Apache-2.0), 108 prompts averaged over four picture styles. A person is
  hidden when "woman" beats both "man" and "not a person" by a cosine margin of 0.002. If no person or face is found,
  the whole picture is judged; before, nothing was. The rest of the pipeline and the answer format are unchanged.
- **Why:** MobileCLIP2 weights are for research only, which blocks selling.
- **Measured, full pipeline, 620 labelled pictures (309 to hide, 311 to allow):** 5 missed and 10 wrongly hidden; the
  current engine 17 and 16. The margin was chosen on these same pictures (0.0015 to 0.004 gave the same misses), so
  expect somewhat worse on new ones. Five of the 10 wrong ones come from NudeNet alone.
- **Moving pictures:** 240 of the same labelled pictures as moving, compressed 640x360 video, three frames each: 4 of
  360 forbidden frames shown and 12 of 360 allowed ones hidden; the current engine 18 and 21.
- **Speed:** a set of 120 pictures took 3.6 s instead of 3.2 s, engine only, mean of four runs each on the same GPU type.
- **Release:** `20261224-v10-siglip2`, staged on top of the live v9 with only the engine and release names changed. All
  server checks passed on the side; the way back is v9 with the old engine.
- **Rejected:** a softmax over the four classes ("uncertain" took the score of clear women); SigLIP 2 base-384,
  large-384 and so400m-384 (3 to 16 times slower, no clear gain on 620 pictures); PE-Core B16 (more wrong blocks on
  the 152-picture set).
- **Open:** NudeNet's weights declare AGPL-3.0 and still need a replacement or a licence before selling. Freepik,
  Falconsai and Marqo were tried and caught at most 2 of the 15 pictures NudeNet reacts to.

## 2026-12-24: SigLIP 2 release activated

- `20261224-v10-siglip2` went live at 17:24 UTC with the owner's approval; the production checks passed. Undo with that
  release's `rollback.py` on the server (returns to v9 with MobileCLIP2).

## 2026-12-24: Pictures written into the page are judged through the page script (NOT live, needs the owner's approval)

- **Problem:** Google Images writes its first thumbnails (59 on one page) into the page as `data:` text. The filter only
  judged image files, so they were shown until Google swapped them for files, which were then blocked.
- **Choice:** the script already added for video greys out `data:` and `blob:` pictures from the first paint and shows
  each one only after the server allowed it. A blocked one is really replaced, so a long press does not reveal it.
- **Rejected:** rewriting them on the server. The page would have to wait for every verdict before the rest of it could
  pass, and pictures built in the browser (`blob:`) would still not be seen.
- **Rejected:** a blur as the waiting cover; a test page with 60 thumbnails became very slow in Safari's engine.
- **Release:** `20261224-v11-embedded-images`, staged on top of the live v10. Checked on a real Bing page in Safari's engine;
  Google answered the test browser with its robot check, so its page and the iPad are still open.
- **Also fixed:** pages on HTTP/1.1 that start with tiny packets came out blank, in every release since v8.

## 2026-12-24: Judged images are remembered on disk, for all users (release 20261224-v12-image-memory, NOT live)

- **Before:** answers were already shared by all users, but only in memory: 1024 images, one hour, lost at every
  restart and release. The configured SQLite path was never used.
- **Choice:** `server/pureline-verdict-cache` keeps the answer and, for a hidden image, its blurred copy. The key is the
  exact bytes, the declared type and a fingerprint that the GPU computes from its models, thresholds, prompts and code.
  Another engine never finds old answers; going back to an engine finds its own again. 512 MB, 90 days without use.
- **Privacy:** no address, site, user or time, only the last day of use. Names are keyed hashes and content is encrypted
  with a key that needs the original image. Whoever holds the disk, the secret file AND a copy of an image can still
  learn that someone here received that image. Failures are never stored, and a changed row counts as unknown.
- NetFree works the same way according to its wiki: by content and not by address, once for everyone, and a resized
  copy counts as a new image.
- **Rejected:** remembering by address (the same address can later serve another image); matching similar images
  (a near match could open a forbidden one); storing blurred copies unencrypted.
- **When customers get different strictness levels**, the level must become part of the key.
## 2026-12-24: Embedded pictures release activated

- `20261224-v11-embedded-images` is live since 18:57 UTC with the owner's approval; the production checks passed. Undo with that
  release's `rollback.py` on the server (returns to v10). Not yet checked on the owner's iPad.

## 2026-12-24: Image memory release activated

- `20261224-v12-image-memory` went live at 19:14 UTC with the owner's approval; the production checks passed. Undo with
  that release's `rollback.py` on the server (returns to v11). The next server release must start from this branch.
- Seen once, in the first second after the start: one GPU call ran into its 18 s limit and that image was replaced.
  Cause not recorded; the next 239 images were fine.

## 2026-12-24: Many devices, each with its own key and level (NOT live)

- **Before:** the server knows one key for everybody, imported by hand, and one filtering rule.
- **Choice:** `server/pureline-devices`. All devices join one WireGuard interface in the kernel, and it passes them to the
  proxy's TUN mode. Customer, then person, then device; the level belongs to the person. A device creates its own key and
  joins with a one-time code, on every system in the same way.
- **Rejected:** the proxy's own WireGuard server. It does not check which inner address a device uses, so one device could
  pose as another and get its level, and a new device needs a restart that disconnects everybody.
- **Rejected:** a separate port and server for each device inside the proxy; it grows badly and opens a port per customer.
- **Levels:** only full filtering, no filtering and blocked. Low and medium are refused until the owner decides what they hide.
  A person without filtering is passed through without opening their encryption.
- **Devices cannot reach** the server itself, its containers, private networks or each other.
- **Before a release:** the proxy service hides `/dev/net/tun` (`PrivateDevices=yes`) and must be allowed to use it;
  the join service needs HTTPS and customer login before it is opened; the existing iPad has to join again.

## 2026-12-24: A separate small Mac app (macapp/, not signed or released)

- **Choice:** its own project beside the iPhone app, sharing the connection, status and level files. One small window and a
  menu bar item. The Mac joins with a code, keeps its token in the keychain, and only sends traffic to the filtering server.
- **Rejected:** extending the older HTTrail Mac app; it is a developer tool with its own local proxy and another screen design.
- **"Filtering is on" is stricter than on iPhone:** it also needs a level that filters and an approved certificate.
- **The certificate is trusted for this user and for websites only**, and macOS itself asks the person for permission.
- **Joining needs HTTPS;** the address is empty until the owner opens the join service. Until then a connection file works.
- **Before a release:** a build signed with the Network Extension permission, and a check of the real tunnel. None was run yet.
- **Tests need a Mac with a signed-in screen** (`scaleway-mac`); over SSH without one, the test runner cannot start the app.

## 2026-12-25: The devices base works with the whole release and the real image engine (still NOT live)

- `check_images.py` ran all add-ons of release v12 behind the devices base, with 26 pictures over HTTPS per person, two
  people at once: full filtering hid 13 of 13 and left 13 of 13 unchanged; without filtering nothing was opened or changed;
  blocked got nothing; and with the engine gone, a placeholder came instead of the picture.
- The edited shutdown reporting also works in the WireGuard mode the live server uses today.
- **Order matters at start:** the proxy refuses to start before the relay answers, and until its image part is ready every
  picture gets a placeholder. A check that asks too early sees "replace"; that is not a fault.
- **Not covered:** real phones and computers, many people for hours, and video.
- Seen once in about 700 pictures: one took 29 seconds before it was judged correctly. Cause not recorded; the path to the
  GPU is the same as in the live release, where one slow call was seen too.
- **Plan for a release:** keep today's WireGuard port and add the new entrance beside it in the same proxy, so the iPad
  does not have to join again. Both entrances in one process were not tested yet.

## 2026-12-25: release v13 opens the entrance for new devices beside today's

- Both entrances run in one proxy process, so they share the engine, the cache and one set of rules. A second proxy was rejected: twice the memory, and two versions of the filter to keep equal.
- New devices use UDP 51822. 51820 stays the iPad's; 51821 is used by another service on the Tailscale address.
- The join address is public over HTTPS, with two paths only. Joining needs a one-time code (50 random bits, 15 minutes); everything else needs the device's own token. Managing people stays on the server (`manage.py`) until there is a customer login.
- The address is a nip.io name for testing. A name of our own is needed before customers, because an app keeps the address it was built with.

## 2026-12-25: Calibrated SigLIP 2 multi-detector fusion, NudeNet gating, and SVG/zstd/JXL transport fixes (NOT live)

- **Measured on 1,600 blindly labelled real-web images across 63 sites (8 balanced groups):** live `v12` SigLIP 2 had
  19 misses (`4.44%`), 61 false blocks (`6.21%`), and 37 format/decode replacements (`22` `SVG`, `15` `image/jxl`), plus
  `unsupported-content-encoding` on `zstd`-compressed responses. `NudeNet` caused `20/61` false blocks while adding `0`
  unique catches on `428` forbidden images.
- **Choice:** run `YuNet` head-and-shoulders alongside `YOLOX` (plus upper-body crops on large foreground boxes) so women
  standing beside or behind foreground men are caught; require stronger `woman` lead on small/low-confidence background
  fragments inside male crowds; gate `NudeNet` to high-confidence explicit nudity on person-present images (preserving
  male nudity protection while stopping food/logo/galaxy/shirtless-swimmer false blocks); add `calibration_extras`
  prompts for text screenshots, book covers, and rear-view male crowds; add bounded `zstd` HTTP decoding, strip
  `image/jxl` from `Accept` (with magic-byte MIME sniffing), allow `ico`/`bmp`, and expand static `SVG` support
  (`data-*`/`aria-*`, passive `var()`, `<mask>`/`<filter>`, standalone `<symbol>` sprites, safe W3C `DOCTYPE`).
  Result on the 1,582 decodable benchmark images (`strict` default): **13 misses (`3.04%`)** and **12 false blocks
  (`1.22%`)** (`98.23%` unambiguous accuracy; `medium`: `15` misses / `8` false blocks, `98.37%`); static `SVG`
  rejections dropped from `22` to `3` dynamic/animated files. Five named levels (`ultra_strict`, `strict_plus`,
  `strict`, `medium`, `light`) are configured in `gpu.toml` (which is hashed into `ENGINE` for `VerdictStore`).
- **Rejected:** fine-tuning a 768-dim linear probe directly on the 1,600-image benchmark (`5`-fold site-disjoint CV
  showed `37–41` out-of-fold errors vs `25` with semantic multi-detector calibration); synthetic `2x2` quadrant crops on
  every image (added false blocks on partial male shoulders/objects); shifting the whole `man` prototype aggressively
  toward rear-view crowds without relative-area gating (regressed small mixed-group photos).

## 2026-12-25: Naked men are recognised by SigLIP 2 itself (tested on a separate copy, NOT live)

- **Measured on 2,148 new pictures, labelled by eye before any answer was opened** (current engine against the calibrated
  one with this change, level `strict`): women missed 11 against 8 of 495, nudity missed 50 against 17 of 138, false blocks
  110 against 50 of 1,244. The first calibrated version missed slightly more nudity than the current engine.
- **Choice:** the embedding of every crop is also compared with texts about nudity and with ordinary texts. The picture is
  hidden when a nudity text leads by 0.03, or by 0.02 together with a faint NudeNet sign. It costs no extra model run.
  The margins were chosen on 1,908 of the pictures. On the 240 that were not used, nudity caught rose from 9 to 17 of 27,
  and no dressed person, boxer, wrestler or swimmer was hidden by this rule.
- **Still missed:** mostly statues, and some art and old photographs of men.
- **Cost:** a picture takes about 0.3 s instead of 0.23 s (median over the network), because more crops are examined.
- **Rejected:** lowering NudeNet's thresholds (it sees nothing in most paintings and drawings, and hides swimmers);
  one averaged "nude" text instead of the closest one (caught clearly less at the same number of false blocks).

## 2026-12-25: The calibrated engine is live as v14; groups are judged at least as strictly as in v13

- **Live** since 12:30 UTC as release `20261225-v14-accuracy`, level `strict`, on its own engine app. Going back needs the
  release `20261225-v13-devices` on disk (the device entrance also still runs from it) and that release's engine app.
- **Why the extra rule:** three sets of new crowd pictures in a row, labelled before any answer was opened, each showed
  women, mostly from behind, whom v13 hides. The calibration texts move every person towards a man.
- **Choice:** with three or more people in the picture, every body is also scored with v13's texts, on the same embedding.
  If v13 would have taken one for a woman, the picture is hidden. Again 12 people are examined instead of 10: in 42 of 96
  large crowds a body that looked like a woman was number 11 or 12. A fourth unseen set of 98 pictures then passed.
- **Measured on all 2,468 labelled pictures** (v13 against v14): nudity hidden 88 against 123 of 138, ordinary pictures
  hidden by mistake 110 against 73 of 1,244, single women hidden 484 against 488 of 495. Engine time per picture, median
  0.11 against 0.20 s. In the 621 pictures of three or more people nobody v13 took for a woman is shown.
- **Known limits:** two pictures of women and three with nudity outside groups are hidden by v13 and shown by v14, and
  both miss the women in two of the 98 last group pictures.
- **Rejected:** lowering the limits for people in groups one by one. Each step fixed the pictures it was made for, and the
  next unseen set failed again.

## 2026-12-25: The opening: one line closes the shield

- **What:** On a full launch one line comes down both sides of the shield, closes, and the check mark is drawn in it.
  0.9 s, with the launch screen in the same colour. A tap skips it. With Reduce Motion the finished picture only fades
  in.
- **Why:** Owner request: an opening that suits each app, as in Nook (2026-12-25).
- **Not played:** on return from the background; in a second window; when a link, a widget, a notification or a shortcut
  opened the app (then only the launch colour stays until it is ready); when tests launch the app with arguments, unless
  `-AppOpening` is one of them.
- **Why this way:** a window of its own leaves the app's screens untouched, and Core Animation keeps moving while the
  app's own preparation holds the main thread, where a SwiftUI animation would stand still. The movement starts at
  `willEnterForeground`, because some apps begin that work before `didActivate`.
- **If undone:** also return the launch screen to the system background, or it keeps the opening's colour.
- **Where:** `AppOpening.swift` (the same file in every iTorah app), `AppOpeningArt+Pureline.swift`, two lines in
  `HTTrailiOSApp`.

## 2026-12-26: Release v15 is live: what is judged in SVG files, and Windows Update passes unopened

- **Live** since 18:20 UTC as `20261225-v15-pages`. Going back needs `20261225-v14-accuracy` and its engine app; the device
  entrance still runs from `20261225-v13-devices`.
- **SVG:** every icon of a collection is drawn side by side and judged, and white parts are drawn on grey. Before, a
  collection inside `<defs>` was judged as a blank picture and let through. A file with blend modes is shown as the drawing
  that was judged, because our renderer ignores blending.
- **Windows Update:** 11 exact addresses pass unopened. Microsoft pins them, so Windows accepts no certificate of ours.
- **Rejected:** trusting Microsoft's private root on the server (Windows would still refuse us); opening whole Microsoft
  domains (pages and store pictures live there too); letting fonts and scripts skip the image check by what the request
  says about itself (an app can write anything there). They got places of their own to be read in instead.

## 2026-12-26: The proxy's Python environment is replaced, never changed in place

- **Live** since 18:43 UTC: `/srv/pureline-poc/.venv-20261226`, which differs from `.venv` only in Brotli 1.2.1. The old
  decoder could be made to write outside its buffer by any website (CVE-2026-111497).
- `switch_environment.py` changes the path in the service, restarts only the proxy, and goes back by itself if a check fails.
- mitmproxy 12.2.3 declares Brotli <=1.2.0 but works with 1.2.1. An ordinary reinstall would bring the old decoder back;
  the `brotli_decoder` test then fails.
- **Rejected for this urgent fix:** mitmproxy 12.3.2, which asks for 1.2.1 itself, because it changes far more than the decoder.

## 2026-12-26: Release v16 is live: Pillow 13, and Windows' numbered update servers

- **Live** since 20:06 UTC as `20261226-v16-updates`, with the engine app `pureline-siglip2-private-t4-updates-20261226`.
  Going back needs `20261225-v15-pages`, its engine app, `.venv-20261226` and `video-gate/venv-1`.
- **Pillow 13** in the proxy, the video service and the engine, which opens every picture itself. It decodes the same, but
  shrinks pictures very slightly differently: of 2,148 pictures 3 decisions changed, all from shown to blurred.
- The engine's library list is `server/pureline-siglip2/requirements-gpu.lock`; before, it was only on the server.
- **Windows Update** also uses numbered servers (`tas02`). Everything under `cws.update.microsoft.com` and
  `sls.update.microsoft.com` passes unopened, and the known ones are also named, so that their addresses are ready in advance.
- **Rejected:** a family rule alone, because the first connection to a name nobody looked up before fails.
- The engine sleeps after 45 seconds without pictures and needs about 10 seconds to wake up. Not changed here.

## 2026-12-26: Choices for apps that cannot be filtered (not live)

- A family manager can set a person's choice locally. Otherwise each device can decide only for itself. Keep the
  device value underneath the person's setting so that removing the latter restores it. The proxy reads levels and
  choices together, keeps the last complete snapshot on error and disconnects devices whose effective policy changed.
- Assign exact reviewed rules to one app each. A suffix reference (`*.example.org`) includes the domain itself, but a
  more specific policy entry decides separately. Stream references can cover a whole stream or individual mail hosts.
  Shared sign-in, operating system services and infrastructure keep their existing policy.
- **Rejected** a device token that can change the whole family, a global compatibility toggle, and inferring app
  identity from a shared IP. None separates people and programs safely. Refusing all traffic at an adaptive host
  would also take away its filtered website. Opening without a DNS match would trust a name supplied by the client.
  On a shared raw address and port the protocol cannot tell providers apart, so an explicit block wins.

## 2026-12-27: Owner decision on apps awaiting a choice (not live)

- Store the default per device at enrollment. Only a client that sends `"app_choices": true` can offer the user
  a way to open an app, so only those enrollments start with `block`. Existing devices, older clients and imported
  WireGuard connections keep the previous routing. System entries are outside this default.
- Resolve the person's choice first, then the device's choice, then its default. Keep an unanswered choice null
  in the API. Clearing a device choice restores its own default. A failed read preserves the last complete snapshot.
  Without a trusted snapshot the proxy refuses registry devices.
- **Rejected** a date cutoff, which cannot identify a capable client, and a default shared by a whole person,
  whose devices can have different versions. Saving a block for every app would hide which choices are still pending.

## 2026-12-27: Keep the app API in step with enforcement (not live)

- Release the proxy, then enrollment, then the two public routes. Reverse that order on rollback.
  [Release checks and rollback](../server/pureline-devices/README.md#releasing-app-choices) require a matching
  runtime manifest and a working choice reader. A healthy v16 proxy alone cannot enforce these settings.
- Exclude shared sign-in endpoints even when an app has no other eligible host. For mail, remember old addresses
  only as grounds to refuse. One provider's DNS expiry cannot open a stream through a second provider.
- **Rejected** recreating missing choice tables, which silently drops manager blocks, and reloading all app
  rows on every change. Version counters in the same SQLite transaction identify whose choices need rereading.

## 2026-12-27: Engine changes and recovery of remembered pictures (NOT live)

- Keep the exact encrypted store. Start a new generation of memory entries and shared requests when the relay
  reports an engine change. A switch learned during a disk lookup invalidates that lookup. Old disk rows remain
  usable by their own engine after rollback. Embedded pictures share work by the bytes of the submitted JPEG.
- Reject expired rows even between maintenance passes. Remove a bad row only while its contents and day still
  match the failed lookup. Choose eviction victims inside the same transaction that deletes them.
- **Rejected** testing engine isolation only after clearing RAM. The old test passed while the running pool could
  still reuse an obsolete answer. Clearing RAM alone would also leave older in-flight work able to repopulate it.
- **Rejected** overwriting every existing disk row or deleting by name alone after a failed read. Either can erase
  a concurrent repair. The extra size check on overflow costs a scan but protects a peer's completed trim.
- **Rejected** using a URL or a visual match to grant access. Different pictures in the private comparison shared
  even identical perceptual hashes. Genuine copies can remove or add the very content that determines a decision.
  Any experiment carrying a hide to smaller copies stays offline until the owner changes the existing decision.

## 2026-12-27: Video recovery, MP4 delivery and H.265 concealment (NOT live)

- A page slot now has a 25 s transport deadline around fetch and body consumption, allowing for the existing 20 s
  server budget. A live approval gets one 700 ms refresh interval after refresh becomes due. A missing answer
  then leaves the viewer blurred. A still-needed failed group can retry its original snapshot after 5 s.
  Rejected keeping a stale allow until a reply arrives, reopening a failed cell from a different picture, and
  retrying all historical cells. The last option would retain frames and crowd out current work.
- At MP4 EOF, send the same final prefixes as during streaming while later verdicts are pending. Leave the
  optional whole-video path unchanged. Rejected waiting for every verdict on short files because the initial
  picture could wait on an unrelated failure. Rejected releasing speculative frames or increasing engine
  concurrency. Earlier delivery helps startup but can move a wait into playback on an unbuffered client.
- In H.265 concealment, inherited temporal motion moved previously approved edges across the replacement.
  Disable temporal prediction and omit the collocated reference bits it controls. Reject an oversize rewrite.
  Rejected loosening the pixel tolerance or copying an original oversize slice through.
- Keep the cross-origin scout, two-layer routing and sampling policy unchanged pending separate review.
  Removing a layer loses coverage, and increasing the picture interval can miss even more short scenes.

## 2026-12-27: Review repeated refusals without a browsing history (NOT live)

- Count distinct connections within 120 seconds on a single device and host. Two certificate alerts qualify.
  Count silent disconnects separately and require five with no successful handshake on that device in the
  last day. Reject combining spare connections with an alert or using the more permissive rule for named apps.
- The optional diagnostics file holds only the host, first and last UTC dates, refusal count up to 128,
  device count (1, 2 or 3+), latest qualifying kind and whether any device also succeeded. Keep at most
  256 names and expire them 30 days after the last refusal. Success cannot extend retention.
- Keep device addresses and connection IDs only in bounded memory. After restart the saved distinct count is
  a lower bound until the process observes more distinct devices. Reject persistent hashes or adding counts
  across restarts, which would respectively create tracking identifiers or double-count returning devices.
- A background writer replaces the private file under a directory lock shared with the owner tool.
  Reject per-connection writes or putting host names into counters, logs or health responses.

## 2026-12-27: Owner approval only permits adaptive inspection (NOT live)

- As root in the active release, run `python3 -B refused_addresses.py list`, `approve HOST`, `dismiss HOST`
  or `withdraw HOST`. Dismiss removes the summary. Withdrawal removes the permission. The proxy polls
  `/etc/pureline-approved-addresses.json` every second, independently of diagnostics. Each approval has a
  fresh random identifier so even a withdrawal followed immediately by reapproval clears earlier learning.
- Allow up to 128 exact names outside existing rules, shared domains and protected media or web clients.
  Reject the whole approval file if any entry or ownership check fails. Keep the base policy and its version
  separate so a policy update, rollback or broken file cannot retain an obsolete exception.
- An approved address has no app catalog entry and no choice that a device or manager can grant.
  With `pureline_block_undecided` it stays inspected, including after earlier learning. Reject treating it
  as a system service exempt from that default. Otherwise the usual TCP/443 and public DNS checks apply,
  and only that device's own repeated failures can open that exact host for one day.
- Reject automatic approval and global passthrough. A deliberate refusal or a damaged diagnostics file
  must never grant access to another device. Withdrawal clears cached and pending decisions for future connections.

## 2026-12-27: Switch enrollment after the proxy passes and recover a matched pair (NOT live)

- V20 uses its own `open_choices.py` and the staged public hostname. Check both unauthenticated app routes
  through the helper and require a 401 on local and public GET before declaring success. Reject relying
  on active units, a healthy proxy or the device route alone. They all passed with v18 enrollment on v19.
- Save the actual original join unit and record its release. During either rollback, restore the saved public
  block if opening started and stop enrollment across the proxy switch. Restore the v19 join executable with
  the original arguments, then verify both app endpoints. Reject blindly restoring a mismatched v18 unit
  or relaxing the manifest comparison. The saved public block may already expose choices.

## 2026-12-27: Share refusal history only for ChatGPT file uploads (NOT live)

- The winning adaptive suffix for `oaiusercontent.com` and its matching exact entry
  `files.oaiusercontent.com` use one learning key per device. Check each actual name against its own
  current DNS answers and app choice before learning or passing traffic. A ChatGPT block takes priority.
  Reject pooling every suffix, any shared domain, or the addresses returned by DNS.
- A successful inspected TCP/443 handshake on any member resets that device's pending family failures,
  even if the proxy has yet to learn that name's DNS binding. Success can only make learning stricter.
  For a day after success, require five consecutive silent drops instead of three. Two certificate alerts
  qualify independently. All qualifying attempts must be distinct and within the same two-minute window.
- Reject a day-long veto after a browser success because an app on the same device may still refuse the
  certificate. Reject counting spare drops across successful loads. The proxy cannot distinguish a browser
  from the app if the browser itself meets a refusal threshold. The resulting day of uninspected access
  covers that device's file family, including its browser.

## 2026-12-27: Bound serialized summaries and validate owner output (NOT live)

- Keep both the row caps and a 128 KiB encoded byte cap before writing. Reject relying on row counts alone
  because a future schema change could produce a file the reader refuses.
- Validate every row before displaying any of them. Reject nonprinting command arguments and escape
  exception text. Reject relying on host validation alone because the argument parser can report an error first.

## 2026-12-27: Accept Apple's own network for private-root services on a DNS miss (NOT live)

- Keep the normal binding check first and request a fresh DNS answer on a miss. Only the winning
  opaque entries of `apple-private-root` qualify, including the reviewed `ess.apple.com` and
  `push.apple.com` suffixes. Require public TCP/443 endpoints inside 17.0.0.0/8 for the fallback.
  Check the original destination and any peer separately. A connected socket needs a known peer.
- This permits uninspected TLS to any public Apple address in that block when the client presents a
  qualifying name, even if the address serves a different Apple service. Apple owns the block, so a
  false name still reaches only Apple. The network check cannot establish which service answers.
  Private Relay names remain denied. The proxy learns no new binding or adaptive exception from this.
- Reject hard-coding the two observed addresses because answers rotate. Reject granting the fallback
  to every Apple name or every opaque rule, or treating a match at one endpoint as proof of the other.

## 2026-12-27: Distinguish a silent refusal from an early close (NOT live)

- A downstream `unknown_ca` or `certificate_rejected` opens a bound adaptive route for one device
  for 24 hours. Most observed failures had no alert. Reject treating every close as a refusal.
  In pinned mitmproxy 12.2.3 the client layer drains the OpenSSL output BIO into send commands
  before reporting a disconnect. Require a full, non-resumed TLS 1.2 server flight through ServerDone
  or TLS 1.3 through the server Finished message, a certificate and an empty output BIO. Selecting
  a certificate alone proves too little. This establishes handoff to the transport, not delivery.
  Ignore known early closes. Where evidence is unavailable keep the old repeat threshold.
- Someone leaving a page at that moment, including a browser abandoning a spare connection, can
  open a listed host for their device for an hour if it has no success in the last day. This covers
  the reviewed ChatGPT file family together. A later qualifying refusal after expiry during the
  first day gives a day, as does an alert during the hour. Success resets the streak. After success
  exact entries and that family need five distinct silent closes in two minutes. Other suffixes
  still cannot open silently after success. Unknown hosts retain the separate review thresholds.
- Reject a day for one silent close. An app and a browser can produce the same evidence. Picture,
  video and webmail sites stay out of the adaptive list because passing their encrypted traffic
  through would hide that content from inspection. Keep the explicit protected-host tests.

## 2026-12-27: Persist only active openings, bound to the enrollment (NOT live)

- The registry normally assigns a tunnel address by indexing the network with an increasing device
  row ID. A restore can reuse both. Include the ID and a separate digest derived from the random
  enrollment token digest in the in-memory device key. Disconnect old clients when enrollment changes.
  Reject address-only identity for registered devices. Legacy WireGuard retains its source address.
- Use HMAC-SHA256 over the policy identity, approval generation, host or family and device key.
  Authenticate the entire set including expiries and the one-hour marker. Reject plain hashes since
  the catalog and address range are easy to enumerate. Protect the separate random key as carefully
  as the cache. Possession of both allows testing candidate identities.
- `PURELINE_OPENINGS_PATH` selects the file and its sibling with `.key` appended. Both are private
  0600 files replaced atomically without following links. Limit the cache to 512 openings. Read and
  write off the event loop, combining bursts and flushing at orderly shutdown. A crash can lose the
  latest updates. Unset paths use RAM only. A broken file or key starts empty. Loopback release probes
  start fresh on restart.
- Check the current rule, app choice and destination before looking up an opening. A changed approval
  token invalidates old entries even after reapproval. Reject persisting a device history. Successes,
  pending counts and the memory of an expired hour stay in RAM. A restart drops expired openings, so
  a new silent close after such a restart can receive another hour. A restart also clears the success
  window. An active opening keeps only its remaining time.

## 2026-12-27: Approve companies while learning refusals per address (NOT live)

- The owner now reviews a company domain once. The bundled list covers 22 companies using domains
  from the existing app, service and Cloudflare lists. Apple covers `apple.com`, `icloud.com`,
  `apple-cloudkit.com` and `cdn-apple.com`. Do not scrape Apple's published list.
- Use a whole-label match for unlisted subdomains. Reject deriving ownership from every suffix in
  a vendor feed. Some entries describe analytics, hosting, sign-in or payment services for many apps.
  Do not expand shared domains, shops, social networks or media services. Leave mixed-use domains
  such as GitHub, Dropbox and Notion's hosted pages to their existing rules. Keep existing reviewed
  endpoints for excluded companies separate from eligibility for new addresses.
- `refused_addresses.py approve example.com` grants eligibility to subdomains. `approve api.example.com`
  retains exact-host scope. The explicit family marker prevents old approval files from growing
  into company-wide approvals. Use two-label company domains only and reject known shared suffixes.
  The owner must verify company ownership. Withdrawing the domain invalidates learned entries for
  its subdomains even if the owner approves it again between reloads.
- Reject opening the company on one refusal. Every new host needs its own destination binding and
  refusal by that device. Only the reviewed ChatGPT upload family pools refusals. A selectable app's
  block wins. An explicit app open still requires a refusal for new family addresses. Apple and
  Stripe follow their system rules. Unknown owner-approved families stay inspected when undecided
  apps are blocked. No eligible family host needs a new pending entry.
- Keep bare and www addresses, known media and webmail filtered, including Apple's media labels.
  An explicit inspect or deny rule wins. This cannot identify the contents of another encrypted
  endpoint. A picture served on another eligible company host can pass uninspected on a device
  that refused the certificate for that host. A browser can trigger the same temporary opening.

## 2026-12-27: Separate the root catalog refresh from proxy routing (NOT live)

- A daily systemd timer runs the updater as root with the existing Resource Library configuration.
  Use one HTTPS origin, no redirects, at most 40 pages and 16 MiB total. Keep credentials out of
  proxy configuration, errors and status. The proxy reads only the root-owned `hosts.json` under
  `/var/lib/pureline-catalog`. The owner command also reads the private `status.json` there.
- Require the reviewed IDs to remain marked. Display other marked apps for review only. Filter
  candidates before comparing distinct addresses with the previous accepted set or the shipped
  baseline. Reject incomplete or oversized answers, more than one third missing or over 100 new
  addresses. Replace the file atomically only on success. An absent or unsafe runtime file uses
  shipped policy. The proxy reloads in the existing background policy reader.
- Reject importing new suffixes or letting the API select a routing mode. New addresses are exact,
  adaptive and subject to the corresponding block even if the owner previously approved the address.
  Preserve curated entries and suppress withdrawn catalog-only endpoints. Changes to effective policy
  invalidate prior learning just as a policy replacement does.
- Reject enabling the timer before the proxy and local and public join checks pass. Back up both
  units and their states before installation. Rollback restores the prior proxy and join pair and
  reinstates previous scheduling or removes the new units. Refresh failure leaves the last good
  addresses in use and is visible to the owner without affecting connections.

## 2026-12-27 — Preserve image evidence while reducing repeated work (not live)

- Reuse only exact inputs within a single frame. A body covering the whole frame can use the same successful
  NudeNet detector boxes. The original adapter still produces distinct IDs and coordinates. Keep the original
  decoded pixels through rewrite and the same dimensions, resampling, normalization and precision for all models.
- Keep the fixed single-crop FP32 export by default. Test copies can select per-picture batching or FP16.
  Both changed scores locally, even though no action changed on the small experimental sample.
- Rejected stopping after the first blocking reason because later evidence and errors would disappear.
  Smaller detector resolutions can move boxes. Cross-picture model batches can delay a request behind another
  picture and complicate cancellation. Leave wake and idle settings alone until measured on a separate T4.

## 2026-12-27: Keep TLS state independent of release installation (NOT live)

- Activation creates `/srv/pureline-poc/tls-state` for `chatgpt-agent`. Open the directory without
  following links and require that owner on reuse. Keep the openings, separate HMAC key and pending
  refusal summaries private there. The owner tool uses the same default path. Diagnostics stay per release.
- Reject copying the files at activation or restoring a snapshot at rollback. Either can lose changes
  or bring back superseded state. A release that does not understand the files leaves them alone.
  Version 1 wraps each payload independently. Reject unknown versions, including on the final write.
  The opening still depends on the effective policy, enrollment, approval generation and expiry.
- The gateway release introduced the enrollment switch. The replacement in v21 accepts v20 or a stale
  v19 join unit, records the original and restores a v20 unit on either rollback path. Reject restoring
  a stale unit verbatim because the manifest check would hide app choices.

## 2026-12-27: Roll back the relay and picture engine together (NOT live)

- `20261227-v21-refused` uses `pureline-siglip2-private-t4-svg-20261227`. Keep the single-crop FP32
  build. Clear the batching and FP16 experiment flags from the release services.
- Reject replacing the old engine app or editing the v21 relay to point backward. Validate the
  previous relay command before saving it. Restoring the v20 gateway command runs its own relay,
  which selects `pureline-siglip2-private-t4-updates-20261226`.

## 2026-12-27 — v21 release review and recovery (NOT live)

- Each activation prepares an independent private backup. Check the SQLite copy and prepare
  replacement files on the target filesystems before stopping anything. Sync the completion
  marker last. Reusing a release directory lost intervening edits. Creating temporary files
  during rollback could fail after enrollment stopped. Caddy needs its original bind-mounted
  inode, so check space first, write in place and restore the original bytes on a short write.
- Use the same attempt's recovery helper for automatic rollback and manual retry. Stop the
  refresh timer, job and join service before switching. Restore files independently, reload
  systemd, check new process IDs and release paths and restore prior scheduling and gate
  activity. Check the old release's own proxy manifest and app snapshot before joining.
  Waiting for public HTTPS or unrelated image health first could strand local enrollment.
  A failed step leaves an incomplete result and a command to retry that attempt.
- A credential-free app check can pass with enrollment missing. Also send a deliberately
  invalid key to POST `/v1/enroll` on loopback and public HTTPS in both directions. Require
  the exact service error. Reject spending a real enrollment code as an activation probe.
- The parent's enrollment directory and its protected recovery copy may contain device names.
  Removing names would make the parent's list ambiguous. This exception does not extend to
  diagnostics or learning files. Keep live registry changes on rollback. Reuse unchanged
  enrollment identities. Defer moving registry reads to a worker until identity freshness
  and disconnect ordering can be tested together.

## 2026-12-27 — Routing and private state after review (NOT live)

- An ECH cover name is insufficient evidence of the inner destination. Inspect even when
  the outer name has an opening. Treat dummy ECH extensions the same way since the proxy
  cannot distinguish them reliably. Keep the approved silent-close hour, ChatGPT file scope
  and Apple private-root network exception. None authorizes another device's adaptive opening.
- Keep the private refusal queue for owner review. Reject both removing the queue and keeping
  successful-use history. Any successful client handshake removes that host on the next
  worker flush and suppresses it across devices for a day. Suppression lives in RAM and
  ends on restart. Persisting suppression would itself record successful visits. Discard
  legacy successful rows, strip old flags, expire after 14 days even while idle and retry a
  bounded unpublished batch after I/O failure.
- Authenticate the wall-clock save time and remaining lifetime together. Discard backward
  clock movement and durations above one hour or one day as applicable. Older absolute
  expiries cannot prove either bound. A directory lock alone cannot prevent stale shutdown
  writes. Compare the loaded snapshot and key while holding that lock and skip a stale save.
- Retain family expansion for Apple, Anthropic, Tailscale, Capital One, myQ and Kolide.
  Exclude Monday, SurveyMonkey, Trello, Square, Evernote and Stripe from company-wide
  approval given the risk of public user material or commerce. Also drop DeepSeek, Mistral,
  1Password, Bitwarden, Todoist, Moovit, Southwest, Tesla, Uber and PayPal where sharing,
  browsing or commerce could not be ruled out offline. This narrows wildcard coverage.
  Existing reviewed endpoints remain separate. A retained company can still serve a picture
  on another address where that same device refused.
- A malformed name or a vanished application invalidates the whole refresh. Aggregate
  thresholds alone hid small losses. Keep runtime approval validation strict. Let the
  owner list and withdraw structurally valid conflicts independently of policy. Normalize
  ASCII case and one final dot, requiring ASCII A-labels for international names to avoid
  inconsistent Unicode conversion.

## 2026-12-27 — Engine identity and disk pressure (NOT live)

- Pin the app in the release manifest and the production fingerprint to the verified staging
  run. Observe every answer, including uncached video frames. Reject obsolete replies and
  change the generation used by both memory layers. Disk lookups remain fingerprint-specific.
  Waiting for the next picture miss could reuse an obsolete allow. Caching video frames
  would displace useful picture decisions.
- Keep logical row pruning and measure allocated SQLite, WAL and shared-memory bytes separately.
  A journal size limit controls retained space after resets. It cannot cap a live WAL.
  Below 700 MiB free, skip optional cache writes and continue reads. Sample on the worker at
  most once per minute. Reject synchronous disk checks per request or a disruptive full vacuum.

## 2026-12-27 — Use the visible TLS name even when ECH is present (NOT live)

This supersedes the ECH decision in the v21 review. Chrome, Cronet, Electron and WebView
can send a dummy GREASE extension on an ordinary handshake. The proxy cannot reliably
distinguish it from real ECH. Reject forcing inspection on every such connection because
a listed app could keep failing after the device had already refused the certificate.

Apply the existing rules to the visible outer name. Adaptive learning still requires
that device's own refusal and a destination bound to that name by DNS. The extension
grants no permission. Keep app blocks and deny rules. Reserve `cloudflare-ech.com` and
names with a separate `ech` token, including numbered variants, so a shared cover cannot
inherit permission from a company, catalogue or suffix. This naming convention can miss
a provider using an unrelated name and can exclude an ordinary service with that token.

On an unopened connection the proxy cannot verify the encrypted inner name or HTTP
authority. A different HTTP Host header inside TLS presents the same limitation even
without ECH. The DNS check limits the destination address but cannot distinguish sites
served by that address.

## 2026-12-27 — One active release switch and independent catalogue recovery (NOT live)

Keep proxy, relay, gate and enrollment together. If enrollment cannot be paused, leave
the running set in place. Inspect the running process command line because a manager
reload can change the command for the next start while the old process still runs.
Require matching proxy choices before starting enrollment. Reject making a catalogue
stop a prerequisite for the proxy alone. A failed scheduling step stays pending while
the previous release can serve devices.

Use one lock and atomically name the active attempt after preparing restore files and
before changing services. A complete backup alone cannot authorize a rollback. Retire
the attempt on success, reinstating the previous release's attempt if present. Keep
step results so retrying an external probe does not interrupt verified local services.
Recheck processes on resume because they can exit between attempts.

Keep failed refusal deletions in memory separately from the one-day suppression window.
Reject a durable list of successful hosts. A process loss during a disk outage can still
lose a pending deletion. For the optional verdict cache, supplement timed checks with
write volume, allocation growth including the WAL, and disk-full errors. Sampling on
the worker avoids a filesystem probe on every request and cannot reserve free space.

## 2026-12-27: Parent sign-in on the join host (NOT live)

- Map the verified provider and subject to a random Pureline account in the existing
  `customers.account` column. Keep identity and session tables in a second SQLite file.
  Reject a registry migration or storing provider IDs beside devices. V21 must still open the
  registry and session traffic must not trigger proxy policy reloads.
- Consume the browser-bound state before exchange. The temporary HttpOnly cookie supplies
  the server's S256 verifier. Only digests of that value, state and session tokens go to disk.
  Accept credentials only from the fixed iTorah HTTPS token endpoint. Check the response
  scope and lifetime against the access claims. The identity-only service issues no refresh
  grant and has no revocation endpoint. Refuse any response containing a refresh token.
  With a configured PEM also verify Ed25519. Otherwise verified TLS authenticates the response.
  Reject tokens supplied by browsers or apps and long-lived provider credentials. Pureline
  sessions are local, so provider logout or deletion alone cannot end them.
- **Replaced by [Family management inside Pureline](#family-management-inside-pureline-not-live).**
  Reject parent bearer sessions in apps. Use a restricted ten-minute browser session for one
  connection and an ordinary 30-day cookie for family management. A child receives a code or
  QR only. A URL fragment keeps the QR code out of HTTP requests. The app must confirm joining.
- Attach the registry to the account transaction. Serialize session checks, family ownership,
  capacity checks and changes, including spending a device session with its one code. Checking
  capacity only at code creation would allow two outstanding codes to claim the last slot.
  Reject moving people between accounts. An operator may adopt a manual household's person
  without reissuing device identities. Disable access without disconnecting filtered devices.
- Keep the site closed by default and require approval by default once configured. Forward
  only the listed methods and paths. Suppress Caddy access logs and handle upstream failures
  locally because a default error log can include a callback query even with access logs off.

## 2026-12-27: Bound join traffic and preserve the v21 fallback (NOT live)

- Keep the v21 public block and direct responses when account options are absent. A single
  expanded block would forward disabled routes and change device method handling. Activation
  must match the block to the join arguments, including during rollback.
- Track outstanding codes by a second, domain-separated hash of the stored digest. A new
  device alone cannot identify which code was spent. Avoid a registry migration so the v21
  proxy can keep reading the same file.
- Admit requests before creating threads. Under load, inspect buffered bytes without waiting
  for a sender. Waiting for a request line on the listener would stall every route.
- Run each bounded token exchange in a separate process. A thread with a timed wait would
  leave DNS or a trickling response running after the callback had returned. Keep the fixed
  HTTPS destination and pass exchange data through pipes only.

## 2026-12-27 — Four app video checks and cancellation at the gateway (NOT live)

- Try four FIFO places, matching the relay's four calls. On generated feeds, dropping abandoned work helped
  even at three. Four reduced waits further. Six and above bought less extra throughput, delayed page pictures
  and spent more time waiting inside the engine. The mixed relay trace alone cannot establish a live gain.
  Keep three as a gateway-only startup override. Keep the existing look-ahead, two decoders, pairing window,
  page waves, oldest pick and idle window.
- Reject visible-first ordering. The gateway has no playhead, even an oracle worsened concurrent playback,
  and reordering at the relay can overtake page pictures. Cancel queued work on a real disconnect only.
  Keep shared results and let a sent check finish under its place. Releasing it early could oversubscribe
  the relay. Hold the place through a short retry delay to bound traffic when a restart refuses calls.
- Use a bounded anonymous response history on the authenticated local health route. A fresh random key
  groups playlist siblings within the gateway process. Stage times may overlap. Never persist the history.

## 2026-12-27 — Record whole-video decisions when the picture check finishes (NOT live)

- With the optional rule enabled, register distinct video and moment pairs on the shared check.
  Apply its answer before waking callers. Account for a cached answer at lookup. Keep the existing
  policy thresholds and moment sets. Failed checks produce no decision.
- Supersedes keeping the request alive for this rule. Shielding the handler cannot prevent a
  failed response write, interrupted origin or cleaner exception from cancelling the waiter.
  The sent check already owns a place until completion and can update every interested video
  without retaining the HTTP handler. Drop unsent work when its last viewer leaves.

## 2026-12-27: Leaving a supervised device (NOT live)

A device token used to be enough to leave. The parent now removes a connected supervised device
from the account. Adults can use `free`. Reject a blanket ban because installed apps use DELETE
to undo an unfinished join. Remember the first observed handshake across restarts. Keep existing
people `free` until marked and test migration and rollback with v21 at registry version 1.

## 2026-12-27: Family management inside Pureline (NOT live)

The owner approved managing the family inside the app. This replaces “Reject parent bearer
sessions in apps” in the earlier parent sign-in decision. A separate private-browser sign-in
gives the parent 30 days for the family on their own device or ten minutes for one child’s device. The connection-only flow still
hands out one code. Waiting requests and approvals stay on the owner's website.

The earlier rejection kept a parent's access off a child's device, where a stored session could
turn filtering off. Its other parts stand: connecting a device still gives only one code, and the
app must confirm joining. What covers the risk now:

- On a child's device the app keeps nothing. The session lives in memory, for ten minutes at most,
  opens only that device's page, and ends when the app is left.
- On a parent's own device the 30-day session is in the keychain and opens only with Face ID or
  Touch ID, never with the device passcode. A new face or finger makes it unreadable.
- A session reaches only its own family. It cannot see or answer requests to manage, and closing,
  disabling or signing out everywhere ends it on the server.

Return to a same-origin page so form-action checks do not block the provider callback.
Only a one-use ticket goes into the app link. Bind it to the initiating app's verifier because
another app may receive the link. Reject putting a bearer token in a URL or reusing a browser
cookie as a bearer. Separate digest prefixes preserve this boundary on rollback. Use the same
session deletion and registry transactions so sign-out, account closure and filtering still apply.

### Version 2 — one enrolled device and recent sign-in (NOT live)

A short family-wide token would still let a child's device change filtering for everyone.
Bind `app-once` to the enrolled device at exchange, recheck its family on use and allow only
viewing it, removing it and signing out here. Reserve `app` for the parent's own device.
The browser asks before passing a ticket and keeps its family cookie separate.

A stored session alone must not switch off filtering, allow unsupervised removal or remove a
device. Use the same 600-second inclusive window as approvals, starting at the provider
callback. Waiting for consent or exchanging a ticket cannot extend it. Check ownership first
so an expired window reveals nothing about another household. Keep stricter settings and
unchanged values available throughout a family session.

### Version 2 — confirm the permission shown and protect join codes (NOT live)

A second sign-in in the same browser can replace a one-device permission with family access.
Require the public name from the displayed handoff on both buttons. A cookie alone cannot say
which permission the parent saw. On mismatch leave the newer sign-in untouched.

A join code can connect another device without filtering or with free removal. Require a recent
sign-in for either case and for changing a person's app choice to `open` or clearing it, since
clearing can restore a device's own exception. Compare the stored person choice so retries
remain safe. Count from callback even for the ten-minute connection flow. Reject times before it.
Roll back only to live v23. The earlier draft at `5e83032` gives scoped tokens family access.

### 2026-12-27 — Return target for the combined family release

The v26-family switch supersedes the v23 return above. Restore the live v24-muse release
(`cbc7861`) with its own join service and Caddy block, retaining both databases. The existing
release pair pins this target. A second selector could disagree with the saved recovery plan.

### 2026-12-27 — What a recent sign-in proves

Checked against iTorah's live code (`0a6b3ec`) with test accounts. A sign-in at most ten minutes old proves that a
browser was connected recently. **It does not prove that the parent is there:**

- Within ten minutes of an iTorah sign-in, the same browser signs in to Pureline again with one click and no password.
- Later iTorah asks again, but Google or GitHub may answer from their own open session without asking the person.
- Pureline counts from its callback, not from the real sign-in, so the two windows can add up to about twenty minutes.
- iTorah ignores `prompt=login` and `max_age` and sends no `auth_time`. Its 30-day session outlives signing out here.

A child with the parent's unlocked device, or on a shared family browser, may therefore turn filtering off. The check
stays because it is stricter than what serves today, where a 30-day website session is enough. It is not the protection
that version 2 above was meant to give. What should count as proof is the owner's decision and is still open. Until then
no app with family management goes out.

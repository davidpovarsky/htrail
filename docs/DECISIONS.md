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

## 2026-12-26: Devices divided between several proxy processes (NOT live)

- **Before:** one proxy process, so one processor core for everybody. In the load test it was full at 20-25 active readers,
  and a bigger server would not have helped.
- **Choice:** `tunnel.py --parts N`. The kernel gives each device, by its fixed address, to one of N processes. Apps,
  keys and the join service do not change, and with N=1 the network is the same as before.
- **Rejected:** dividing by connection. A device's level, its closed connections and the list of apps that refuse our
  certificate are kept inside one process, so a device must stay with one.
- **Rejected:** a WireGuard port for each process. The app would have to know about it, and N could not change later.
- **Found while testing:** without a mark on the answers too, the kernel's check of the way back drops all of them when
  `rp_filter` is on, as it is by default on Ubuntu.
- **Also fixed:** two proxies starting together could each keep a different key for the saved verdicts.
- **Limits:** a very busy device still has one core. The video judge and its places are shared by all.
- **Before a release:** services for the further processes, release scripts that know them, and the owner's yes. The live
  server has 2 cores that are already busy, so it gains only on a server with more cores.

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

## 2026-12-26: The iPad and Mac tunnel runs on GotaTun instead of the wireguard-go of 2023

- **Why:** Owner request: maintained and fully current infrastructure instead of the old engine. WireGuard's own Apple
  code had no change on its main branch since February 2023 and pulls a wireguard-go of that month.
- **Choice:** GotaTun 0.11.0 (December 2026, MPL-2.0). It is in active development at Mullvad, was audited in February
  2026, and carries Mullvad's own iOS app since version 2026.7.
- **WireGuardKit's Swift code stays.** It sets up the network, follows changes of network and translates addresses on
  IPv6-only networks. No maintained replacement with a suitable license was found. `Packages/PurelineTunnelEngine` offers
  it the same C functions as before.
- **Rejected:** only updating wireguard-go under the old code (current, but nobody maintains the Apple side of it);
  Partout (GPL or a paid license); AmneziaWG (brings Xray and many more dependencies); Mullvad's own wireguard-go fork
  (they left it for GotaTun); copying Mullvad's iOS code (GPL).
- **Kept on purpose:** a change of network keeps the session and the counters; a lost socket is replaced, never fatal.

## 2026-12-25: Windows app

- WireGuard's official embeddable service, not our own code around its driver: it also sets routes and name servers and blocks traffic outside the tunnel.
- A background service holds the membership, so filtering starts with the PC and the window needs no administrator rights. Any person signed in to the PC can turn filtering off, as on the other systems; a lock is a separate feature.
- WPF with the Windows 11 theme, not WinUI 3: the same look for this small window, one self-contained folder, and no extra runtime to install.
- The real connection is tested on a throwaway GitHub machine, because a tunnel on a PC in use would take over its browsing.

## 2026-12-25: Windows app, second round

- **Lock:** a code kept on the PC, not on the server: the server has no customer login yet. The way out of a forgotten code is
  removing the PC from the account, so there is no master code. Rejected: hiding from administrators; it does not work and looks like malware.
- **Updates** are signed with a key of our own besides the code signature, so whoever controls the download address cannot install
  anything. Each version has its own folder: replacing files in place would need the tunnel to stop, a gap in filtering.
- **Asking around the tunnel** happens in the tunnel's process, the only one WireGuard's firewall lets out. Rejected: stopping the
  tunnel for a moment to ask, which is a moment without filtering that somebody could cause on purpose.
- **Home network:** one added rule in WireGuard's source. Rejected: routes of 0.0.0.0/1 and 128.0.0.0/1, which open the home network
  but also switch off WireGuard's whole protection against traffic beside the tunnel.
- **Installer:** Inno Setup only unpacks; the app installs itself, because updates need the same steps without a person.
- **List of revoked certificates:** installed by the app. Ruled out first: that curl failed because only some addresses went through the
  tunnel; it failed the same way with all of them. Not chosen: an address of the list inside every certificate, which needs a server release.

## 2026-12-25: Android app

- WireGuard's official Android library in the app's own process, with Android's "Always-on VPN" for restarts, not our own background service: Android gives a running VPN what it needs.
- All apps go through the tunnel. Apps that refuse a person's certificate are not sent around the filter; which of them to open, if any, is a product decision.
- The app's own calls accept the system's certificates and the one it joined with, not every certificate installed on the device.

## 2026-12-25: Android apps that refuse the certificate get the screen check, as on iOS

- **Choice (owner):** the person picks the apps. Only those go around the tunnel, only while the screen check runs, and never for a blocked
  person. An accessibility service looks at their windows and covers people it would hide. Android 14 and newer.
- **Rejected:** opening such apps without a check, and leaving them closed.
- **Rejected:** recording the screen (MediaProjection): it asks again at every start and sees our own covers, so it would examine the cover.
- The judging runs on the phone, not on the server: pictures from inside private apps do not leave it.
- Same models and margins as the server's strict level, except NudeNet, whose licence (AGPL) does not suit an app that is sold.
- **Rejected:** the usual whole-matrix 8-bit model. On 150 real crops it changed about one decision in five; 8 bits in small blocks is the replacement.
- **Lock:** a code on the device, with the Windows rules. On an ordinary phone Settings can still stop the VPN; only a phone managed from the start holds.
- The app's calls to the join service now always go outside the tunnel, so the exception for the filter's own certificate was removed.

## 2026-12-25: Linux app (linuxapp/, Fedora and GNOME)

- **Choice:** one WireGuard connection that belongs to NetworkManager, reached over its own D-Bus interface. It keeps the key in a file
  only the system can read, routes everything (IPv6 too) and all name lookups into the tunnel, and brings it back after a restart, so
  there is no background service of ours. Python with GTK 4 and libadwaita, like the other GNOME bases; a small RPM without compiled code.
- **For the whole computer, not per user.** Rejected: a connection only for the user who joined; it ends when that user signs out and
  leaves the next one unfiltered without a word. Another user who opens the app is told that the computer is already connected, not "on".
- **The certificate** goes into the system's trust store for websites only, through a small helper that asks for the administrator's
  password each time. The state shown is read from what programs really trust, not from what we asked for.
- **A restart turns filtering on again** even if it was turned off before; NetworkManager remembers a manual stop only until then.
- **Not covered:** browsers with a certificate store of their own (Chrome, and browsers installed from Flathub) were not tested.
- **Asked beside the tunnel:** whether the level changed or the computer was removed, because a blocked or removed one gets no answer through
  it. The request is tied to an ordinary network card; the server's last address is kept, since names cannot be looked up then either.
- **The filter's name server and health address have routes of their own,** because on a home network of 10.0.0.x the nearer route would win.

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

## 2026-12-27: Linux keeps the filtering lock for the whole computer

- A system service watches NetworkManager while locked. A window or a service tied to one login would leave the next user
  unprotected. A polkit ban on network control would take away Wi-Fi controls too. Restoring the tunnel leaves a short gap.
- The guard checks the caller's token against the active tunnel address and saves only the certificate already approved
  by the administrator. Accepting a certificate from the caller would let any local user add a trusted authority.
- A program in the same login can read the keyring. The guard takes the membership before the app clears it, then
  reads the level itself. We leave the app list unavailable while locked rather than expose the token or add a second
  API for the list. A token copied earlier still works until account removal because the server cannot replace it.
- Only a correct code returns the membership. The receiving keyring saves a receipt with it. The guard checks that
  receipt and the socket peer's Linux user ID before forgetting its copy. A crash can leave two copies temporarily,
  but never leaves the app waiting for a token that the guard already discarded.
- Only a verified HTTPS 401 outside the tunnel counts as account removal. The original user gets the removed state
  and can finish cleanup. The guard keeps no token or WireGuard key for that step.
- RPM checks the saved lock even if the service is down. While locked a systemd generator makes the guard a normal
  boot dependency and refuses manual stop. A root-only copy lets NetworkManager restore edits and deletions.
  We leave systemctl's own messages and root's configuration alone. A disable or mask can take effect after unlocking.

## 2026-12-27: Recovery of the Linux filtering lock

- Keep two checksummed, root-only copies. A damaged token could otherwise get a genuine 401 for the wrong
  membership. Either file protects startup and uninstall. If neither can be read, keep the socket answering
  and require administrator repair. An old lock can check the code and account without a connection profile.
- The code can start the return even if the original login vanished halfway through locking. On a full disk
  the guard can remember the receipt in memory until the receiving login confirms the save. A verified removal
  releases the lock even if saving the cleanup record has to wait for the space it frees.
- Count the wait on the Linux boot clock, including sleep. A reboot counts from the new boot. The old date
  cannot prove how much time passed, so migration can repeat one wait at the current penalty, at most an hour.
- **Rejected** treating a parse error as permission to unlock, dropping membership before the keyring saves
  it, and capping a moving wall-clock deadline on every request. Moving the clock could still skip the wait
  or renew it forever. A fixed pool of socket readers could all be occupied by silent callers, so wait for
  readable packets together and keep changes to the lock serial.

## 2026-12-27: Keep the app API in step with enforcement (not live)

- Release the proxy, then enrollment, then the two public routes. Reverse that order on rollback.
  [Release checks and rollback](../server/pureline-devices/README.md#releasing-app-choices) require a matching
  runtime manifest and a working choice reader. A healthy v16 proxy alone cannot enforce these settings.
- Exclude shared sign-in endpoints even when an app has no other eligible host. For mail, remember old addresses
  only as grounds to refuse. One provider's DNS expiry cannot open a stream through a second provider.
- **Rejected** recreating missing choice tables, which silently drops manager blocks, and reloading all app
  rows on every change. Version counters in the same SQLite transaction identify whose choices need rereading.

## 2026-12-27: Open proposal — protecting Pureline outside the app

- **Unmanaged Mac.** Give the child a standard account and keep the administrator password with the parent.
  None of the options below prevents an administrator from switching off the VPN in System Settings.
- A [signed, notarized installer](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution) can install root-owned files in a protected directory.
  The customer authorizes installation. Check the enclosing directory too, since write access there can permit deletion. An administrator can remove the files as root.
- A bundled [SMAppService LaunchDaemon](https://developer.apple.com/documentation/servicemanagement/smappservice) needs [administrator approval](https://developer.apple.com/videos/play/wwdc2022/10096/).
  It could watch for outages after the window closes. It needs a way to coordinate with the user's VPN owner. An administrator can disable the background item or remove the bundle.
- [Immutable file flags](https://developer.apple.com/library/archive/documentation/OpenSource/Conceptual/ShellScripting/ShellScriptSecurity/ShellScriptSecurity.html) impede updates too.
  The owner or root can clear a user flag. A system flag requires root and may need recovery access to undo. Reject both for normal installs.
- [Developer ID distribution](https://developer.apple.com/documentation/technotes/tn3134-network-extension-provider-deployment) requires a packet tunnel system extension in place of our Mac App Store app extension.
  Sign with the appropriate entitlements and have the customer approve activation. A [system extension](https://developer.apple.com/documentation/systemextensions) serves all users but deleting the app can remove it.
  Apple's [nonremovable settings](https://developer.apple.com/documentation/devicemanagement/systemextensions) require management.
- **Supervised iPad.** Back up first. [Manual supervision](https://support.apple.com/guide/deployment/about-device-supervision-dep1d89f0bff/1/web/1.0) erases an existing device. Enroll a new one at setup.
  Use nonremovable enrollment and a managed [VPN payload](https://developer.apple.com/documentation/devicemanagement/vpn) with VPNType VPN, VPNSubType the app ID and ProviderBundleIdentifier the extension ID.
  Adapt provisioning for the managed profile and its key reference. Set [ProviderType packet-tunnel, OnDemandEnabled 1, OnDemandUserOverrideDisabled 1](https://developer.apple.com/documentation/devicemanagement/vpn/vpn-data.dictionary)
  and a catch-all Connect rule. This locks the Connect On Demand toggle. IncludeAllNetworks controls routing. Neither promises uninterrupted service.
  [allowVPNCreation false and allowAppRemoval false](https://developer.apple.com/documentation/devicemanagement/restrictions) restrict competing configurations and app removal. Managed apps can still create VPNs.
  [Always On VPN](https://developer.apple.com/documentation/devicemanagement/networkvpnalwayson) requires IKEv2. It cannot make this third-party WireGuard tunnel always on.

## 2026-12-27: Windows service permissions while filtering is locked

- Save each service's access rules and remove stop, configuration and deletion rights from the Administrators group.
  Keep LocalSystem able to update both services. An explicit deny would apply to LocalSystem too.
  [.NET freezes CanStop at startup](https://github.com/dotnet/runtime/blob/v10.0.0/src/libraries/System.ServiceProcess.ServiceController/src/System/ServiceProcess/ServiceBase.cs).
  Windows [repeats the last recovery action](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/ns-winsvc-service_failure_actionsw), so no second watcher is needed.
- A manual upgrade brings the same signed package as a download. The running service checks it with its own key
  before starting the installer. Trusting a version number or a key supplied by the installer would let another build replace it.
- A stopped service gets a start attempt before administrator recovery. A silent pipe or an update in progress cannot
  open the lock. Administrators retain control of permissions, Safe Mode and the disk. The parent keeps the administrator account.

## 2026-12-27: Windows lock recovery and interrupted upgrades

- Clear a verified lock before restoring service permissions. If the saved rules cannot be read, use the
  [standard service rights](https://learn.microsoft.com/en-us/windows/win32/services/service-security-and-access-rights).
  Losing a backup must never lock the parent out. The check compares access rules, since descriptor text also includes unrelated flags and auditing.
- A new lock keeps membership inside the same encrypted record so account removal and certificate cleanup still work
  after damage to the membership file. Older locks can still be opened locally. Uptime measures the wait between guesses
  because the calendar can move either way. After reboot a reset uptime can cost at most the current penalty, up to one hour.
- An elevated installer stages its signed package in a fresh directory under the protected store. The service accepts
  only a directory identifier and verifies the release with its own key. This avoids impersonating an identification-only pipe client.
  Record an attempt only after launch and preserve every folder still named by the shortcut, sign-in or uninstall entry.

## 2026-12-27: Android families choose ordinary or managed setup

- The owner chose two paths. An ordinary install keeps its in-app code and the limits of Settings.
  [QR setup](https://developers.google.com/android/management/provision-device#qr_code_method) on a new or reset
  phone makes Pureline the device owner. Leave system apps enabled. Joining and locking are separate family choices.
  Unlocking clears Pureline's restrictions. Android keeps its owner until the phone is erased.
- [Android provisioning](https://source.android.com/docs/devices/admin/provision) and the
  [DevicePolicyManager contract](https://developer.android.com/reference/android/app/admin/DevicePolicyManager#ACTION_GET_PROVISIONING_MODE)
  allow the two setup activities from API 29 and require them from 31. One exported activity handles both actions,
  protected like the receiver by BIND_DEVICE_ADMIN. Return RESULT_OK with EXTRA_PROVISIONING_MODE set to
  FULLY_MANAGED_DEVICE only when allowed (the list arrived in Android 12). Compliance returns RESULT_OK without
  extras once ownership is confirmed. Otherwise cancel. Handle the older success intent too.
- **Rejected** a work profile, which leaves personal traffic outside, developer commands for families, and a
  hard-coded checksum. Verify the APK and use its signing certificate so a same-key update can reuse the QR.
- Block adding or switching users, debugging and Settings reset only while locked. Android 10 also needs the
  work-profile rule. Android 10 already protects an active administrator in App Info. From 11 use the
  package-specific switch too. **Rejected** disabling all app controls, calls, updates or recovery reset.
  Correcting the date can restore HTTPS access and cannot change the wait.
- Count guesses on elapsed time including sleep. On reboot count the penalty from boot. Convert an old wall
  deadline once, allowing at most one hour. **Rejected** repeatedly clipping a date that could keep moving.
- Keep the lock and membership together in two authenticated copies under separate Android Keystore keys.
  Write the other copy first and recover the newest valid generation. **Rejected** treating read failure as
  permission to join again or clearing restrictions on a network error. A matching removal or correct code
  releases even if writing fails. Retry from memory until saved. Loss of both copies or both keys can require
  recovery reset. No remote override or universal code.

## 2026-12-27: Families choose ordinary or supervised iPhone and iPad

Offer [Screen Time or local Mac supervision](MANAGED_IPAD.md) with an explicit warning about VPN controls
and erasure. Keep the VPN payload a proposal. **Rejected** blocking VPN creation or certificate installation
because Pureline may need both for repair. Require a removal password and keep the generated profile in RAM.

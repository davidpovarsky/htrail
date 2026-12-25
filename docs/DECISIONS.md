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

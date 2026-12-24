# Pureline video filtering (web pages)

`video_addon.py` injects `video_guard.js` into HTML and answers its frame requests. Load it after `modal_addon.py`,
whose image pool it uses. Background and rejected options: `docs/DECISIONS.md`.

Live in release `20261224-v9-app-video`; undo with that release's `rollback.py` on the server (returns to v8).

Not covered: native apps, and pages a site's service worker serves from its own cache without the script.
Copy-protected video cannot be read, so it stays blurred.

Optional rule, off by default: hide a whole video once enough of its moments were blocked. Settings: `../pureline-video-apps/policy.py`.

## Pictures written into the page

`image_guard.js` greys out `data:` and `blob:` pictures until the server allowed them (Google Images sends its first
thumbnails that way). Not covered: pictures inside CSS files, SVG `<image>`, drawing on a canvas, and native apps.
Check: `python e2e_images.py [chrome|webkit]`; with `--without` it must fail, which proves it can see a leak.

Tests: `pytest test_video_addon.py`, and `python e2e_check.py <media folder> [chrome|webkit]`. The media folder holds
`clip.mp4` and `frag.mp4` (fragmented): 12 s, 640x360, green with red from 4 s to 7 s, 30 fps.

# Shared-host resource control and public transport comparison — 29 November 2026

The frozen first final matrix failed. Count100 was interrupted by the existing host-memory guard; count200 was not started. The fixed partial100 cold burst retained55 qualified deliveries and45 safe admission-timeout placeholders. CPU PSI for the later count100 observation window had a median78.47%,P9583.57%,maximum84.81%; these CPU observations do not retrospectively characterize counts10/25/50. See FULL_RUNTIME_ACK_AND_MATRIX_2026-11-29.md for all raw evidence.

The production service retains its existing150% CPU ceiling and previously had no explicit CPUWeight. A new lab option permits an explicit1000 scheduling weight while retaining that ceiling. This changes the relative share among runnable sibling units; it is neither an exclusive CPU allocation nor a guaranteed reservation. Production staging now records the same proposed weight, but has not been activated. The actual value and CPU/memory ledgers must accompany the next qualifying run. Other projects' services are not changed.

Primary reference: https://www.freedesktop.org/software/systemd/man/latest/systemd.resource-control.html#CPUWeight=weight

## Verified retirement of an unused Pureline lab

Only legacy v4 lab PID3045897 was stopped with SIGINT at01:04:06 UTC. Its exact PID,27November03:29:19 start,entrypoint and ownership receipt matched; no established sockets were present. It had been explicitly retained during the old v6 cleanup and is separate from current18720/18820 labs. No file,key,certificate or release was deleted. Production PID2286638 and NRestarts2 remained unchanged. The bounded before/after receipt is under deploy/pureline-wireguard-20261129/evidence/legacy-lab-retirement. This is not evidence about the user's original physical test window.

## Public no-inference comparison

One fixed pass uses the existing eight public labels:example,neverssl,GoogleSearch,GoogleImageslanding,GoogleImagesquery,WikipediaNature,CommonsMountainLakes,UnsplashNature. Each target uses a fresh native WKWebView process and ephemeral data store,normal chain/hostname/date verification with the isolated public lab CA,direct failover disabled,and a fresh manifest-bound health nonce. The real WireGuard peer is separate from production and carries encrypted datagrams over the existing pinned SSH/TCP carrier. It does not establish native WAN UDP or physical iPad NE behavior.

No-inference health explicitly identifies an unfiltered transport control. Its manifest now also binds the already-qualified native transport shutdown addon. No production path can load this health producer without the explicit isolated-lab guard. The WebKit runner writes an exact start/PID/command receipt and reaps its owned process group on exceptional exit. Browser/source controls from e0339ff remain applicable: no Swift or JavaScript inspection logic changed. The generated remote Python was syntax-checked without a process launch.

The first source generation of this supervisor is awaiting actual execution. Public CAPTCHA/consent/HTTP errors remain failures or external constraints; no consent click,login or challenge bypass is planned. The prior direct results remain preserved.

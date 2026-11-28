# Browser TLS evidence correction — 2026-11-28

## Corrected interpretation

Earlier Chromium laboratory runs used
`--ignore-certificate-errors-spki-list` with the isolated CA's public-key hash.
The restriction to one key avoided a global ignore-all flag, but it **did not
preserve full certificate verification**. Chromium's `IgnoreErrorsCertVerifier`
returns `net::OK` immediately when a certificate in the presented chain has a
matching SPKI. It does not call its wrapped verifier in that branch. The
upstream header explicitly describes this as skipping certificate verification.

Therefore those receipts remain useful evidence of rendering, requested
resources, protocol negotiation, cancellation, and the encrypted WireGuard
route under a declared exception. They are **not browser TLS acceptance** and
must not be described as ordinary CA/hostname/validity verification. In
particular, `ignoreHTTPSErrors:false` does not undo this command-line exception.
A fresh-browser negative control without the exception proves that the lab CA
is untrusted by default; it does not validate the exception's safety.

This correction applies to historical Chromium validation/fallback receipts
and any root acceptance run using the same flag. The evidence is preserved,
including failures and screenshots. It is not silently relabeled as a strict
certificate-verification pass. No production trust setting was weakened by
these lab browser flags, and no new run is authorized to reuse the bypass.

## Current harness behavior

The prepared Google Images active-image and Commons gallery completion
harnesses now use `strict_browser_context.cjs` and contain no bypass flag.
Direct mode uses the browser's standard trust. Filtered Chromium mode requires
an explicit absolute `PURELINE_CHROMIUM_TRUST_PROFILE` path to an existing,
private, current-user-owned directory whose basename starts `pureline-trust-`.
It launches a persistent context with ordinary verification and no exception
arguments. It does not modify a global Keychain or import trust automatically.

The caller must prepare the isolated browser profile with the public CA through
a supported certificate-management path. A directory and public CA fingerprint
are not proof that this happened: positive navigation and wrong-name, expired,
future and unknown-root negative controls remain mandatory. Without the
private profile input, the filtered harness fails before launching. Two local
launch-contract controls pass; they are not a new browser TLS run.

Current Chromium source has a profile-associated server-certificate database
and trusted-anchor integration. That is a plausible supported path for a full
Chrome build with its certificate-management UI. The cached Mac runtime is
headless_shell, and an appropriate import workflow has not been verified.
Do not invent a root-certificate flag, alter the global Keychain, disable
verification, or claim this profile path is already operational.

## Available strict acceptance path

The native macOS WKWebView harness already uses a nonpersistent data store,
scoped CONNECT proxy with failover disabled, and a dedicated CA supplied to
`SecTrust`. It applies server-auth and hostname policy and calls
`SecTrustEvaluateWithError`; it never accepts arbitrary challenges. Local
valid-chain, wrong-hostname, expired, future-dated and untrusted-root controls
passed using that same evaluator. Offline, closed-proxy and stale-navigation
controls also passed. No user Keychain or normal browser profile changed.

Go, curl and aioquic controls also use normal scoped CA verification. The latest
raw-TCP-policy regression passed 12 real-WireGuard controls including trusted
H2/H3, unknown CA, deliberate pin mismatch and rejection of invalid upstream
certificates. These separate tests establish their own TLS contracts; none
retroactively validates the Chromium exception runs.

The WebKit harness is TCP-only through HTTP CONNECT. It is not proof of Safari's
full application behavior, iPad Network Extension routing, or native browser
HTTP/3. Prior public-page failures, CAPTCHA and outage boundaries still apply.

## Primary code and API references

- Chromium verifier implementation:
  https://chromium.googlesource.com/chromium/src/+/main/services/network/ignore_errors_cert_verifier.cc
- Chromium verifier contract:
  https://chromium.googlesource.com/chromium/src/+/main/services/network/ignore_errors_cert_verifier.h
- Profile-associated certificate database:
  https://chromium.googlesource.com/chromium/src/+/main/chrome/browser/net/server_certificate_database_service_factory.cc
- Profile network-context trust integration:
  https://chromium.googlesource.com/chromium/src/+/main/chrome/browser/net/profile_network_context_service.cc
- Apple trust evaluation:
  https://developer.apple.com/documentation/security/sectrustevaluatewitherror(_:_:)

The repository's historical browser README commands are retained for provenance;
they are not an endorsed way to rerun acceptance after this correction. Use
the native WebKit instructions or a separately validated strict Chromium
profile. The parent-owned `browser_acceptance_20261128.cjs` requires the same
strict-context integration before any further filtered run.

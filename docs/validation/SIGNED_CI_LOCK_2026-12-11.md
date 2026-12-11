# Signed CI clean-checkout dependency lock — 11 December 2026

## Reproduced failure

Original workflow run 48591201491, attempt 2, executed on a hosted macOS runner
but failed in the ImageFilterCore "Verify pinned SwiftDraw dependency" phase.
The generated Xcode workspace's Package.resolved file was absent. The existing
verifier correctly failed closed; it was not a signing-certificate failure.
Export, Apple validation and upload were skipped, so build 902 was not produced.

The successful local build 802 used a qualified ten-pin Xcode lock that was
present in its workspace but not tracked by the clean-checkout workflow.
Its SHA-256 is fd47bc68ef12e8f693408abee226f124a0fb6f8698421558a5e2a37c263fd6ff.

## Correction and unchanged contracts

The exact qualified file is now tracked at iosapp/DependencyPins/Package.resolved.
The signed workflow copies it into the generated Xcode workspace immediately
after xcodegen, verifies the existing SwiftDraw pin, and uses
-onlyUsePackageVersionsFromResolvedFile for its Xcode dependency-resolution,
build-settings and archive calls. This restores the missing build input and
prevents an automatic dependency upgrade during those operations.

All eight entries shared with the root Package.resolved retain the same
repository, revision and version. The two Xcode-only entries are the already
qualified FlyingFox 0.27.0 revision d06fd45653bcab9803af31d66440f552c9dd9c93 and
SwiftDraw revision 184372f0b9ca3f2b416e51e869ca93cfaed5c8a9.
The SwiftDraw verifier, model assets and pins, native Swift source, signing
identities, profiles, entitlements, deployment target and automatic-trigger
policy are unchanged.

## Validation and limits

The ten-pin file was compared byte-for-byte with the successful build 802 donor.
The existing verifier is exercised on a new staged workspace path; malformed,
missing and mismatched inputs retain the existing fail-closed behavior.
The installed Xcode 27.0 help confirms the package-lock flag. A subsequent
original signed workflow is required to validate the hosted Xcode toolchain and
to produce an IPA; editing the workflow alone is not a build or distribution pass.

The failed attempt's full decoded job log, terminal run/jobs/artifact metadata and
observer receipt are retained. Simulator testing remains tied to the original
cfd83f10ea109b43030311cc66b7c42d0f15154e functional source; this change only restores
the qualified dependency-resolution input to CI.

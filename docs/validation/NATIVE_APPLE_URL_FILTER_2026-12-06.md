# Native Apple URL Filter integration — 2026-12-06

Scope: opt-in, downstream native URL filtering on iOS/iPadOS 26.5+ for the Pureline 801 line (base 26372d2da3b5c05bbb60df092604a01c8fc51475). Existing WireGuard, image classifier, CA and deployed Oracle/Modal services are unchanged.

## Implemented

- `NEURLFilterManager` with preference load/save, explicit enable/disable, system status observation and fail-closed configuration after opt-in.
- `NEURLFilterControlProvider` ExtensionFoundation application extension, embedded in the host's Extensions directory, with stable dataset tag and smallFilter/temporaryFilepath.
- Signed-bundle data validation and a production-only policy gate. The laboratory accepts a clearly marked synthetic policy; the product never packages it.
- Full and remote XcodeGen overlays preserve the PacketTunnel entitlement and add url-filter-provider only to host and new provider. Default project specs remain unchanged.
- Apple-compatible FNV-1a/Murmur3 Bloom generator and matching KeywordDatabase protobuf-text input for Apple's PIRProcessDatabase.
- English/Hebrew native settings interface. API status is not a claim of universal or verified content filtering.

## Reproduce

Run `python3 scripts/test_pureline_url_filter_dataset.py`. Generate the lab fixture into a new temporary output directory with:
```sh
python3 scripts/pureline_url_filter_dataset.py \
  --input iosapp/URLFilterIntegration/Tests/test_urls.txt \
  --output /tmp/pureline-url-filter-lab-policy \
  --provider-bundle-id com.davidpovarsky.pureline.URLFilterLab.URLFilter \
  --pir-server https://example.com/pir \
  --privacy-pass-issuer https://example.com/issuer --purpose test --seed 123456789
```
Copy only the resulting bloom_filter.plist and policy_manifest.json to iosapp/URLFilterIntegration/Tests/FixturePolicy. Generate `iosapp/project.urlfilter-validation.yml` with XcodeGen. The example endpoint is only a build fixture: no live service or device activation is asserted. Unsigned generic iOS build of PurelineURLFilterLab succeeded against iPhoneOS27.0; inspected embedded provider, matching CFBundleVersion 8, extension point, manifest and Bloom digest. Both product overlays passed merged-spec checks. Device execution and full production app archive are not verified.

## Production admission (open)

1. Select and review the actual deny-list; do not derive the list from private browsing or use the synthetic list.
2. Provision an Apple-compatible PIR service using the official PIRProcessDatabase/PIRService workflow. Generate the production policy with the exact provider bundle ID com.davidpovarsky.pureline.URLFilter and real registered HTTPS server/issuer endpoints; process the matching input.txtpb. Deploy the matching database and service use-case, configure issuer/authentication securely; do not commit tokens.
3. Register the PIR service in Apple CloudKit Console / Identity & Trust as required by Apple's URL filter setup. Verify service availability and registration with the developer account. Do not substitute a generic HTTP server.
4. Verify/create the necessary App IDs and distribution profiles for both the existing app and the new provider with url-filter-provider capability; preserve existing packet-tunnel-provider and app group. Build the applicable overlay with the registered URLs, matched production resources, existing signing team, and identical host/extension build numbers. The release gate rejects missing or mismatched resources, synthetic policies and sample endpoints.
5. Sign, validate, upload a new unique build and verify TestFlight processing. Physically test blocked and allowed HTTPS URLs, cold/warm lookups, enable/disable, PIR outage, VPN coexistence, Safari and URLSession, and ChatGPT with and without the existing MITM. Record observed coverage instead of treating all app traffic as filterable.

## Limits

Apple URL filters govern URLs in supported networking frameworks; apps with independent stacks may not participate unless they call the API. They do not inspect, classify or blur image contents. A VPN that still intercepts pinned TLS connections may continue to cause app certificate errors. This feature does not fix certificate pinning or change the production VPN routing. Do not mark the feature production-ready before the registered service, signing and physical tests pass.

Official references:
- https://developer.apple.com/documentation/networkextension/url-filters
- https://developer.apple.com/documentation/networkextension/filtering-traffic-by-url
- https://developer.apple.com/documentation/networkextension/setting-up-a-pir-server-for-url-filtering
- https://developer.apple.com/documentation/networkextension/using-the-bloom-filter-tool
- https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.developer.networking.networkextension

## Signing and PIR onboarding continuation — 2026-12-06

Apple Developer/App Store Connect readback confirmed the existing Pureline host and PacketTunnel distribution profiles are active and already contain url-filter-provider. Registered the new com.davidpovarsky.pureline.URLFilter bundle ID and created the matching Pureline URL Filter App Store profile (active, same existing distribution certificate; expires 2027-09-07). Mac 1: unsigned isolated lab build followed by explicit signing of both app and embedded extension with the matching profiles passed codesign strict/deep verification and entitlement readback. This was a test-policy-only validation build, not the full app, not uploaded or installed. Initial Xcode identity lookup failed; explicit signing succeeded without changing unrelated project settings.

Current Apple PIRService onboarding specifies the application bundle identifier (not the control extension) for the NEURLFilter use case: com.davidpovarsky.pureline.url.filtering. The generator and release checks now enforce the corresponding metadata, bare HTTPS host URLs for production, power-of-two shard count, and inclusion of Apple's www.apple.com/url-filter-test validation row with value "1". A policy consisting only of the validation row is rejected. The changed Swift data loader typechecked for iPhoneOS 27 / iOS 26.5, and seven focused Python tests passed.

Production prerequisites remain:
- A reviewed, actual URL policy; an image-classification policy is not a URL denylist.
- Public HTTPS service, token issuer, and Oblivious HTTP gateway (HTTP/2), with compatible PIR/Privacy Pass implementation. Apple explicitly labels its example service a testing backend, not a production service.
- Owner-controlled DNS, including TXT apple-url-filter=com.davidpovarsky.pureline on the service hostname.
- Matching dataset, configuration, test identity, onboarding bearer token stored securely, measured request/response sizes and regional traffic estimates. Complete Identity & Trust registration and verify Apple relay provisioning before distribution: https://icloud.developer.apple.com/dashboard/identity
- Physical device acceptance and a complete signed production app archive/processing in TestFlight. No production policy or registration was established in this turn.

Reference upstream testing commit: apple/pir-service-example 00d107f46d587a889f0d5555034c02b8a71e2bdb. The focused test under iosapp/URLFilterIntegration/Tests/PIRService uses only synthetic public fixtures and the upstream in-process HTTP integration harness; it is not shipped in the app. Its execution status is recorded separately, not implied by its existence.

Reproduce by placing this test in Tests/PIRServiceTests of an isolated checkout of the pinned upstream, generating a purpose=test input.txtpb with three rows (example.com/pureline-urlfilter-test, example.org/pureline-urlfilter-test, www.apple.com/url-filter-test), and setting PURELINE_TEST_DATASET to its absolute path when running swift test --filter PurelineURLPolicyTests. No production token or browsing data is used.

References:
https://github.com/apple/pir-service-example/blob/main/Sources/PIRService/PIRService.docc/Onboarding.md
https://github.com/apple/pir-service-example

### Verified encrypted PIR integration result

Mac 2: pinned Apple upstream 00d107f46d587a889f0d5555034c02b8a71e2bdb, focused test generatedURLDatasetPrivacyPass, exit 0. Actual localhost Hummingbird HTTP service, Privacy Pass issuance and authenticated /config, /key and /queries. Four encrypted keyword queries: three expected matches returned value 1, one nonmember returned nil. Test passed in 24.741s (debug host; not a production latency SLA). No public listener, Apple relay, production dataset or iPad activation was tested.

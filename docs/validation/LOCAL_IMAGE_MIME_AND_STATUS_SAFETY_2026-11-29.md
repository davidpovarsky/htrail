# Local image MIME and status safety — 29 November 2026

## Result and scope

Source commits `589292f75c837dfb1abee450ecd729819e2ad3cf` and
`c7ea21f802ca2294a7a7442f217a4dc2b186462c` close two unchecked-image
routes in the local response policy. On the existing isolated Scaleway Mac
SwiftPM lab, the exact source compiled and all **30 test methods passed**:
12 pure policy controls and 18 real loopback HTTP controls. These tests use
fake inspectors, no image models, no public requests and no global trust or
route changes. Full iOS app/extension compilation and physical-device traffic
remain separate acceptance gates.

The predecessor local document/Capture safety source and its failed compiler
and fixture attempts remain in their original commits and evidence directory.
This follow-up does not overwrite that history or alter the frozen native
315-image quality result.

## Causes and changes

The earlier policy trusted a declared non-image Content-Type before considering
the browser's actual image destination. Thus an image response labelled
`text/plain` could stream without inspection; `text/html` could take the
header-only document-containment branch. Its early success-status guard also
streamed non-2xx image bodies without inspection.

The revised policy uses `Sec-Fetch-Dest: image` as an additional mandatory
inspection signal, including when the origin declares a document, stylesheet,
script or generic text MIME. If the destination header is present with another
value, an image-looking Accept header cannot override it. For clients without
that header, Accept qualifies only when its nonzero media ranges contain an
image type and no specific non-image type; optional `*/*` is allowed. Ordinary
navigation Accept values contain HTML/XML alongside image formats and remain
documents. CSS, JavaScript and API responses retain their normal paths.

The existing bounded image admission, body cap, memory check, partial-image,
encoding and unsupported-format policies still apply. A signature hint reads
at most 16 bytes. It cannot produce an allow verdict. The Bridge continues to
decode and classify the complete response. Only after its actual allow decision
may the policy replace incorrect or duplicate Content-Type fields with the
known raster MIME, preserving the body and all other headers. Unknown bytes
still reach the existing safe error handling. Generic ISO media/video brands
are not labelled as raster images by this helper.

Image redirects keep their original status and Location but deliver an empty,
no-store intermediate body. Image responses with an error status deliver the
existing valid safe placeholder with the fixed reason `image-origin-error`.
Ordinary non-image API errors remain unchanged. Both user and configuration
enable flags are required for any of these changes; disabled Capture continues
to relay the original response. HEAD/bodyless responses remain bodyless.

Constructing a placeholder removes any origin-supplied
`X-HTTrail-Image-Filter` field before adding the local reason. The native Bridge
does not use origin filter labels as authorization to skip inspection.

This is not a claim to recognize arbitrary images fetched as unmarked script
data, canvas content or every visual representation on the Internet. The local
HTML path still provides the previously documented data/blob-image containment;
it does not implement the server's bounded data-URI routing or claim equivalent
embedded-thumbnail compatibility.

## Actual verification

The single compile/test attempt ran from **03:13:53.670177 to
03:14:08.144966 UTC**. Incremental compilation took 8.39 seconds; total wrapper
time was 14.474 seconds. The wrapper used two build jobs, a 600-second deadline,
a disk reserve and process-group cleanup limited to its own child. It returned
zero and reaped the owned process. A later inventory found no matching active
compiler or test process.

The real HTTP controls covered misdeclared `text/plain`, `text/html` and
JavaScript image responses; image-specific Accept without Fetch Metadata;
corrected MIME after a fake allow; mixed navigation Accept; explicit style and
script destinations; each enable flag OFF; 302/307 image redirects; 404/500
image error bodies; and transparent ordinary API errors. A gated origin proved
that no image head or prefix was delivered while the final body chunk was still
unavailable. All prior streaming/document/Capture safety methods also passed in
the same compiled run, including duplicate origin CSP preservation, advanced
editing rejection, missing-inspector safety, OFF-to-ON transitions and HEAD.

The complete log retains Swift/NIO deprecation and Sendable warnings. This
toolchain did not create the requested xUnit file; the summary explicitly
records that absence and derives the 30 distinct passing cases from the full
retained XCTest output. Three post-test packaging attempts failed on a parser
escape, an old SwiftPM binary-layout assumption, and that missing xUnit file.
Those read-only packaging failures are retained; they caused no test retry,
source mutation or additional inference.

The isolated staged payload contains 59 exact source copies, including two
copies of the same real product policy/admission files compiled into separate
test targets. It contains the actual configuration value types, not a fake
model implementation. No main-app workspace or dependency checkout was changed.

## Source and evidence identities

Evidence is under `tools/local-response-safety/evidence/20261129-misdeclared/`.

| Item | SHA-256 |
| --- | --- |
| Exact 59-copy source inventory | `86ce79b8723f78389043b2c9e8fb86c95ed4d82fe959a85a0e50aa2cec7d5780` |
| Compile/test receipt | `f098ddeceeae77727c95fddafad14f51b1ab0e60426d758dd90fa912cedebfc7` |
| Post-run evidence summary | `2d16ca2d324c9814682c27d3119520595bc62522fb230a465c1201a72773afe3` |
| Original Mac evidence archive | `199727b775c94c8e04fcb1bc29d1ef38644dd76089225c32a6d95c722ea264b5` |
| Compiled HTTP loopback test binary | `ca8baadeec0accc6ed9a584084f07dd9eb4c5704ad3af0752e1c9ed93b60a44f` |
| Compiled policy test binary | `7d8da959b19dfc39e5fc1099d48f6973e53f267380a2f95e95cae8226d1a7a36` |

The source audit records only five changed files relative to the preceding
local-containment evidence commit. The complete ImageFilterIntegration/Core,
resource and Vendor trees are unchanged from computation commit
`972c73b3b4013394a46e474b702c4959d863ca78`. The analyzer's MIME parameter remains
unused (`_ = mimeType`); actual image decoding remains authoritative. Its source
SHA is `6f1c660e84e045d6ae1ce2cc5000b08730d47fe1b027ccb967fc6f119e5419b1`.
`PacketTunnelProvider` continues to set
`server.verifyUpstreamCertificates = true`; no certificate-validation relaxation
was introduced.

The last observed free disk space during the run was 7.99 GB and the later
read-only evidence snapshot observed 8.57 GB. These are observed totals, not an
attribution of unrelated disk activity. This follow-up made no cleanup or
dependency-copy operation.

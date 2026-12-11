# Independent SVG viewport references — 30 November 2026

## Completed independent reference set

Fifteen exact input SVGs have independently rendered RGBA8-sRGB references on white, with two identical renders per input. The first fourteen controls use 128 by 128 pixels. The preexisting `known-svg-00` input uses its declared 100 by 100 comparison viewport. All thirty successful render outputs, their PNG encodings, source snapshots, plans, build receipts and process receipts are retained. No model or public request was used.

Input manifest SHA256 is `b4367af9022b44598bc64291e998bbb2742f6af64e0c843f888195038974e003`. The controls and comparison tolerances were frozen before candidate compositor output existed. The tolerances remain mean absolute RGB error at most 3.0 and fraction of pixels with any channel error over 32 at most 0.02. This reference lane did not inspect candidate pixels when producing or freezing expected pixels.

The completed reference manifest was frozen at 12:41:18.587641 UTC with SHA256 `c7f3598978353ac3bc08423e8382ad677ddead15105cbd91af107f4b26ae8b61`. It is additive evidence; it does not rewrite the preceding unsuccessful attempts.

## Preserved attempts and timing

At 12:31:19 UTC the first wrapper supplied a precreated output directory. The existing calibrator correctly rejected it with `fresh_bounded_plan_required` before rendering any input. The original wrapper and nonzero receipt remain preserved.

The corrected wrapper used two fresh output directories, respecting the existing maximum of eight fixtures per plan. From 12:33:47.192 to 12:33:50.090 UTC it produced twenty-eight successful renders for all fourteen new controls. Both repetitions for every control matched. The second plan then rejected the final known SVG under the old strict natural-dimension check. That entire plan's original failed receipt remains failed; its twenty-eight valid control renders were retained without rerunning or altering them.

The known input was then rendered in a separately compiled, explicitly declared SVG viewport mode from 12:39:34.281 to 12:39:35.516 UTC. Both 100 by 100 outputs matched. The process exited zero and PID 27622 was reaped. Compile, signing and signature verification succeeded; compile time was 1.824 seconds and render time was 1.235 seconds. Every calibration process's ownership and terminal receipt is retained.

## Why the viewport change was required

The unchanged 115,918-byte known SVG has SHA256 `095fb188212ac25419535feb7aee7a6a7b2d58270ae42a168abf9942d1b44315`. Its root declares a 100 by 100 viewBox without explicit width and height. WebKit reported intrinsic dimensions of 150 by 150 for this input, so the old requirement that intrinsic size equal the requested 100 by 100 canvas rejected it. No source attribute or source pixel was changed to avoid that rejection.

The calibrator now accepts an optional fixed `sizing` value, defaulting to the previous `natural` behavior. The new `svg-viewport` value is restricted to SVG inputs. It declares the image element's planned width and height and uses the corresponding bounded drawImage destination dimensions. The receipt records intrinsic and display dimensions separately. The original natural-size path retains its strict equality check and unscaled drawing behavior.

Exact input SHA validation, local data-only CSP, fresh-output requirement, eight-fixture cap, two-repeat cap, 1024-pixel dimension cap and 262,144-byte encoded input cap remain in force. The new source SHA256 is `10ca7d45388f2e26c849cf953a9115fd2d6708e94acd04b505d03eb470fe1f99`; the compiled executable is `c677b40d33bd58b244fefcbb2e2161e700111f20dc904e2c68d1f7b6eeda979a`. The earlier renderer source `c29d45900e423a00027b05513a250247630d3edc5123c82874a57185d9b22566` and its successful controls are preserved independently.

Known-SVG viewport plan SHA256 is `f8075db16e3f271ae3523c57dcb44767ae4b7f5285deac03544d159b820e4c85`. Both RGBA files hash to `1c916e539d7e4c02e039cb6f7c9e16a46f95a269ce200e27e86e400b29e64dab`; both PNG files hash to `61a26a893f95cbdd32496237644e7805a5e741c80229e6ccf1c8d7cc11d9a18a`. Their receipts show intrinsic 150 by 150 and declared/display 100 by 100. No external resource entry or navigation block was observed.

## Durable provenance and scope

The native lane archived all thirty exact raw RGBA and PNG pairs in commit `9be0a51eb3665f7c8980158e85679f99970a7ee9`, under `tools/native-models/evidence/20261130-svg-composition/independent-reference/` and `independent-viewport-reference/`. The network lane verified every raw RGBA length/hash and repeated PNG hash directly from that immutable Git archive. Candidate output files were not read by this verification.

This change's `tools/wireguard-lab/evidence/20261130-svg-viewport-reference/` archive retains the frozen completed manifest, source manifest, both failed process receipts, successful process/build/plan evidence and the original Oracle wrapper/bridge evidence. Its reference link manifest binds all 83 files of the two immutable reference archives. Raw pixel payloads are stored once in the native archive. Its own archive manifest binds twenty metadata and wrapper payload files.

This establishes an independent decoding reference at an explicit viewport. Candidate compositor equivalence, filter classification quality and native/public release acceptance are separate results owned by their respective validation lanes.

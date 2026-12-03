# CI runner capacity fallback assessment — 2 December 2026

## Conclusion and scope

**No documented standard runner-label change establishes a remedy for the observed hosted ARM capacity failure.** Intel is not a supported replacement for the existing normal model-conversion path. The standard `xcode-27` image meets the project's declared toolchain minimums and is a compatible candidate for further routing review, but it remains ARM-only. The reviewed documentation does not establish an independent pool with available capacity or show that it would avoid this provisioning failure.

This assessment is bound to repository `davidpovarsky/htrail`, source **`a56c74b68bc00aba72cad2eefd03e63391ca3609`**. It was prepared through source and primary-documentation reads only. No runner, workflow, trigger, permission, package, compiler acceptance condition, model gate, timeout, retry policy, account setting or cost setting was changed. No CI, conversion, build or model execution was initiated. The existing sole authorized retry remains separately owned by the native agent.

## Exact source requirements

The reviewed workflow is [.github/workflows/build-ios-unsigned.yml at a56c74b6](https://github.com/davidpovarsky/htrail/blob/a56c74b68bc00aba72cad2eefd03e63391ca3609/.github/workflows/build-ios-unsigned.yml), Git blob `106b78b91e4c54a5c0ef707eefd08ce21f6fce63`.

| Area | Requirement in the reviewed source |
|---|---|
| Runner | `runs-on: macos-latest`; job timeout 240 minutes |
| Permissions | `actions: read` and `contents: read` |
| Triggers | Existing workflow_dispatch, push-to-main path filters and pull-request path filters |
| Xcode selection | `/Applications/Xcode.app`; the workflow prints Xcode and Swift versions, without a fixed Xcode-27 requirement |
| App deployment target | iOS **26.5**, including app, extension and classifier framework settings |
| Swift | Package tools version **6.0**; classifier frameworks use Swift 6 language settings |
| Go | **1.26.5**, installed through setup-go and checked explicitly before exposing the absolute toolchain path to Xcode |
| Python | **3.11**, selected through setup-python |
| Classifier source | Vendor revision **5291eedb9b46fa978e36ccec4f5504b017afe809** |
| Conversion dependencies | **torch 2.8.0**, **torchvision 0.23.0**, **coremltools 9.0**, **numpy 2.0.2**, **pillow 11.3.0**, **huggingface_hub 0.34.4**, **open_clip_torch 3.2.0**, **timm 1.0.19** |
| Normal conversion source | Apple MobileCLIP revision **aecfb5453d022e9deff12f81a150ea8f35194baa** and OpenCLIP revision **54c9754a94baacac5b2d9b1c76318078d48912af** |
| Build target | Release device build using `-sdk iphoneos`, `generic/platform=iOS`, and the existing unsigned build settings |

Source references:

- [iosapp/project.yml](https://github.com/davidpovarsky/htrail/blob/a56c74b68bc00aba72cad2eefd03e63391ca3609/iosapp/project.yml)
- [Package.swift](https://github.com/davidpovarsky/htrail/blob/a56c74b68bc00aba72cad2eefd03e63391ca3609/Package.swift)
- [Pinned classifier requirements.txt](https://github.com/davidpovarsky/AI-Image-Classifier/blob/5291eedb9b46fa978e36ccec4f5504b017afe809/tools/MobileCLIPConversion/requirements.txt)
- [prepare_image_filter_models.sh](https://github.com/davidpovarsky/htrail/blob/a56c74b68bc00aba72cad2eefd03e63391ca3609/scripts/prepare_image_filter_models.sh)
- [build_unsigned_ios.sh](https://github.com/davidpovarsky/htrail/blob/a56c74b68bc00aba72cad2eefd03e63391ca3609/scripts/build_unsigned_ios.sh)

The normal preparation path installs the pinned Python requirements **before deciding whether a converted model cache can be reused**. It then runs the existing CPU_ONLY verification. Consequently, a converted-model cache does not eliminate the host's obligation to install the pinned PyTorch version.

The [verification adapter](https://github.com/davidpovarsky/htrail/blob/a56c74b68bc00aba72cad2eefd03e63391ca3609/scripts/verify_image_filter_conversion.py) retains the upstream verifier hash `e55600060d8aa63b8944b46fba24aa7f90064c582c90b6574bcb95c6a6703b09` and converter hash `8ca2cf1416655a5d1698fb5a9138f5850242a9b813120fa7d6c1a79f2b52e03d`. Acceptance requires all 10 fixtures, 10 matching top categories, finite results, minimum embedding cosine 0.995, maximum score difference 0.03 and a successful upstream exit. Exact source composition, native asset identities, embedded products and the unsigned IPA are subsequently checked. A runner-label assessment does not relax any of these gates.

## Intel: compatible SDK, unsupported mandatory conversion environment

GitHub's [standard runner reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) lists `macos-26-intel` as a standard Intel runner with 4 cores and 14 GB RAM. Its published [image inventory](https://github.com/actions/runner-images/blob/main/images/macos/macos-26-Readme.md), reviewed on 2 December 2026, lists default Xcode **26.6, build 17F113**, at `/Applications/Xcode.app`, with the **iOS 26.5 SDK**. Apple's [Xcode system-requirements table](https://developer.apple.com/xcode/system-requirements) documents the corresponding iOS deployment range and Swift 6 language mode. The declared compiler and SDK minimums therefore do not themselves require an ARM host.

The decisive obstacle is the conversion dependency. PyTorch's [official 2.2 release announcement](https://pytorch.org/blog/pytorch2-2/) records that macOS Intel support ends with **2.2.x**. The existing normal workflow requires **2.8.0**. A label-only switch to Intel does not provide a supported official binary for that pinned dependency.

No dependency downgrade, third-party substitution, source build of PyTorch, or activation of the alternate qualified-asset path is proposed. Those would change the reviewed execution path and require a separate assessment; they are not an answer to the present routing-only question.

## One toolchain-compatible alternate: xcode-27

GitHub's [Xcode 27 general-availability announcement](https://github.blog/changelog/2026-10-15-xcode-27-runner-image-generally-available/) states that `xcode-27` is available on **Apple Silicon only**. The [standard runner reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) includes this exact label in the standard ARM runner tier.

The [published xcode-27 inventory](https://github.com/actions/runner-images/blob/main/images/macos/xcode-27-arm64-Readme.md), image version **20261123.0387.2**, reports:

- macOS **27.0.1**.
- Default Xcode **27.1**, build **27A9275**, selected by `/Applications/Xcode.app`.
- iOS **27.1 SDK**.
- Cached Python **3.11**.
- Preinstalled Go versions that do not replace the workflow's explicit **1.26.5** installation and version checks.

Apple's [requirements table](https://developer.apple.com/xcode/system-requirements) documents Swift 6 language mode and deployment targets encompassing iOS 26.5 for Xcode 27.1. These published properties meet the declared project minimums. They do not prove that the entire conversion, exact-byte composition, compilation and artifact acceptance sequence will pass on that image.

A hypothetical change confined to this runner label would retain the existing pinned sources, Go/Python selection, model verification, exact-identity checks, unsigned build and artifact gates. Compiler or numerical failures would still fail the job. This document neither applies nor authorizes that change.

## Cost and capacity limits

GitHub's [runner-pricing reference](https://docs.github.com/en/billing/reference/actions-runner-pricing) lists standard M1 and Intel macOS runners under the same `actions_macos` SKU at **USD 0.062 per minute where billable**. This is a comparison of the documented tier, not a prediction of the account's eventual charge or included usage. The `xcode-27` label does not require a `-large` or `-xlarge` runner.

The [official image-label table](https://github.com/actions/runner-images/blob/main/README.md) maps `macos-latest` and `macos-26` to the same ARM image. Exchanging those labels does not establish a different image route. Although `xcode-27` selects a different image, no reviewed primary source promises independent available capacity or avoidance of ARM provisioning failures. GitHub's standard runner documentation expressly notes that macOS jobs can take longer to start under high demand.

## Disposition

The existing source cannot use a supported Intel runner through a label-only correction because of the pinned conversion dependency. **xcode-27 is a documented, standard-cost, toolchain-compatible candidate; it is not an evidenced capacity fix.**

The sole existing retry and its watcher remain unchanged. This assessment creates no additional run, fallback loop, account change or spend authorization. A future routing decision must preserve the actual source/model/compiler/acceptance gates and distinguish successful allocation from a successful complete workflow.

#!/usr/bin/env python3
"""Verify observer hooks disappear from Release and keep base runtime tokens.

No compiler, model, network, or product execution occurs. The Mac compiler and
zero-model recorder contracts remain independent acceptance steps.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

BASE = "57bcbb8b834ff414bd619896bdc580a5164f9621"
CORE = "iosapp/ImageFilterIntegration/Core/"
HOOKS = [CORE + name for name in (
    "DirectImageSafetyAnalyzer.swift", "PurelineMobileCLIPService.swift",
    "PurelineSupplementalPersonService.swift", "PurelineNudeNetService.swift")]
DEBUG_ONLY = [CORE + "PurelineNativeDiagnosticRecorder.swift",
    "iosapp/RuntimeTests/PurelineNativeDiagnosticRecorderTests.swift",
    "iosapp/RuntimeTests/PurelineNativeSixDiagnosticTests.swift"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def without_debug(text):
    result, depth = [], 0
    for line in text.splitlines():
        directive = line.strip()
        if directive == "#if DEBUG":
            depth += 1
        elif depth:
            if directive.startswith("#if "):
                depth += 1
            elif directive == "#endif":
                depth -= 1
            elif depth == 1 and (directive == "#else" or directive.startswith("#elseif")):
                raise ValueError("observer-debug-block-has-release-branch")
        else:
            result.append(line)
    if depth:
        raise ValueError("unterminated-observer-debug-block")
    return "\n".join(result)


def normalized(text):
    # Whitespace-only lines/final newline are not Swift operations. All other
    # text, including original comments and internal line whitespace, is exact.
    return "\n".join(line.rstrip() for line in text.splitlines() if line.strip()).encode()


def parser_controls():
    original = "let x = 1\nreturn x\n"
    observed = "let x = 1\n#if DEBUG\nobserve(x)\n#endif\nreturn x\n"
    assert normalized(without_debug(observed)) == normalized(original)
    assert normalized(without_debug(observed.replace("return x", "return x + 1"))) != normalized(original)
    assert not normalized(without_debug("#if DEBUG\nlet observer = true\n#endif\n"))
    for bad in ("#if DEBUG\n#else\nchanged()\n#endif", "#if DEBUG\nunterminated()"):
        try:
            without_debug(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("unsafe-debug-directive-not-rejected")
    return 5


def verify(root):
    rows = []
    for relative in HOOKS:
        base = subprocess.check_output(["git", "-C", str(root), "show", BASE + ":" + relative]).decode()
        value = (root / relative).read_text()
        clean = without_debug(value)
        if normalized(clean) != normalized(base):
            raise ValueError("release-runtime-text-changed:" + relative)
        if "PurelineNativeDiagnosticRecorder" in clean:
            raise ValueError("unguarded-observer-hook:" + relative)
        rows.append({"path": relative, "base_sha256": sha(base.encode()),
                     "observed_sha256": sha(value.encode()),
                     "normalized_release_sha256": sha(normalized(clean)),
                     "release_operations_match_base": True})
    for relative in DEBUG_ONLY:
        value = (root / relative).read_text()
        if normalized(without_debug(value)):
            raise ValueError("new-observer-not-entirely-debug:" + relative)
        rows.append({"path": relative, "observed_sha256": sha(value.encode()),
                     "release_body_empty": True})
    project = (root / "iosapp/project.yml").read_text()
    target_start = project.index("  HTTrailRuntimeTests:")
    target_end = project.index("\n  HTTrailUITests:", target_start)
    test_target = project[target_start:target_end]
    resource = "      - path: RuntimeFixtures/NativeProductDiagnostic20261129\n        type: folder\n        buildPhase: resources\n        optional: true\n"
    if project.count(resource) != 1 or resource not in test_target:
        raise ValueError("diagnostic-fixtures-not-scoped-to-test-target")
    addition = "      - path: ImageFilterIntegration/Core/PurelineNativeDiagnosticRecorder.swift\n"
    debug = "      configs:\n        Debug:\n          SWIFT_ACTIVE_COMPILATION_CONDITIONS: \"$(inherited) DEBUG\"\n"
    if project.count(addition) != 1 or project.count(debug) != 2:
        raise ValueError("unexpected-observer-project-delta")
    original = subprocess.check_output(["git", "-C", str(root), "show", BASE + ":iosapp/project.yml"]).decode()
    restored = project.replace(resource, "").replace(addition, "").replace(debug, "")
    if normalized(restored) != normalized(original):
        raise ValueError("other-project-changes-present")
    return {"schema": 1, "passed": True, "product_behavior_base": BASE,
            "parser_controls": parser_controls(), "model_forwards": 0, "files": rows,
            "project_only_added_scoped_debug_source_flags_and_test_resource": True,
            "actual_swift_compilation_and_recorder_tests": "pending Mac slot"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = verify(args.root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as output:
        json.dump(result, output, indent=2, sort_keys=True); output.write("\n")
    print(json.dumps({"passed": True, "parser_controls": result["parser_controls"],
                      "runtime_hook_files": len(HOOKS), "entirely_debug_files": len(DEBUG_ONLY), "model_forwards": 0}))

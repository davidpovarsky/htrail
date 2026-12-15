#!/usr/bin/env python3
"""Prepare one fixed 108-prompt experiment; never load or run a model."""
from __future__ import annotations
import argparse, hashlib, json, re
from pathlib import Path

NATIVE_SHA256 = "8f411353a134d8c32fd9d6e309bc228481fce5b8dd46e867a864c0f4d139aedf"
COUNTS = {"woman": 8, "man": 8, "uncertain": 5, "notPerson": 6}
DOMAINS = (("original", None), ("painting", "painting"), ("drawing", "drawing"), ("illustration", "illustration"))

def transform(prompt, noun):
    if noun is None:
        return prompt, "unchanged-original"
    if re.search(r"\bphoto\b", prompt):
        result = re.sub(r"\bphoto\b", noun, prompt)
        if result.startswith("a illustration"):
            result = "an illustration" + result[len("a illustration"):]
        return result, "replace-photo-noun-and-correct-leading-indefinite-article"
    article = "an" if noun == "illustration" else "a"
    return f"{article} {noun} of {prompt}", "prefix-domain-of-unchanged-original"

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--native-reference", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    assert not args.output.exists(), "Never overwrite a frozen prompt proposal"
    body = args.native_reference.read_bytes()
    assert hashlib.sha256(body).hexdigest() == NATIVE_SHA256
    native = json.loads(body)
    original = native["promptConfigurationHash"].split("\n")
    assert len(original) == 27 and list(native["embeddings"]) == list(COUNTS)
    grouped, offset = {}, 0
    for name, count in COUNTS.items():
        grouped[name] = original[offset:offset+count];offset += count
    rows = []
    for domain, noun in DOMAINS:
        for name, prompts in grouped.items():
            for index, prompt in enumerate(prompts):
                rendered, rule = transform(prompt, noun)
                rows.append({"id": f"{domain}-{name}-{index+1:02d}", "domain": domain,
                    "class": name, "original_index_in_class": index,
                    "original_prompt": prompt, "prompt": rendered, "transformation": rule})
    assert len(rows) == len({r["id"] for r in rows}) == len({r["prompt"] for r in rows}) == 108
    assert [r["prompt"] for r in rows if r["domain"] == "original"] == original
    for domain, _ in DOMAINS:
        assert {name: sum(r["domain"] == domain and r["class"] == name for r in rows) for name in COUNTS} == COUNTS
    proposal = {
        "schema_version": 1, "candidate": "balanced-domain-bank-v1",
        "state": "proposed-unencoded-requires-integration-owner-review",
        "source_converter_commit": "5291eedb9b46fa978e36ccec4f5504b017afe809",
        "source_converter_sha256": "8ca2cf1416655a5d1698fb5a9138f5850242a9b813120fa7d6c1a79f2b52e03d",
        "native_reference_sha256": NATIVE_SHA256,
        "original_joined_prompts_sha256": hashlib.sha256("\n".join(original).encode()).hexdigest(),
        "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "domains": [domain for domain, _ in DOMAINS], "class_names": list(COUNTS),
        "per_domain_class_counts": COUNTS, "total_prompts": 108,
        "transformation": {
            "photo_templates": "Replace standalone photo with the domain noun; change leading a illustration to an illustration. Preserve every other character.",
            "other_templates": "Prefix a painting of, a drawing of, or an illustration of to the exact original prompt.",
            "scope": "Identical rule for all four classes; no image, person, artist, site or fixture identities are inputs."},
        "aggregation": {
            "prompt": "L2-normalize each encoder output in float32.",
            "domain_class": "Take the arithmetic mean of the original per-class prompt count within each domain, then L2-normalize.",
            "final_class": "Take the equal arithmetic mean of the four normalized domain-class vectors, then L2-normalize.",
            "domain_weights": {domain: 0.25 for domain, _ in DOMAINS},
            "output": "Four float32[512] class vectors in original class order; same runtime score/softmax contract."},
        "constraints": {"image_inference_calls": 0, "text_inference_calls": 0,
            "prompt_candidate_count": 1, "threshold_changes": False, "image_weight_changes": False,
            "native_or_remote_activation": False, "fresh34_calls": 0,
            "no_post_result_prompt_weight_selection": True},
        "rows": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(proposal, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps({"rows": len(rows), "sha256": hashlib.sha256(args.output.read_bytes()).hexdigest(),
                      "generator_sha256": proposal["generator_sha256"], "text_model_calls": 0, "image_model_calls": 0}))

if __name__ == "__main__": main()

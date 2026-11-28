#!/usr/bin/env python3
"""Encode one reviewed experimental text bank; no image models or activation."""
from __future__ import annotations
import argparse, ast, json, os, subprocess, time
from pathlib import Path
from qualify_existing_text_encoder import sha, utc

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True, type=Path)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    assert os.getuid() == plan["uid"] == 1002
    unified = [line.split(":",2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines() if line.startswith("0::")]
    assert len(unified) == 1 and plan["unit"]+".service" in Path(unified[0]).parts
    cgroup = Path("/sys/fs/cgroup")/unified[0].lstrip("/")
    controls = {name:(cgroup/name).read_text().strip() for name in ("cpu.max","memory.max","memory.high","pids.max")}
    quota, period = controls["cpu.max"].split()
    assert quota != "max" and 0 < int(quota) <= int(period)
    assert 0 < int(controls["memory.max"]) <= 1536*1024*1024
    assert 0 < int(controls["memory.high"]) <= 1024*1024*1024
    assert 0 < int(controls["pids.max"]) <= 128
    controls["oom_score_adj"] = Path("/proc/self/oom_score_adj").read_text().strip()
    assert int(controls["oom_score_adj"]) >= 700
    controls["OOMPolicy"] = subprocess.check_output(["systemctl","show",plan["unit"]+".service","-p","OOMPolicy","--value"],text=True).strip()
    assert controls["OOMPolicy"] == "stop"
    directory = Path(plan["outputs"]["root"])
    assert directory.parent == Path("/srv/pureline-poc/quality-20261128")
    directory.mkdir(exist_ok=False)
    journal = (directory/"events.jsonl").open("x")
    def event(record):
        journal.write(json.dumps(dict(utc=utc(),**record))+"\n");journal.flush();os.fsync(journal.fileno())
    report = {"schema":1,"started_utc":utc(),"plan_sha256":sha(args.plan),"script_sha256":sha(__file__),
        "observed_controls":controls,"image_model_calls":0,"text_model_calls":0,"fresh34_calls":0,
        "active_assets_changed":False,"encoded_complete":False,"integrity":{},"calls":[]}
    event({"stage":"begin","plan_sha256":report["plan_sha256"],"observed_controls":controls})
    try:
        for name, expected in plan["files"].items():
            path = Path(expected["path"]);actual = {"sha256":sha(path),"bytes":path.stat().st_size}
            assert actual["sha256"] == expected["sha256"], "input-hash-mismatch"
            if "bytes" in expected: assert actual["bytes"] == expected["bytes"], "input-size-mismatch"
            report["integrity"][name] = actual
        proposal = json.loads(Path(plan["files"]["proposal"]["path"]).read_text())
        assert proposal["total_prompts"] == len(proposal["rows"]) == 108
        assert proposal["class_names"] == plan["classes"] and proposal["domains"] == plan["domains"]
        assert list(proposal["aggregation"]["domain_weights"].values()) == [.25]*4
        rows = proposal["rows"]
        converter = ast.parse(Path(plan["files"]["converter"]["path"]).read_text())
        prompts = next(ast.literal_eval(statement.value) for statement in converter.body if isinstance(statement,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="PROMPTS" for t in statement.targets))
        original = [text for group in prompts.values() for text in group]
        assert [r["prompt"] for r in rows if r["domain"]=="original"] == original and len(original)==27
        native = json.loads(Path(plan["files"]["native_prompt_json"]["path"]).read_text())
        assert native["promptConfigurationHash"] == "\n".join(original)
        import hashlib
        import numpy as np
        import onnxruntime as ort
        import tokenizers
        from tokenizers import Tokenizer
        tokenizer = Tokenizer.from_file(plan["files"]["tokenizer.json"]["path"])
        tokens = []
        for row in rows:
            ids = tokenizer.encode(row["prompt"]).ids
            assert 2 <= len(ids) <= 77 and ids[0]==49406 and ids[-1]==49407
            tensor = np.zeros((1,77),dtype=np.int64);tensor[0,:len(ids)]=ids
            tokens.append((tensor,ids))
        options = ort.SessionOptions();options.intra_op_num_threads=1;options.inter_op_num_threads=1
        options.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL;options.graph_optimization_level=ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        started=time.perf_counter()
        session=ort.InferenceSession(plan["files"]["text.onnx"]["path"],sess_options=options,providers=["CPUExecutionProvider"])
        report["startup_ms"]=round((time.perf_counter()-started)*1000,3)
        inputs,outputs=session.get_inputs(),session.get_outputs()
        assert len(inputs)==len(outputs)==1
        assert inputs[0].name=="input_ids" and inputs[0].type=="tensor(int64)" and inputs[0].shape==["batch_size",77]
        assert outputs[0].name=="text_embeddings" and outputs[0].type=="tensor(float)" and outputs[0].shape==["batch_size",512]
        report["versions"]={"numpy":np.__version__,"onnxruntime":ort.__version__,"tokenizers":tokenizers.__version__}
        event({"stage":"before-first-forward","integrity":report["integrity"],"startup_ms":report["startup_ms"]})
        vectors=[]
        for row,(tensor,ids) in zip(rows,tokens,strict=True):
            started=time.perf_counter();report["text_model_calls"]+=1
            output=session.run(["text_embeddings"],{"input_ids":tensor})[0]
            duration=(time.perf_counter()-started)*1000
            assert output.shape==(1,512) and output.dtype==np.float32 and np.isfinite(output).all()
            norm=float(np.linalg.norm(output));assert norm>1e-12
            vectors.append(output[0].copy())
            item={"id":row["id"],"token_ids_before_padding":ids,"input_sha256":hashlib.sha256(tensor.tobytes()).hexdigest(),
                  "output_sha256":hashlib.sha256(output.tobytes()).hexdigest(),"output_norm":norm,"ms":round(duration,3)}
            report["calls"].append(item);event({"stage":"text-forward",**item})
        values=np.stack(vectors).astype(np.float32)
        def unit(vector):
            norm=float(np.linalg.norm(vector));assert np.isfinite(vector).all() and norm>1e-12
            result=vector/norm;assert np.isfinite(result).all() and abs(float(np.linalg.norm(result))-1)<1e-5
            return result.astype(np.float32)
        normalized=values/np.maximum(np.linalg.norm(values,axis=1,keepdims=True),1e-12)
        domain_means=[]
        for domain in plan["domains"]:
            per_class=[]
            for name,count in zip(plan["classes"],plan["class_counts"],strict=True):
                indexes=[i for i,r in enumerate(rows) if r["domain"]==domain and r["class"]==name]
                assert len(indexes)==count
                per_class.append(unit(normalized[indexes].mean(axis=0)))
            domain_means.append(np.stack(per_class))
        domain_means=np.stack(domain_means).astype(np.float32)
        final=np.stack([unit(domain_means[:,i,:].mean(axis=0)) for i in range(4)]).astype(np.float32)
        official=np.load(plan["files"]["official_prompt_npz"]["path"],allow_pickle=False)
        assert official["class_names"].tolist()==plan["classes"]
        references={"official_npz":official["embeddings"],"native_json":np.asarray([native["embeddings"][k] for k in plan["classes"]],dtype=np.float32)}
        def metrics(a,b):
            a=np.asarray(a,dtype=np.float64);b=np.asarray(b,dtype=np.float64);a/=np.linalg.norm(a);b/=np.linalg.norm(b)
            diff=a-b;return {"cosine":float(a@b),"max_abs":float(np.max(np.abs(diff))),"rms":float(np.sqrt(np.mean(diff*diff)))}
        tolerance=plan["comparison"]
        comparison={name:{reference:metrics(domain_means[0,i],vectors[i]) for reference,vectors in references.items()} for i,name in enumerate(plan["classes"])}
        assert all(m["cosine"]>=tolerance["minimum_cosine"] and m["max_abs"]<=tolerance["maximum_absolute_error"] and m["rms"]<=tolerance["maximum_rms_error"] for per_class in comparison.values() for m in per_class.values())
        report["original_domain_parity"]=comparison
        report["final_vs_original"]={name:metrics(final[i],domain_means[0,i]) for i,name in enumerate(plan["classes"])}
        identity="experimental-balanced-domain-bank-v1:sha256:"+plan["approved_manifest_sha256"]+":equal-domain-mean-v1"
        np.savez(directory/plan["outputs"]["npz"],class_names=np.asarray(plan["classes"]),embeddings=final)
        np.savez(directory/plan["outputs"]["diagnostic_vectors"],prompt_vectors=values,domain_class_vectors=domain_means,class_vectors=final)
        experimental={"model":"MobileCLIP2-S2","promptConfigurationHash":identity,
            "embeddings":{name:final[i].astype(float).tolist() for i,name in enumerate(plan["classes"])},
            "experimental":True,"bankIdentity":identity,"promptManifestSHA256":plan["approved_manifest_sha256"],
            "aggregation":plan["aggregation"],"modelProvenance":plan["model_provenance"],
            "qualificationPlanSHA256":report["plan_sha256"],"imageValidationPerformed":False,
            "originalPromptBankPreserved":True,"runtimeThresholdsChanged":False}
        (directory/plan["outputs"]["native_json"]).write_text(json.dumps(experimental,indent=2)+"\n")
        report["artifacts"]={name:{"filename":plan["outputs"][name],"sha256":sha(directory/plan["outputs"][name]),"bytes":(directory/plan["outputs"][name]).stat().st_size} for name in ("npz","native_json","diagnostic_vectors")}
        report["bank_identity"]=identity
        report["raw_class_vectors_sha256"]=hashlib.sha256(np.ascontiguousarray(final).tobytes()).hexdigest()
        report["all_domain_vectors_finite_unit"]=bool(np.isfinite(domain_means).all() and np.all(np.abs(np.linalg.norm(domain_means,axis=2)-1)<1e-5))
        report["all_final_vectors_finite_unit"]=bool(np.isfinite(final).all() and np.all(np.abs(np.linalg.norm(final,axis=1)-1)<1e-5))
        assert report["all_domain_vectors_finite_unit"] and report["all_final_vectors_finite_unit"]
        report["encoded_complete"]=True
    except Exception as error:
        report["error_type"]=type(error).__name__
        report["error_category"]=error.args[0] if error.args and error.args[0] in {"input-hash-mismatch","input-size-mismatch"} else "encoding-control-or-runtime-failure"
    finally:
        report["finished_utc"]=utc();report["resource_counters"]={name:(cgroup/name).read_text().strip() for name in ("memory.events","memory.peak","cpu.stat")}
        (directory/"receipt.json").write_text(json.dumps(report,indent=2)+"\n")
        event({"stage":"end","encoded_complete":report["encoded_complete"],"text_model_calls":report["text_model_calls"],"image_model_calls":0})
        journal.close();print(json.dumps({key:report.get(key) for key in ("encoded_complete","text_model_calls","image_model_calls","error_type","artifacts","raw_class_vectors_sha256","resource_counters")}),flush=True)
    return 0 if report["encoded_complete"] else 1

if __name__=="__main__":raise SystemExit(main())

#!/usr/bin/env python3
"""Security and identity controls for request-scoped ONNX reuse (no AI samples)."""
import argparse, gc, json, sys, threading, weakref
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from downstream.inference_memo import RequestInferenceMemo, RequestMemoPipeline

class Session:
    def __init__(self):self.calls=0
    def run(self, feeds, output_names=None):
        self.calls+=1
        return [np.asarray(next(iter(feeds.values()))) * 2]

rows=[]
def check(name, fn):
    fn();rows.append({"id":name,"passed":True})

def basic():
    memo=RequestInferenceMemo();raw=Session();session=memo.wrap("clip",raw)
    tensor=np.arange(32,dtype=np.float32).reshape(1,2,4,4)
    with memo.inspection() as state:
        first=session.run({"x":tensor}); first[0][0,0,0,0]=999
        second=session.run({"x":tensor})
        assert raw.calls==1 and state.hits==1 and second[0][0,0,0,0]==0
        second[0].fill(-1)
        third=session.run({"x":tensor})
        assert np.array_equal(third[0],tensor*2) and raw.calls==1
check("exact-input-reuse-and-output-mutation-isolation",basic)

def identity():
    memo=RequestInferenceMemo();raw=Session();a=memo.wrap("a",raw);b=memo.wrap("b",raw)
    original=np.arange(8,dtype=np.float32).reshape(2,4)
    with memo.inspection():
        a.run({"x":original});a.run({"x":original.copy()})
        a.run({"x":original.reshape(4,2)})
        a.run({"x":original.astype(np.float64)})
        a.run({"y":original})
        a.run({"x":original},["named"])
        b.run({"x":original})
        changed=original.copy();changed[0,0]=1;a.run({"x":changed})
    assert raw.calls==7
check("shape-dtype-feed-output-name-model-and-pixel-identity",identity)

def strided():
    memo=RequestInferenceMemo();raw=Session();session=memo.wrap("m",raw)
    value=np.arange(16,dtype=np.float32).reshape(4,4)[:,::2]
    with memo.inspection():
        a=session.run({"x":value});b=session.run({"x":np.ascontiguousarray(value)})
        assert np.array_equal(a[0],b[0]) and raw.calls==1
check("strided-and-contiguous-equal-tensors",strided)

def request_isolation():
    memo=RequestInferenceMemo();raw=Session();session=memo.wrap("m",raw);value={"x":np.ones(3)}
    with memo.inspection():session.run(value)
    with memo.inspection() as state:
        session.run(value);assert state.hits==0
    session.run(value);session.run(value)
    assert raw.calls==4
check("new-request-and-unscoped-calls-never-reuse",request_isolation)

def nested():
    memo=RequestInferenceMemo();raw=Session();session=memo.wrap("m",raw);value={"x":np.ones(3)}
    with memo.inspection() as outer:
        session.run(value)
        with memo.inspection() as inner:
            session.run(value);assert inner.hits==0
        session.run(value)
        assert outer.hits==1 and raw.calls==2
check("nested-inspections-restore-isolated-outer-scope",nested)

def errors():
    memo=RequestInferenceMemo()
    class Failing:
        calls=0
        def run(self,*args):
            self.calls+=1
            if self.calls==1:raise ValueError("fixture")
            return [np.ones(3)]
    raw=Failing();session=memo.wrap("m",raw)
    with memo.inspection() as state:
        try:session.run({"x":np.ones(3)})
        except ValueError:pass
        session.run({"x":np.ones(3)})
        assert raw.calls==2 and state.hits==0
check("failure-is-not-cached",errors)

def cleanup():
    memo=RequestInferenceMemo();raw=Session();session=memo.wrap("m",raw);refs=[]
    class FailingPipeline:
        def filter_bytes(self,*args):
            session.run({"x":np.ones(256)})
            state=memo._request.get();refs.append(state)
            refs.append(weakref.ref(next(iter(state.entries.values()))[0][0]))
            raise RuntimeError("fixture")
    pipeline=RequestMemoPipeline(FailingPipeline(),memo)
    try:pipeline.filter_bytes(b"fixture","image/fixture")
    except RuntimeError:pass
    gc.collect()
    assert memo._request.get() is None and not refs[0].entries and refs[1]() is None
check("exception-clears-owned-output-arrays-and-context",cleanup)

def bounded():
    memo=RequestInferenceMemo(maximum_bytes=8192,maximum_entries=3)
    raw=Session();session=memo.wrap("m",raw)
    with memo.inspection() as state:
        for n in range(40):
            session.run({"x":np.full(256,n,dtype=np.float32)})
            assert state.retained_bytes<=8192 and len(state.entries)<=3
        assert state.evictions>0 and state.peak_bytes<=8192
check("byte-and-entry-bounds-with-repeated-eviction",bounded)

def oversized():
    memo=RequestInferenceMemo(maximum_bytes=4096)
    raw=Session();session=memo.wrap("m",raw);value={"x":np.ones(1024,dtype=np.float64)}
    with memo.inspection() as state:
        session.run(value);session.run(value)
        assert not state.entries and raw.calls==2 and state.hits==0
check("oversized-output-never-retained",oversized)

def lru():
    memo=RequestInferenceMemo(maximum_entries=2);raw=Session();session=memo.wrap("m",raw)
    with memo.inspection():
        for n in (1,2,1,3,1,2):session.run({"x":np.array([n])})
    assert raw.calls==4
check("lru-keeps-recent-entry-and-recomputes-evicted-entry",lru)

def thread_isolation():
    memo=RequestInferenceMemo();barrier=threading.Barrier(2)
    raw=Session();session=memo.wrap("m",raw);value={"x":np.ones(3)}
    def run(_):
        with memo.inspection() as state:
            session.run(value);barrier.wait()
            session.run(value);return state.hits
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(run,range(2)))==[1,1]
    assert raw.calls==2 and memo._request.get() is None
check("concurrent-threads-isolate-request-stores",thread_isolation)

def telemetry():
    memo=RequestInferenceMemo();raw=Session();session=memo.wrap("m",raw)
    class Pipeline:
        def filter_bytes(self,*args):
            value={"x":np.ones(3)}
            session.run(value);session.run(value)
            return SimpleNamespace(response={})
    result=RequestMemoPipeline(Pipeline(),memo).filter_bytes(b"fixture","image/fixture")
    metrics=result.response["pipeline"]["inferenceReuse"]
    assert metrics["exactTensorCalls"]==2 and metrics["reusedTensorCalls"]==1
    assert memo._request.get() is None and set(metrics)=={"scope","exactTensorCalls","reusedTensorCalls","evictions","peakRetainedBytes"}
check("telemetry-is-aggregate-and-scope-cleans-after-success",telemetry)

def nonarray():
    memo=RequestInferenceMemo();raw=Session();session=memo.wrap("m",raw)
    with memo.inspection() as state:
        session.run({"x":[1,2]});session.run({"x":[1,2]})
        assert raw.calls==2 and not state.entries
check("unsupported-input-types-bypass-reuse",nonarray)

p=argparse.ArgumentParser();p.add_argument("--output",type=Path,required=True);args=p.parse_args()
assert not args.output.exists(),"Refuse to overwrite evidence"
report={"schema":1,"created_utc":datetime.now(timezone.utc).isoformat(),"passed":True,"cases":len(rows),
        "actual_model_inference":False,"independent_accuracy_samples":0,"rows":rows}
args.output.parent.mkdir(parents=True,exist_ok=True)
args.output.write_text(json.dumps(report,indent=2)+"\n")
print(json.dumps({"passed":True,"cases":len(rows)}))

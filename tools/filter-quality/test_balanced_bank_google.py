#!/usr/bin/env python3
"""Focused acceptance guards for the new explicit bank runner; no learned models."""
from types import SimpleNamespace
import io
from PIL import Image
from qualify_balanced_bank_google import evaluate_outcome

def outcome(action, *, complete=True, positive=True, allow=True, cache=False):
    b=io.BytesIO();Image.new("RGB",(8,8),"navy").save(b,format="PNG")
    d=SimpleNamespace(action=SimpleNamespace(value=action),model_evidence_complete=complete)
    d.to_dict=lambda:{"action":action,"modelEvidenceComplete":complete}
    return SimpleNamespace(decision=d,cache_hit=cache,
                           replacement_bytes=None if action=="allow" else b.getvalue(),
                           response={"pipeline":{"inputCoverage":{"blockEvidenceSufficient":positive,
                                                                 "allowEvidenceComplete":allow}}})
checks=[
 ("complete-allow",outcome("allow"),"allow",True),
 ("allow-incomplete-coverage",outcome("allow",allow=False),"allow",False),
 ("positive-protected-blur",outcome("blur"),"block",True),
 ("blur-without-positive-proof",outcome("blur",positive=False),"block",False),
 ("error-placeholder-not-recognition",outcome("replace"),"block",False),
 ("incomplete-not-recognition",outcome("blur",complete=False),"block",False),
 ("cache-hit-rejected",outcome("allow",cache=True),"allow",False),
 ("wrong-recognized-class",outcome("allow"),"block",False),
]
for name,value,label,expected in checks:
    result=evaluate_outcome(value,b"original-body",label)
    assert result["correct"] is expected,name
print("8/8 acceptance controls PASS; model sessions=0, forwards=0")

"""Provenance/isolation controls with synthetic vectors; no model sessions."""
import hashlib, json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from experimental_prompt_runtime import CLASSES, read_verified_bank, build_with_experimental_bank

class Controls(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        original=np.zeros((4,512),dtype=np.float32);original[np.arange(4),np.arange(4)]=1
        candidate=np.roll(original,4,axis=1)
        self.original=original
        self.write("original.npz",original);self.write("candidate.npz",candidate)
        self.spec={"npz_path":str(self.root/"candidate.npz"),"npz_sha256":self.sha("candidate.npz"),
            "original_npz_path":str(self.root/"original.npz"),"original_npz_sha256":self.sha("original.npz"),
            "manifest_sha256":"a"*64,"identity":"experimental-balanced-domain-bank-v1:sha256:"+"a"*64+":equal-domain-mean-v1"}
    def tearDown(self):self.temp.cleanup()
    def sha(self,name):return hashlib.sha256((self.root/name).read_bytes()).hexdigest()
    def write(self,name,values):np.savez(self.root/name,class_names=np.asarray(CLASSES),embeddings=values)
    def bank(self):return read_verified_bank(self.spec,allowed_root=self.root)
    def settings(self,enabled=False):
        data={"cache":{"enabled":enabled},"policy":{"woman_min_score":.20},"processing":{"maximum_person_crops":12}}
        return SimpleNamespace(data=data,section=lambda name:data[name])
    def runtime(self):
        cache=SimpleNamespace(enabled=False,namespace="original",stats=lambda:{"memoryEntries":0})
        classifier=SimpleNamespace(class_names=CLASSES.copy(),temperature=100.,embeddings=self.original.copy())
        base=SimpleNamespace(mobileclip=SimpleNamespace(inner=classifier),cache=cache,runtime_info={})
        return SimpleNamespace(pipeline=base)
    def test_only_prototypes_and_cache_identity_change(self):
        settings=self.settings();before=json.dumps(settings.data,sort_keys=True);runtime=self.runtime()
        result,proof=build_with_experimental_bank(lambda s:runtime,settings,self.bank())
        self.assertIs(result,runtime);self.assertEqual(json.dumps(settings.data,sort_keys=True),before)
        self.assertFalse(result.pipeline.mobileclip.inner.embeddings.flags.writeable)
        self.assertNotEqual(result.pipeline.cache.namespace,"original")
        self.assertEqual(proof["settingsSHA256Before"],proof["settingsSHA256After"])
        self.assertEqual(self.sha("original.npz"),self.spec["original_npz_sha256"])
    def test_enabled_cache_rejected_before_builder(self):
        called=[]
        with self.assertRaisesRegex(ValueError,"disabled-cache"):
            build_with_experimental_bank(lambda s:called.append(1),self.settings(True),self.bank())
        self.assertEqual(called,[])
    def test_tampered_bytes_rejected(self):
        with (self.root/"candidate.npz").open("ab") as stream:stream.write(b"tamper")
        with self.assertRaisesRegex(ValueError,"hash-mismatch"):self.bank()
    def test_matching_hash_does_not_accept_nonfinite_vectors(self):
        values=self.original.copy();values[0,0]=np.nan;self.write("candidate.npz",values)
        self.spec["npz_sha256"]=self.sha("candidate.npz")
        with self.assertRaisesRegex(ValueError,"invalid-class-vectors"):self.bank()
    def test_rejects_bank_already_changed_before_injection(self):
        runtime=self.runtime();runtime.pipeline.mobileclip.inner.embeddings=np.roll(self.original,1,axis=1)
        with self.assertRaisesRegex(ValueError,"original-prototypes"):
            build_with_experimental_bank(lambda s:runtime,self.settings(),self.bank())
    def test_rejects_unexpected_settings_mutation(self):
        def builder(settings):settings.data["policy"]["woman_min_score"]=.01;return self.runtime()
        with self.assertRaisesRegex(ValueError,"settings-mutated"):
            build_with_experimental_bank(builder,self.settings(),self.bank())

if __name__=="__main__":unittest.main()

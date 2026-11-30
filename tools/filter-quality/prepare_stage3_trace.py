import sys,json,hashlib,math,copy,argparse,resource
from pathlib import Path
sys.path.insert(0,"/srv/pureline-poc/quality-20261128/cpu-fp16-qualification-20261128/deps")
import onnx
from onnx import numpy_helper
parser=argparse.ArgumentParser()
parser.add_argument("--output-dir",type=Path,required=True)
args=parser.parse_args()
assert not args.output_dir.exists()
import onnxruntime as ort
from onnxruntime.capi import _pybind_state as registry
assert ort.__version__=="1.27.0"
schemas=[s for s in registry.get_all_operator_schema()if s.name=="NhwcFusedConv"and s.domain=="com.microsoft"and s.since_version==1]
assert len(schemas)==1
schema=schemas[0]
schema_proof={"name":schema.name,"domain":schema.domain,"version":schema.since_version,"doc":schema.doc,"inputs":[{"name":v.name,"type":v.typeStr,"description":v.description}for v in schema.inputs],"outputs":[{"name":v.name,"type":v.typeStr,"description":v.description}for v in schema.outputs]}
assert "channels-last" in schema.inputs[0].description and "[M, C/group, kH, kW]" in schema.inputs[1].description
p=Path("/srv/pureline-poc/quality-20261128/cpu-fp16-remaining-trace-20261129-01/candidate.compatible-schema.trace.onnx")
source_digest=hashlib.sha256(p.read_bytes()).hexdigest()
assert source_digest=="eb6e21c9cb1e1c333f8d162b5d6127dea3254a1eacaf81aced3179a3dbb6c905"
m=onnx.load(p,load_external_data=False)
types={}
for v in [*m.graph.input,*m.graph.value_info,*m.graph.output]:
 t=v.type.tensor_type;shape=[d.dim_value if d.HasField("dim_value")else None for d in t.shape.dim]
 if all(type(d)is int and d>0 for d in shape):types[v.name]=(t.elem_type,shape)
producers={v:n for n in m.graph.node for v in n.output}
idx={v:i for i,n in enumerate(m.graph.node)for v in n.output}
start="/visual/trunk/stages.2/blocks/blocks.23/Add_output_0";end="/visual/trunk/stages.3/blocks/blocks.0/Add_1_output_0"
nodes=list(m.graph.node)[idx[start]:idx[end]+1]
targets={v for n in nodes for v in n.output};missing=targets-set(types);proofs=[]
initializers={v.name:v for v in m.graph.initializer}
def attr(n):return {a.name:onnx.helper.get_attribute_value(a)for a in n.attribute}
def ints(name):
 t=initializers[name];assert t.data_type in {6,7} and math.prod(t.dims)<=16
 return list(map(int,numpy_helper.to_array(t).reshape(-1)))
def add(name,value,n,rule,parents,constants=None):
 if name in types:
  assert types[name]==value
  return False
 types[name]=value
 proofs.append({"name":name,"dtype":value[0],"shape":value[1],"rule":rule,"operator":n.name,"operator_sha256":hashlib.sha256(n.SerializeToString()).hexdigest(),"parent_descriptors":{v:types[v]for v in parents},"constants":constants})
 return True
for turn in range(4):
 changed=False
 for n in nodes:
  a=attr(n)
  if n.op_type=="Transpose":
   perm=list(a["perm"])
   if n.input[0]in types:
    dtype,shape=types[n.input[0]];assert sorted(perm)==list(range(len(shape)))
    changed|=add(n.output[0],(dtype,[shape[i]for i in perm]),n,"Transpose preserves dtype; output axis j=input axis perm[j]",[n.input[0]])
   elif n.output[0]in types:
    dtype,shape=types[n.output[0]];assert sorted(perm)==list(range(len(shape)))
    original=[None]*len(shape)
    for j,i in enumerate(perm):original[i]=shape[j]
    changed|=add(n.input[0],(dtype,original),n,"Inverse bijective Transpose from existing typed output",[n.output[0]])
  elif n.op_type=="Cast"and n.input[0]in types:
   changed|=add(n.output[0],(int(a["to"]),list(types[n.input[0]][1])),n,"Cast preserves shape; exact to attribute defines dtype",[n.input[0]])
  elif n.op_type=="Split"and n.input[0]in types:
   dtype,shape=types[n.input[0]];axis=int(a.get("axis",0));axis%=len(shape);sizes=ints(n.input[1]);assert sum(sizes)==shape[axis] and len(sizes)==len(n.output)
   for output,size in zip(n.output,sizes,strict=True):
    target=list(shape);target[axis]=size;changed|=add(output,(dtype,target),n,"Split exact integer axis/sizes partition input dimension",[n.input[0]],{"split_sizes":sizes,"axis":axis,"initializer_sha256":hashlib.sha256(initializers[n.input[1]].SerializeToString()).hexdigest()})
  elif n.op_type=="NhwcFusedConv"and n.domain=="com.microsoft"and n.input[0]in types and n.output[0]not in types:
   dtype,shape=types[n.input[0]]
   # Only the remaining typed SE1x1 Relu node matches; other optimized
   # convolutions are proved from their declared inverse-Transpose outputs.
   if len(shape)==4 and shape[1:3]==[1,1] and a.get("activation")==b"Relu":
    assert len(n.input)==3 and len(n.output)==1
    assert a=={"pads":[0,0,0,0],"kernel_shape":[1,1],"strides":[1,1],"group":1,"dilations":[1,1],"auto_pad":b"NOTSET","activation":b"Relu"}
    weight,bias=initializers[n.input[1]],initializers[n.input[2]]
    assert dtype==weight.data_type==bias.data_type==10
    assert list(weight.dims)[1:]==[shape[3],1,1] and list(bias.dims)==[weight.dims[0]]
    out=[shape[0],1,1,int(weight.dims[0])]
    changed|=add(n.output[0],(dtype,out),n,"Registered NhwcFusedConv schema: NHWC; original OIHW1x1 filter, zero pads, unit strides/dilations, group1 and Relu preserve spatial shape and dtype",[n.input[0]],{"weight_dimensions":list(weight.dims),"bias_dimensions":list(bias.dims),"weight_sha256":hashlib.sha256(weight.SerializeToString()).hexdigest(),"bias_sha256":hashlib.sha256(bias.SerializeToString()).hexdigest()})
  elif n.op_type=="Squeeze"and n.input[0]in types:
   dtype,shape=types[n.input[0]];axes=[axis%len(shape)for axis in ints(n.input[1])];assert len(axes)==len(set(axes))and all(shape[i]==1 for i in axes)
   target=[value for i,value in enumerate(shape)if i not in axes]
   changed|=add(n.output[0],(dtype,target),n,"Squeeze removes exactly declared singleton axes; dtype unchanged",[n.input[0]],{"axes":axes,"initializer_sha256":hashlib.sha256(initializers[n.input[1]].SerializeToString()).hexdigest()})
 if not changed:break
remaining=targets-set(types)
def byte(name):
 dtype,shape=types[name];return math.prod(shape)*{1:4,10:2,7:8,6:4,9:1,11:8}[dtype]
selected=[{"name":v,"node":n.name,"op":n.op_type,"index":idx[v],"dtype":types[v][0],"shape":types[v][1],"bytes":byte(v)}for n in nodes for v in n.output if v in types]
extra=set(v.name for v in m.graph.output)-targets
assert not remaining and len(missing)==len(proofs)==14 and len(selected)==74
last="/visual/trunk/stages.3/blocks/blocks.3/Add_1_output_0"
for name in [last,"embedding"]:
 dtype,shape=types[name]
 selected.append({"name":name,"node":producers[name].name,"op":producers[name].op_type,
                  "index":idx[name],"dtype":dtype,"shape":shape,"bytes":byte(name)})
total=sum(x["bytes"]for x in selected)
assert total==10010688 and total<=12*1024*1024 and len(selected)==76
original_info={v.name:v.SerializeToString()for v in m.graph.value_info}
assert not (missing&set(original_info))
embedding=next(v for v in m.graph.output if v.name=="embedding")
embedding_bytes=embedding.SerializeToString()
def core(model,extra_names):
 c=copy.deepcopy(model)
 del c.graph.output[:]
 kept=[v for v in c.graph.value_info if v.name not in extra_names]
 del c.graph.value_info[:];c.graph.value_info.extend(kept)
 return hashlib.sha256(c.SerializeToString()).hexdigest()
before_core=core(m,set())
candidate=copy.deepcopy(m)
del candidate.graph.output[:]
for row in proofs:
 candidate.graph.value_info.append(onnx.helper.make_tensor_value_info(row["name"],row["dtype"],row["shape"]))
for row in selected:
 candidate.graph.output.append(copy.deepcopy(embedding)if row["name"]=="embedding"else onnx.helper.make_tensor_value_info(row["name"],row["dtype"],row["shape"]))
assert core(candidate,missing)==before_core
assert all(next(v for v in candidate.graph.value_info if v.name==name).SerializeToString()==raw for name,raw in original_info.items())
assert next(v for v in candidate.graph.output if v.name=="embedding").SerializeToString()==embedding_bytes
onnx.checker.check_model(candidate)
args.output_dir.mkdir()
target=args.output_dir/"candidate.stage3-all-boundaries.onnx"
with target.open("xb")as f:f.write(candidate.SerializeToString())
assert hashlib.sha256(p.read_bytes()).hexdigest()==source_digest
receipt={"schema":1,"source_path":str(p),"source_sha256":source_digest,"trace_graph_path":str(target),"trace_graph_sha256":hashlib.sha256(target.read_bytes()).hexdigest(),"trace_graph_bytes":target.stat().st_size,
"script_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),"source_window":{"start_index":idx[start],"end_index":idx[end],"start_tensor":start,"end_tensor":end},
"selected":selected,"selected_count":len(selected),"selected_output_bytes":total,"maximum_output_bytes":12*1024*1024,
"derived_descriptor_count":len(proofs),"derivations":proofs,"registered_schema":schema_proof,
"proof":{"all_nodes_initializers_attributes_inputs_opsets_functions_other_metadata_identical":True,"existing_value_info_byte_identical":True,"original_embedding_declaration_byte_identical":True,"only14_proved_value_info_added":True,"output_annotations_only_changed":True,"core_sha256_excluding_only_outputs_and_added_descriptors":before_core},
"checker_passed":True,"model_sessions":0,"model_forwards":0,"old_diagnostic_outputs_replaced":True,
"peak_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
"causal_requirements":{"embedding_raw_sha256":"34f4b3efd43fd77d16449c5a4fbf63efdf2ed14022e3f5619f8f3ced7a50e104","stage2_raw_sha256":"a6f683c29d177eb6cf49299c940fc8eb84214fc940edd2a91b1ce3c5dbdb2fc3","stage3_last_raw_sha256":"40a20bef8d5e7ae44df1c18f49e57d764d680a9fe43fb70bfb9f5653e47c37fd"}}
with(args.output_dir/"preparation-receipt.json").open("x")as f:json.dump(receipt,f,indent=2);f.write("\n")
print(json.dumps({k:v for k,v in receipt.items()if k not in ["selected","derivations","registered_schema"]}))

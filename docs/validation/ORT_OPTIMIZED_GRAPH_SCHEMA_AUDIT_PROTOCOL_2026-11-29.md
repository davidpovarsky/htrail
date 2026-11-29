# Read-only ORT optimized-graph registry inventory

This root-authorized static scope opens no model session and performs no
forward. It inspects only the saved run03 optimized graph, pinned
ORT1.27.0 native schema/kernel metadata, and the frozen15 boundary names.
It enumerates missing imported domains and used node/operator identities,
then all registered schemas and CPU/other-provider kernel version ranges
for those used operators. A kernel interval alone must not be represented
as an exact omitted opset version. No missing import is synthesized.

The graph file, reference plan, boundary proof, diagnostic source and
existing ONNX tooling are hashed. The graph is not saved or modified.
The exact original15 boundary names are compared to surviving optimized
producers and known descriptors, without substituting new names/shapes.
This does not localize NaNs. Any metadata repair or one-forward trace
continuation requires a new reviewed plan; the two saved zero calls
must not be repeated.

Unit bounds: UID/GID1002, CPU100%, High768MiB/Max1GiB, OOMScore700/stop,
Tasks128, Runtime60s. AST source audit found no Session/load_session/run
call. Syntax compilation completed locally. The actual registry APIs and
graph remain runtime verification, not assumed successful.

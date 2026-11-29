# Zero diagnostic setup receipts, 29 November 2026

Neither setup attempt opened a model session or attempted a forward. The
original numerical failure remains unresolved. No candidate was changed.

Attempt 01, source `1881ba1`, ended at 00:00:51.010 UTC because the diagnostic
had omitted the converter's existing isolated ONNX package path. Its complete
receipts remain preserved. The path and package were then pinned in source
`8fba269`, without installation or changes to the active environment.

Attempt 02 ran from 00:08:22.029 to 00:08:30.701 UTC. All 1,061 dependency
inventory files matched. The imported ONNX source and distribution were both
version 1.17.0. Existing NumPy 2.3.5 and ORT 1.27.0 module objects, paths,
versions and entry-point hashes remained unchanged after adding the tooling
path. This establishes the narrow bootstrap correction.

The static selector then rejected
`unknown-terminal-shape-or-type:/Expand_output_0`. The stored metadata did
not provide the required bounded floating descriptor. This alone does not
prove a computation failure, tensor value or exact missing dimension.
The selector's guard was retained. The job stopped before both zero references
and the optional trace. There are no raw 512-vectors or optimized execution
graphs from either attempt.

The original graph's static constant/type audit was saved. Candidate boundary
preparation did not complete. The source and model CPU slot was explicitly
released after the failure. No precision repair, guessed dimension or image
call was made.

All recorded memory event counters remained zero. Systemd retained a
MemoryPeak of 110,858,240 bytes and CPU usage of 5.267956 seconds; the child
reported peak process RSS of 369,208 KiB. Both observations are preserved
without treating their accounting scopes as interchangeable. The unit bounds
remained CPU 100%, MemoryHigh 768 MiB/Max 1 GiB, OOMScore 700/OOMPolicy stop,
TasksMax 128 and RuntimeMax 120 seconds. Production remained active with
PID 2286638 and NRestarts 2 at the post-run snapshot.

Exact run/input/resource files are under
`tools/filter-quality/evidence/fp16-zero-diagnostic-boundary-failure-20261129/`.
Its manifest records source paths, sizes and hashes. The earlier import
failure remains under `fp16-zero-diagnostic-setup-failure-20261129/`.

The first attempt to write this archival report failed at script parsing,
before file operations. The corrected archival operation did not rerun the
diagnostic. A separately reviewed static dimension proof is needed before
another diagnostic session is considered. No quality, performance or release
gate passed from these setup attempts.

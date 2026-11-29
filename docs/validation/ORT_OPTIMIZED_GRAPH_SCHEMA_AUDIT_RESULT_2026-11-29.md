# Optimized ORT graph: compatible schema metadata, 29 November 2026

The static inventory completed at 00:32:18.543 UTC after 7.789 seconds,
with zero model sessions and zero forwards. It made no graph mutation.
Source: 0fecd4d101f6cb7413467b675ffa4678667ed7ad.

The saved optimized graph has 775 nodes and exactly one node in an
unimported domain: com.ms.internal.nhwc GlobalAveragePool, node
/visual/trunk/head/global_pool/pool/GlobalAveragePool_token_474.
The pinned ORT 1.27.0 binary registers exactly one schema for this
operator/domain, since_version 1. Its CPU kernel supports version
[1, 2147483647] for tensor(float16). Other operators in that internal
domain have multiple schema versions; their versions must not be
mistaken for this operator's schema.

Thus import (com.ms.internal.nhwc, 1) names the uniquely registered
compatible schema for the only used operator. The exact omitted
original import version is unknown. We do not claim to recover it,
and a kernel interval alone would not prove it.

All 15 frozen selected tensor names survive optimization. Every
known dtype, shape and byte count matches the original frozen
descriptor, totalling 2,876,424 bytes. No substitute boundaries
or enlarged caps are needed. The optimized graph file remains
SHA256 0a7cd7171c14db979268db2875dce41d63b45278275898e6c26b2385c02f0791.
Its normalized core excluding only outputs is
e018e8ca736586c2c6b37e265dc35d3bf023ee1abb095787ddc0ffb1316ec6c7.

ORT native module SHA256:
4ec12754e38ce571d5d0f14d6658e9646ae7f36a9eab3abe63c1bae06886ba5c.
ORT build records git commit 8f0278c77b. Registry APIs queried metadata
only; no InferenceSession was constructed.

Live cgroup peak was 524,668,928 bytes, process peak RSS 323,056 KiB,
and all memory.events were zero. The distinct post-exit systemd
MemoryPeak 10,838,016 bytes and CPU 1.876237 seconds are retained
without replacing the live peak. The CPU slot was explicitly
released, then the empty exited unit was stopped.

Exact raw receipts, launch, post-run resource snapshot and manifest
are under tools/filter-quality/evidence/ort-optimized-schema-audit-20261129/.
Registry receipt SHA256:
536f347659339641737a490552b1dd86bc1ea96aa9c29ea39fdb6c9ba9333a5a.
An initial source transfer failed before writes because a JSON boolean
was embedded as Python; correcting the transfer did not rerun this
static unit or any model.

Root conditionally permits a separately frozen continuation that
adds only the compatible missing import and the existing 15 trace
output declarations, proving every other byte of graph computation
and imports unchanged. It may make only the one remaining zero
forward and must compare exact final raw bytes with the saved NaN
vector. That continuation is not executed by this evidence commit.
There is still no internal NaN localization or precision repair.

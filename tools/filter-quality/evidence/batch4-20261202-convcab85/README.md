# Batch4 source export and frozen numerical parity
The one source export and the one46-row parity run completed successfully. Original receipts are copied byte-for-byte. The exported143,048,878-byte ONNX remains in the named owned lab and is not inserted into Git.

Numerical qualification:46/46 rows passed the frozen limits and exact class/ranking/threshold decisions in original and balanced banks; max embedding absolute delta2.2351741790771484e-7; min cosine0.9999999999992415; none of46 embeddings was bitwise identical. This is numerical parity on previously consumed inputs, not new accuracy.

Observed speed did not justify a batch replay adapter: original46 calls12.196849s;12 batch4 calls13.325806s for48 slots. No batch4 activation or full-pipeline performance claim.

Export peak3,000,545,280 bytes within4GiB; parity peak796,422,144 bytes within1.5GiB. The parity cap was larger than the prior1GiB thread probe. Neither proves production two-worker/2GiB fit.

Postflight audit separately confirms exact checkpoint bytes, absence of nested/local/FP16 graphs, and absence of the pinned ORT constructor fallback's mandatory stdout markers in complete captured output. The original parity receipt's two-session count is an outer-call count, not a retroactively instrumented native counter. Six later constructor/run-budget controls use the actual pinned Python constructor with controlled native failures and zero real native model work.

Original implementation checkout was unavailable. This new source export uses the exact retained Apple checkpoint/revision plus newly pinned Apple implementation48faa0fea4b08d74188b3841771aca6ff2c92852 and OpenCLIP6f939057c792a2f3d4d58df748de60ca47c4aed4. See acquisition/source locks and original frozen plan.

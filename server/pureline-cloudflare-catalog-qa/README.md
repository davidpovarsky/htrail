# Pureline Cloudflare catalogue QA component

This is a separate administrative, metadata-only component. It uses the official Cloudflare Python SDK and the read-only Resource Library applications endpoint, with cursor pagination, strict record counts, duplicate detection, atomic snapshots and freshness metadata. It requests only id and name. It does not infer application identity from network traffic or change traffic handling, TLS inspection, certificate validation, routing, or image-filter policy. Catalog presence does not establish TLS compatibility.

## Setup

Use a private environment with the pinned SDK in requirements.txt. The account administrator must supply an authorized Resource Library Read token via an existing protected file. Never commit or log token, account identifiers, live catalog snapshots or account data. Do not use a credential with write privileges.

Run catalog.py --help for refresh, status and lookup. Refresh reads the provider through the SDK, verifies the entire count, then atomically replaces the private snapshot; status and lookup use the snapshot offline. A seven-day freshness indicator is informational, not an enforcement input. The operator selects QA application names, and qa_catalog_report.py annotates those cases with catalog metadata, preserving separately supplied test status and evidence references. A catalog match alone cannot count as native acceptance.

Test with python -B test_catalog.py and python -B test_qa_catalog_report.py. The 15 importer and 8 QA-report tests cover pagination, integrity, invalid records, atomic publication, freshness, and the distinction between launch, transport, and native acceptance.

No vendor catalog data, account secrets or live receipts are included in this public branch. This code is not wired into the production proxy's traffic decisions. Scheduled refresh and physical-device acceptance are outside this delivered component.

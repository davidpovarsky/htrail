# Pureline Cloudflare catalogue QA component

This is a separate administrative, metadata-only component. It uses the official Cloudflare Python SDK and the read-only Resource Library applications endpoint, with cursor pagination, strict record counts, duplicate detection, atomic snapshots and freshness metadata. It requests only id and name. It does not infer application identity from network traffic or change traffic handling, TLS inspection, certificate validation, routing, or image-filter policy. Catalog presence does not establish TLS compatibility.

## Setup

Use a private environment with the pinned SDK in requirements.txt. The account administrator must supply an authorized Resource Library Read token via an existing protected file. Never commit or log token, account identifiers, live catalog snapshots or account data. Do not use a credential with write privileges.

Run catalog.py --help for refresh, status and lookup. Refresh reads the provider through the SDK, verifies the entire count, then atomically replaces the private snapshot; status and lookup use the snapshot offline. A seven-day freshness indicator is informational, not an enforcement input. The operator selects QA application names, and qa_catalog_report.py annotates those cases with catalog metadata, preserving separately supplied test status and evidence references. A catalog match alone cannot count as native acceptance.

Test with python -B test_catalog.py and python -B test_qa_catalog_report.py. The 15 importer and 8 QA-report tests cover pagination, integrity, invalid records, atomic publication, freshness, and the distinction between launch, transport, and native acceptance.

No vendor catalog data, account secrets or live receipts are included in this public branch. This code is not wired into the production proxy's traffic decisions. Physical-device acceptance remains outside this delivered component.

## Oracle scheduled deployment

The independent service and timer definitions are in `systemd/`. Install the
component under `/opt/pureline-cloudflare-catalog` with the pinned SDK in its
private virtual environment. Use root-owned credential files with mode 0600
in `/etc/pureline-cloudflare-catalog`; provision the account identifier and
read-only token through an authorized secret channel. Do not place either in
source control. Supply an operator-maintained, private `qa-cases.json` under
the component directory. The service uses DynamicUser, LoadCredential, a
private temporary directory and a persistent systemd state directory.

systemd may expose the loaded credential with mode 0440 and a restricted ACL.
The scheduled wrapper creates a temporary mode-0600 copy within its private
temporary directory to satisfy the importer's stricter mode validation; it
unlinks that copy in a finally block. The synthetic wrapper tests cover both
successful and failed refreshes, including temporary credential cleanup.

After verifying the units and securely provisioning credentials, reload
systemd, run `pureline-cloudflare-catalog.service` once, inspect its receipt,
and only then enable `pureline-cloudflare-catalog.timer`. The timer runs
daily at 02:00 UTC with up to fifteen minutes of randomized delay, including
catch-up after downtime. The oneshot service normally returns to inactive
after a successful run. Check its result, `refresh-last.json`, the snapshot's
freshness, and the enabled/waiting timer state rather than expecting a
permanently running process. No changes to the existing filtering services
are required. The catalog timer is administrative inventory maintenance, not
a traffic-filtering or TLS-compatibility mechanism.

## Vendor capability preflight

`vendor_readiness.py` is a separately invoked, root-admin diagnostic on the
Oracle deployment. It reads the validated private inventory and operator QA
cases, then uses the official Resource Library API to query only id, name,
and supported Cloudflare products. A second read-only request checks Gateway
application/type management access. HTTP 401/403 is reported as not authorized;
it is not evidence of a missing application or broken data plane. The optional
separate credential `gateway-read.token` may be provisioned securely with
only the required Zero Trust Read permission. The original Resource Library
token remains unchanged. The diagnostic makes no policy changes, does not
classify network traffic or exempt applications, and never treats vendor
product support as native acceptance.

Run the diagnostic from the existing private SDK environment with
`python -E -s -B vendor_readiness.py`. Its receipt remains in the root-only
vendor-readiness directory. Run `python -B test_vendor_readiness.py` for the
nine synthetic validation tests. No live inventory, credentials or private
receipts are committed.

### Gateway identity reconciliation and deployment preflight

The administrative `vendor_readiness.py` command also compares official
Gateway app-type responses with the validated Resource Library inventory:
exact application ID/name matches, missing/additional records, duplicate
IDs, category-reference integrity, and selected QA case identities. Category
membership, network identifiers, policy expressions and private provider
details are not exported. The additional account preflight uses only GET
requests and returns configuration presence and aggregate counts of DNS
locations, rules, device profiles and registered devices. Empty results and
authorization failures are distinguished. Partial pages are not assumed to
be complete inventories.

Run `python -B test_gateway_reconciliation.py` for the 14 synthetic
validation cases. The command remains on-demand and admin-only; the existing
daily Resource Library timer continues unchanged. A matched catalog record,
a readable Gateway account, or a successful readiness check does not establish
data-plane connectivity, TLS compatibility, or native app acceptance.

### Daily dual-catalogue QA (current Oracle deployment)

The existing daily catalog service now loads a separate, read-only Gateway
credential through systemd LoadCredential. The Resource Library refresh,
catalog QA report and Gateway metadata comparison run in the same bounded
oneshot. A dedicated private qa-gateway-report.json records the exact
inventory digest, count, reconciliation results and operator-declared QA
statuses. Metadata identity is not native acceptance. Drift is explicitly
reported as failure, and a transport/authorization failure preserves the
previous Gateway report while refresh-last.json records the failure and
whether the primary catalogue and QA report were refreshed. Consumers must
check the latest receipt and the inventory digest before trusting freshness.

Use only the two existing read credentials. This deployment changes neither
the Cloudflare account configuration nor network routing, TLS validation,
image filtering, or the production proxy. No WARP, new VPN, or data-plane
integration is required for the metadata QA service. The Gateway management
preflight remains available on demand; daily reconciliation is now part of
the existing timer. The service remains a DynamicUser oneshot with private
state, temporary files, and resource limits. Credentials, live catalog
snapshots, account identifiers, and private QA receipts are not committed.

Regression tests: test_catalog.py, test_qa_catalog_report.py,
test_vendor_readiness.py, test_gateway_reconciliation.py,
test_daily_gateway_audit.py and test_scheduled_refresh.py. The two latter
suites cover the combined refresh, credential handling, drift, failure
preservation and temporary credential cleanup.

#!/usr/bin/env python3
"""Pinned mitmproxy HTTP events plus actual synthetic workers; no sockets/models."""
import asyncio
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from downstream.pureline_addon_candidate import PurelineVerifiedFilter
from downstream.service_budget import ServiceBudget, ServicePolicy, BODY_COMPLETE_KEY
from downstream.fair_admission import FairAdmission, BODYLESS_KEY, TERMINAL_KEY
from downstream.http_input import DEADLINE_KEY
from downstream.http_body_bounds import install_http_body_bounds, verify_transport_source
from downstream.embedded_http import identity
from local_image_filter.proxy.filters import ResponseEligibility
from mitmproxy import http, options
from mitmproxy.proxy.context import Context
from mitmproxy.proxy.layers import http as transport
from mitmproxy.test import tflow, taddons
from mitmproxy.utils import asyncio_utils
from PIL import Image
from check_cancellation import fixture, trace, until

rows = []


def app(pool, *, acquisition=.2, policy=None):
    addon = PurelineVerifiedFilter()
    addon.pool = pool
    addon.header_capacity = pool.capacity
    addon.header_timeout = acquisition
    addon.service_policy = policy or ServicePolicy(.6, 1)
    addon.queue_timeout = addon.service_policy.dispatch_seconds
    addon.admission = FairAdmission(pool.capacity)
    addon.bounds = install_http_body_bounds()
    addon.bounds.cancel_flow = addon._cancel_flow
    addon.bounds.replace_flow = addon._replace
    proxy = {"fail_action": "replace", "max_body_bytes": 4_194_304,
             "allowed_content_types": ["image/png"], "ignore_hosts": []}
    addon.runtime = SimpleNamespace(settings=SimpleNamespace(section=lambda name: proxy if name == "proxy" else {}))
    addon.eligibility = ResponseEligibility(proxy)
    addon.semaphore = asyncio.Semaphore(1)
    return addon


def flow(accept="image/png", url="https://fixture.invalid/image"):
    value = tflow.tflow(req=http.Request.make("GET", url, headers={"accept": accept}))
    value.metadata[BODYLESS_KEY] = True
    return value


def stream_for(value):
    transport_options = options.Options()
    transport_options.add_option("body_size_limit", str | None, None,
                                 "Pinned transport default for this no-listener fixture")
    context = Context(value.client_conn, transport_options)
    context.server = value.server_conn
    stream = transport.HttpStream(context, 1)
    stream.flow = value
    stream.client_state = stream.state_done
    stream.server_state = stream.state_consume_response_body
    return stream


async def drive(addon, generator, *, response_hook_delay=0):
    sent = []
    hook_observed = False
    for command in generator:
        if isinstance(command, transport.HttpResponseHook):
            hook_observed = True
            assert not sent, "image bytes escaped before the response decision"
            if response_hook_delay:
                await asyncio.sleep(response_hook_delay)
            await addon.response(command.flow)
        elif isinstance(command, transport.SendHttp):
            event = command.event
            if isinstance(event, transport.ResponseData):
                sent.append(event.data)
    return b"".join(sent), hook_observed


def safe_placeholder(value, observed):
    assert value.response.headers["x-local-image-filter"] == "replace"
    assert value.response.headers["cache-control"] == "no-store"
    assert value.response.headers["x-pureline-terminal-phase"] == "acquisition"
    assert value.response.raw_content == observed and observed.startswith(b"\x89PNG")
    with Image.open(io.BytesIO(observed)) as image:
        image.verify()


async def settled(addon):
    await until(lambda: not addon.active_inspections and not addon.inspection_releases
                and not addon.release_requested and not addon.reserved_images)
    assert not addon.admission.active and not addon.admission.pending
    assert not addon.request_waiters and addon.pool.admitted == 0
    assert not addon.pool._owned_inspections and not addon.pool.metrics["retained_request_bytes"]


async def late_body_events(kind):
    async with fixture(workers=1, queued=1, timeout=.3) as (root, pool):
        addon = app(pool, acquisition=.025)
        value = flow()
        await addon.requestheaders(value)
        original_budget = ServiceBudget.load(value.metadata)
        value.response = http.Response.make(200, b"", {"content-type": "image/png"})
        addon.responseheaders(value)
        stream = stream_for(value)
        if kind == "end":
            sent, hook = await drive(addon, stream.state_consume_response_body(transport.ResponseData(1, b"unscreened")))
            assert not sent and not hook
        time.sleep(.04)  # Delayed wakeup must not make the late body timely.
        event = transport.ResponseEndOfMessage(1) if kind == "end" else transport.ResponseData(1, b"unscreened")
        observed, hook = await drive(addon, stream.state_consume_response_body(event))
        assert hook and BODY_COMPLETE_KEY not in value.metadata
        safe_placeholder(value, observed)
        assert not stream.response_body_buf and ServiceBudget.load(value.metadata) == original_budget
        assert not [row for row in trace(root) if row["kind"] == "call"]
        await settled(addon)
        await addon.done()
        rows.append({"id": "late-native-body-" + kind + "-replaced-before-any-inference-or-original-output",
                     "worker_forwards": 0, "valid_placeholder": True, "passed": True})


async def timely_body_delayed_hook():
    async with fixture(workers=1, queued=1, timeout=.3) as (root, pool):
        addon = app(pool, acquisition=.025)
        value = flow()
        await addon.requestheaders(value)
        before = ServiceBudget.load(value.metadata)
        value.response = http.Response.make(200, b"", {"content-type": "image/png"})
        addon.responseheaders(value)
        stream = stream_for(value)
        sent, hook = await drive(addon, stream.state_consume_response_body(transport.ResponseData(1, b"timely-body")))
        assert not sent and not hook
        observed, hook = await drive(addon, stream.state_consume_response_body(transport.ResponseEndOfMessage(1)),
                                     response_hook_delay=.06)
        assert hook and observed == b"timely-body"
        assert value.metadata[BODY_COMPLETE_KEY] < value.metadata[DEADLINE_KEY] < time.monotonic()
        assert value.response.headers["x-local-image-filter"] == "allow"
        assert ServiceBudget.load(value.metadata) == before
        assert len([row for row in trace(root) if row["kind"] == "call"]) == 1
        await settled(addon)
        await addon.done()
        rows.append({"id": "real-body-completion-is-independent-of-later-response-hook-delay",
                     "worker_forwards": 1, "no_deadline_renewal": True, "passed": True})


async def critical_response_preserves_arrival():
    async with fixture(workers=1, queued=1, timeout=.3) as (root, pool):
        addon = app(pool, policy=ServicePolicy(.025, .06))
        script = flow("application/javascript")
        disguised = flow("application/javascript")
        for value in (script, disguised):
            await addon.requestheaders(value)
            assert not addon.admission.active and value.request.stream
        before = ServiceBudget.load(disguised.metadata)
        time.sleep(.04)
        script.response = http.Response.make(200, b"const good = true;", {"content-type": "application/javascript"})
        addon.responseheaders(script)
        await addon.response(script)
        assert script.response.raw_content == b"const good = true;" and script.response.stream
        assert not script.metadata.get(TERMINAL_KEY) and not addon.admission.active
        disguised.response = http.Response.make(200, b"", {"content-type": "image/png"})
        addon.responseheaders(disguised)
        assert ServiceBudget.load(disguised.metadata) == before
        assert disguised.metadata[DEADLINE_KEY] == before.dispatch_by
        stream = stream_for(disguised)
        observed, _ = await drive(addon, stream.state_consume_response_body(transport.ResponseData(1, b"unscreened")))
        safe_placeholder(disguised, observed)
        assert not [row for row in trace(root) if row["kind"] == "call"]
        await settled(addon)
        await addon.done()
        rows.append({"id": "critical-resources-bypass-admission-but-unexpected-images-retain-arrival",
                     "critical_original_unchanged": True, "unexpected_image_forwards": 0, "passed": True})


async def local_virtual_response_boundary():
    async with fixture(workers=1, queued=1, timeout=.3) as (root, pool):
        addon = app(pool, acquisition=.025)
        value = flow()
        owner, origin = identity(value)
        target = addon.embedded.store.register("data:image/png;base64," + base64.b64encode(b"virtual-body").decode(),
                                               owner, origin)
        value.request = http.Request.make("GET", target, headers={"accept": "image/png"})
        await addon.requestheaders(value)
        assert value.id in addon.admission.active
        addon.request(value)
        assert value.response.raw_content == b"virtual-body" and not value.metadata.get(TERMINAL_KEY)
        addon.responseheaders(value)
        time.sleep(.04)
        await addon.response(value)
        safe_placeholder(value, value.response.raw_content)
        assert value.metadata[BODY_COMPLETE_KEY] >= value.metadata[DEADLINE_KEY]
        assert not [row for row in trace(root) if row["kind"] == "call"]
        await settled(addon)
        await addon.done()
        assert not addon.embedded.store.entries
        rows.append({"id": "uninspected-local-virtual-image-keeps-acquisition-boundary",
                     "worker_forwards": 0, "embedded_entries_after_close": 0, "passed": True})


async def immutable_reentry_and_trusted_terminal():
    async with fixture(workers=1, queued=1, timeout=.3) as (root, pool):
        addon = app(pool)
        value = flow()
        await addon.requestheaders(value)
        original = dict(value.metadata)
        addon._reserve(value)
        await addon.requestheaders(value)
        assert ServiceBudget.load(value.metadata) == ServiceBudget.load(original)
        assert value.metadata[DEADLINE_KEY] == original[DEADLINE_KEY]
        assert value.metadata["pureline_acquisition_started"] == original["pureline_acquisition_started"]
        addon._release(value.id)
        terminal = flow()
        owner, origin = identity(terminal)
        target = addon.embedded.store.register("data:image/png;base64," + base64.b64encode(b"already-screened").decode(),
                                               owner, origin)
        token = target.rsplit("/", 1)[1]
        addon.embedded.store.complete(token, owner, origin, b"already-screened", "image/png", "allow")
        terminal.request = http.Request.make("GET", target, headers={"accept": "image/png"})
        await addon.requestheaders(terminal)
        assert terminal.metadata[TERMINAL_KEY] == "embedded-verified-cache"
        assert ServiceBudget.load(terminal.metadata) is None and not addon.admission.active
        await addon.response(terminal)
        assert terminal.response.raw_content == b"already-screened"
        assert not [row for row in trace(root) if row["kind"] == "call"]
        await settled(addon)
        await addon.done()
        rows.append({"id": "hook-reentry-cannot-renew-budget-and-trusted-embedded-cache-remains-independent",
                     "worker_forwards": 0, "passed": True})


async def main():
    report = {"schema": 1, "started_utc": datetime.now(timezone.utc).isoformat(), "passed": False,
              "actual_addon_hooks": True, "actual_pinned_http_events": True,
              "actual_child_processes": True, "actual_models": False, "actual_sockets": False,
              "rows": rows}
    try:
        report["transport_sources"] = verify_transport_source()
        with taddons.context(), asyncio_utils.set_eager_task_factory():
            # Master.run uses this exact context in the pinned production
            # runtime. A plain asyncio.run loop would miss eager dispatch races.
            assert asyncio.get_running_loop().get_task_factory() is asyncio.eager_task_factory
            report["task_factory"] = "pinned-mitmproxy-eager"
            for kind in ("data", "end"):
                await late_body_events(kind)
            for case in [timely_body_delayed_hook, critical_response_preserves_arrival,
                         local_virtual_response_boundary, immutable_reentry_and_trusted_terminal]:
                await case()
        report["passed"] = True
    except BaseException as error:
        report["failure_class"] = type(error).__name__
        raise
    finally:
        report.update(finished_utc=datetime.now(timezone.utc).isoformat(), cases=len(rows),
            source_sha256={name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
                for name in ["check_service_budget_hooks.py", "downstream/service_budget.py",
                             "downstream/pureline_addon_candidate.py", "downstream/http_body_bounds.py",
                             "downstream/process_pool.py", "downstream/fair_admission.py",
                             "downstream/embedded_http.py", "downstream/embedded_images.py",
                             "tests/cancellable_pipeline_worker.py"]})
        out = Path(os.environ.get("PURELINE_EVIDENCE_DIR", HERE / "evidence"))
        out.mkdir(parents=True, exist_ok=True)
        with (out / "service-budget-hook-controls.json").open("x") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
        print(json.dumps(report))


if __name__ == "__main__":
    asyncio.run(main())

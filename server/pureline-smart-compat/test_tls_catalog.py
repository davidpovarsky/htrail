"""Suffix rules, silent certificate pinning and the Cloudflare snapshot."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

import build_cloudflare_catalog as feed
import refusal_store
import refused_addresses as owner
import tls_compatibility as tc

HERE = Path(tc.__file__).resolve().parent
IP, OTHER, BAD = "93.184.216.34", "93.184.216.35", "8.8.8.8"


def context(ip=IP, client="10.0.0.2", cid="c", sni=None):
    c = types.SimpleNamespace(transport_protocol="tcp", tls_established=False, peername=(client, 5), id=cid, sni=sni)
    return types.SimpleNamespace(client=c, server=types.SimpleNamespace(address=(ip, 443), peername=None))


class Catalog(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.tls = tc.TLSCompatibility(HERE / "tls-compatibility.json", clock=lambda: self.now,
                                       resolver=lambda h: {IP}, catalog=HERE / "cloudflare-do-not-inspect.json")

    def fail(self, host, category, cid, ip=IP):
        c = context(ip, cid=cid, sni=host)
        return self.tls.failure(types.SimpleNamespace(conn=c.client, context=c), category)

    def succeed(self, host):
        c = context(sni=host)
        self.tls.successful_inspection(types.SimpleNamespace(conn=c.client, context=c))

    def test_every_openai_subdomain_is_exempt_when_bound(self):
        for host in ("brand-new.chatgpt.com", "files.openai.com", "cdn.oaistatic.com", "a.b.openai.com"):
            self.tls.observe(host, [IP])
            self.assertEqual(self.tls.decision(context(), host), "opaque")
            self.assertEqual(self.tls.decision(context(BAD), host), "deny")

    def test_gemini_backend_is_exempt_only_after_the_app_rejects(self):
        host = "robinfrontend-pa.googleapis.com"
        self.tls.observe(host, [IP])
        self.assertEqual(self.tls.decision(context(), host), "inspect")
        self.assertEqual([self.fail(host, tc.DISCONNECT, str(i)) for i in range(3)], [False, False, True])
        self.assertEqual(self.tls.decision(context(), host), "adaptive_opaque")
        self.assertEqual(self.tls.decision(context(client="10.0.0.9"), host), "inspect")

    def test_google_images_and_other_services_never_qualify(self):
        for host in ("encrypted-tbn0.gstatic.com", "lh3.googleusercontent.com", "www.google.com", "googleapis.com",
                     "storage.googleapis.com", "-pa.googleapis.com", "a.b-pa.googleapis.com", "x-pa.googleapis.com.evil.example",
                     "x-pa.example.com", "xpa.googleapis.com", "gemini.gstatic.com"):
            self.tls.observe(host, [IP])
            self.assertFalse(any(self.fail(host, "certificate_rejected", str(i)) for i in range(6)), host)
            self.assertEqual(self.tls.decision(context(), host), "inspect", host)

    def test_common_apps_never_exempt_image_video_or_web_mail_hosts(self):
        # Exempting any of these would let unfiltered pictures through; that is the owner's decision.
        for host in ("scontent.cdninstagram.com", "scontent.xx.fbcdn.net", "www.instagram.com", "www.facebook.com",
                     "pbs.twimg.com", "i.redd.it", "preview.redd.it", "i.pinimg.com", "i.scdn.co", "assets.grok.com",
                     "m.media-amazon.com", "i.ebayimg.com", "images-na.ssl-images-amazon.com", "i.ytimg.com",
                     "www.youtube.com", "sc-cdn.net", "app.snapchat.com", "web.whatsapp.com", "www.whatsapp.com",
                     "web.telegram.org", "edge-mqtt.facebook.com", "gateway.facebook.com",
                     "mail.google.com", "outlook.office365.com", "photos.google.com", "drive.google.com",
                     "content.dropboxapi.com", "www.netflix.com", "www.tiktok.com"):
            self.assertEqual(self.tls.policy.mode(host), "inspect", host)
            self.assertTrue(tc.approval_problem(self.tls.policy, host), host)

    def test_common_app_backends_stay_inspected_until_rejected(self):
        for host in ("i.instagram.com", "gew4-spclient.spotify.com", "login.bankhapoalim.co.il", "claude.ai",
                     "restaurant-api.wolt.com", "online.maccabi4u.co.il", "login.microsoftonline.com"):
            self.tls.observe(host, [IP])
            self.assertEqual(self.tls.decision(context(), host), "inspect", host)
            self.assertTrue(self.fail(host, "certificate_rejected", "1"))
            self.assertEqual(self.tls.decision(context(), host), "adaptive_opaque", host)

    def test_windows_gets_security_updates_and_nothing_else_opens(self):
        # Windows accepts only Microsoft's own certificate here, so inspecting stops all updates.
        for host in ("slscr.update.microsoft.com", "fe3cr.delivery.mp.microsoft.com", "wdcp.microsoft.com",
                     "tas02.cws.update.microsoft.com", "tas02.sls.update.microsoft.com", "tas07.sls.update.microsoft.com"):
            self.tls.observe(host, [IP])
            self.assertEqual(self.tls.decision(context(), host), "opaque", host)
            self.assertEqual(self.tls.decision(context(BAD), host), "deny", host)
        # A family has no address until a device asks for one, and until then the first try fails.
        # The servers known today are therefore named too, and looked up in advance.
        for host in ("sls.update.microsoft.com", "tas02.sls.update.microsoft.com", "tas02.cws.update.microsoft.com"):
            self.assertIn(host, self.tls.policy.dns_hosts)
        # Pages and store pictures are inspected as always, and so is anything new under these names.
        for host in ("www.microsoft.com", "www.bing.com", "www.catalog.update.microsoft.com", "store-images.s-microsoft.com",
                     "displaycatalog.mp.microsoft.com", "new.update.microsoft.com", "evilsls.update.microsoft.com", "slscr.update.microsoft.com.evil.example"):
            self.assertEqual(self.tls.policy.mode(host), "inspect", host)

    def test_testflight_and_the_app_store_can_install(self):
        # Apple's own list says its services fail when inspected. TestFlight then said that it could
        # not connect to App Store Connect (2026-12-26).
        for host in ("testflight.apple.com", "buy.itunes.apple.com", "iosapps-ssl.itunes.apple.com"):
            self.assertIn(host, self.tls.policy.dns_hosts)
            self.tls.observe(host, [IP])
            self.assertEqual(self.tls.decision(context(), host), "opaque", host)
            self.assertEqual(self.tls.decision(context(BAD), host), "deny", host)
        for host in ("p51-buy.itunes.apple.com", "amp-api.apps.apple.com"):
            self.tls.observe(host, [IP])
            self.assertEqual(self.tls.decision(context(), host), "inspect", host)
            for i in range(3): self.fail(host, tc.DISCONNECT, str(i))
            self.assertEqual(self.tls.decision(context(), host), "adaptive_opaque", host)
        # Store pictures, film previews and iCloud photos stay filtered.
        for host in ("is1-ssl.mzstatic.com", "video-ssl.itunes.apple.com", "play.itunes.apple.com",
                     "cvws.icloud-content.com", "www.icloud.com"):
            self.assertEqual(self.tls.policy.mode(host), "inspect", host)
            self.assertTrue(tc.approval_problem(self.tls.policy, host), host)

    def test_an_app_is_recognised_although_the_browser_opened_the_same_address(self):
        # Gemini's app only disconnects. One visit in Safari used to hide that for a day.
        host = "gemini.google.com"
        self.tls.observe(host, [IP]); self.succeed(host)
        n = tc.DISCONNECTS_AFTER_SUCCESS
        self.assertEqual([self.fail(host, tc.DISCONNECT, str(i)) for i in range(n)], [False] * (n - 1) + [True])
        self.assertEqual(self.tls.decision(context(), host), "adaptive_opaque")
        self.assertEqual(self.tls.decision(context(client="10.0.0.9"), host), "inspect")

    def test_a_working_browser_that_drops_spare_connections_opens_nothing(self):
        host = "accounts.google.com"
        self.tls.observe(host, [IP]); self.succeed(host)
        for i in range(60):
            self.assertFalse(self.fail(host, tc.DISCONNECT, str(i)))
            if i % 4 == 3: self.succeed(host)
        for i in range(100, 130):   # few and far apart
            self.now += 40
            self.assertFalse(self.fail(host, tc.DISCONNECT, str(i)))
        self.assertEqual(self.tls.decision(context(), host), "inspect")

    def test_refusals_are_counted_without_host_names(self):
        self.fail("x.example.com", tc.DISCONNECT, "1"); self.fail("www.googleapis.com", tc.DISCONNECT, "2")
        self.fail("m.revolut.com", tc.DISCONNECT, "3", BAD)
        self.assertEqual(set(self.tls.refusals), {"refusal_unlisted_other", "refusal_unlisted_google", "refusal_address_unknown"})

    def test_private_relay_cannot_go_around_the_filter(self):
        for host in ("mask.icloud.com", "mask-h2.icloud.com", "apple-relay.apple.com"):
            self.tls.observe(host, [IP])
            self.assertEqual(self.tls.decision(context(), host), "deny", host)

    def stream(self, ip, port, kind, transport="tcp"):
        c = context(ip); c.server.address = (ip, port); c.client.transport_protocol = transport
        return self.tls.stream_allowed(c, kind)

    def test_messaging_and_mail_open_only_to_their_own_addresses(self):
        self.assertTrue(self.stream("149.154.167.51", 443, "raw"))
        self.assertFalse(self.stream(IP, 443, "raw"))
        self.tls.observe("g.whatsapp.net", [IP])
        self.assertTrue(self.stream(IP, 5222, "raw"))
        self.assertFalse(self.stream(IP, 993, "mail"))
        self.tls.observe("imap.gmail.com", [OTHER])
        self.assertTrue(self.stream(OTHER, 993, "mail"))
        for ip, port, kind, transport in ((OTHER, 443, "mail", "tcp"), (OTHER, 443, "raw", "tcp"), (BAD, 993, "mail", "tcp"),
                                          (OTHER, 993, "mail", "udp"), ("10.0.0.53", 443, "raw", "tcp"), ("149.154.167.51", 22, "raw", "tcp")):
            self.assertFalse(self.stream(ip, port, kind, transport), (ip, port, kind))
        self.now += tc.OBSERVED_TTL + 1
        self.assertFalse(self.stream(OTHER, 993, "mail"))
        # Web pages on a mail server's address are still inspected.
        self.assertEqual(self.tls.policy.mode("outlook.office365.com"), "inspect")

    def test_stream_rules_are_validated(self):
        ok = {"id": "x", "kind": "raw", "ports": [443], "networks": ["149.154.160.0/20"]}
        self.assertEqual(len(tc.parse_streams([ok])), 1)
        for bad in ({"networks": ["0.0.0.0/0"]}, {"networks": ["149.144.0.0/12"]}, {"networks": ["10.0.0.0/24"]}, {"ports": [22]},
                    {"ports": []}, {"kind": "any"}, {"networks": []}, {"hosts": ["*.example.com"]}):
            with self.assertRaises(ValueError, msg=str(bad)):
                tc.parse_streams([{**ok, **bad}])

    def test_label_ending_is_strict(self):
        for row in ({"label_ending": "-pa", "parent": "googleapis.com", "mode": "opaque"},
                    {"label_ending": "", "parent": "googleapis.com", "mode": "adaptive"},
                    {"label_ending": "pa", "parent": "googleapis.com", "mode": "adaptive"},
                    {"label_ending": "-pa", "mode": "adaptive"}):
            with self.assertRaises(ValueError):
                tc.parse_policy({"schema": 4, "revision": 1, "source": "x", "services": [{"id": "a", "rules": [row]}]})

    def test_lookalikes_stay_inspected(self):
        for host in ("notopenai.com", "openai.com.evil.example", "chatgpt.com.example"):
            self.assertFalse(self.tls.observe(host, [IP]))
            self.assertEqual(self.tls.decision(context(), host), "inspect")

    def test_unbound_suffix_is_denied_then_resolved(self):
        self.assertEqual(self.tls.decision(context(), "new.openai.com"), "deny")
        self.tls.resolve_requested()
        self.assertEqual(self.tls.decision(context(), "new.openai.com"), "opaque")

    def test_catalog_never_exempts_on_its_own(self):
        apps = json.loads((HERE / "cloudflare-do-not-inspect.json").read_text())["apps"]
        curated = tc.read_policy(HERE / "tls-compatibility.json")
        for app in apps:
            for host in app["domains"]:
                # The curated file may exempt outright: OpenAI, and Apple's private-root services.
                if app["id"] != 1862 and curated.mode(host) == "inspect":
                    protected = host.count(".") == 1 or host.startswith("www.") or tc.media_host(host)
                    self.assertEqual(self.tls.policy.mode(host), "inspect" if protected else "adaptive", host)
        self.tls.observe("www.chase.com", [IP])
        self.assertEqual(self.tls.decision(context(), "www.chase.com"), "inspect")

    def test_catalog_app_is_exempt_after_rejections_across_rotating_addresses(self):
        host = "api.chase.com"
        self.tls.observe(host, [IP]); self.tls.observe(host, [OTHER])
        self.assertTrue(self.fail(host, "certificate_rejected", "1", IP))
        self.assertFalse(self.fail(host, "unknown_ca", "2", OTHER))
        self.assertEqual(self.tls.decision(context(OTHER), host), "adaptive_opaque")
        self.assertEqual(self.tls.decision(context(BAD), host), "inspect")
        self.assertEqual(self.tls.decision(context(client="10.0.0.9"), host), "inspect")
        self.assertEqual(self.tls.decision(context(), "www.chase.com"), "inspect")

    def test_unknown_flight_needs_three_and_other_suffixes_need_no_success(self):
        host = "m.revolut.com"
        self.tls.observe(host, [IP])
        self.assertEqual([self.fail(host, tc.DISCONNECT, str(i)) for i in range(3)], [False, False, True])
        host = "api.chase.com"
        self.tls.observe(host, [IP]); self.succeed(host)
        self.assertFalse(any(self.fail(host, tc.DISCONNECT, str(i)) for i in range(20)))
        self.assertEqual(self.tls.decision(context(), host), "inspect")

    def test_unlisted_and_image_sites_never_qualify(self):
        for host in ("www.google.com", "encrypted-tbn0.gstatic.com", "www.instagram.com", "i.pinimg.com"):
            self.tls.observe(host, [IP])
            self.assertFalse(any(self.fail(host, "unknown_ca", str(i)) for i in range(5)))
            self.assertEqual(self.tls.decision(context(), host), "inspect")

    def test_shared_domains_and_opaque_catalog_are_refused(self):
        base = {"schema": 3, "revision": 1, "source": "x"}
        for bad in ("google.com", "googleusercontent.com", "co.uk", "com", "*.openai.com"):
            with self.assertRaises(ValueError):
                tc.parse_policy({**base, "services": [{"id": "a", "rules": [{"suffix": bad, "mode": "opaque"}]}]})
        with self.assertRaises(ValueError):
            tc.merge_catalog(self.tls.policy, {"schema": 1, "apps": [{"id": 1, "domains": ["gstatic.com"]}]})

    def test_observed_addresses_expire(self):
        self.tls.observe("x.openai.com", [IP])
        self.now += tc.OBSERVED_TTL + 1
        self.assertEqual(self.tls.decision(context(), "x.openai.com"), "deny")


class ApplePrivateRoot(unittest.TestCase):
    def setUp(self):
        self.tls = tc.TLSCompatibility(HERE / "tls-compatibility.json", resolver=lambda h: {IP},
                                       catalog=HERE / "cloudflare-do-not-inspect.json",
                                       apps=HERE / "unfiltered-apps.json")

    def test_sign_in_with_no_dns_or_a_different_cached_answer(self):
        for host, local, cached in (("gsa.apple.com", "17.157.64.66", "17.23.96.10"),
                                    ("gsas.apple.com", "17.157.64.79", "17.32.194.22")):
            with self.subTest(host=host):
                self.assertEqual(self.tls.decision(context(cached), host), "opaque")
                self.assertIn(host, self.tls.resolve_queue)
                self.tls.resolve_queue.clear()
                self.tls.observe(host, [local])
                self.assertEqual(self.tls.decision(context(local), host), "opaque")
                self.assertNotIn(host, self.tls.resolve_queue)
                self.assertEqual(self.tls.decision(context(cached), host), "opaque")
                self.assertIn(host, self.tls.resolve_queue)
                self.assertNotIn(tc.public_ip(cached), self.tls.bound_addresses(host))
                for other in (BAD, "10.0.0.1", "18.0.0.1", "16.255.255.255", "17.example.org"):
                    self.assertEqual(self.tls.decision(context(other), host), "deny", other)

    def test_fallback_requires_apple_destination_and_connected_peer_over_tcp_443(self):
        host = "gsa.apple.com"
        c = context("17.23.96.10")
        self.tls.observe(host, [BAD])  # A peer from DNS cannot be mixed with the network fallback.
        c.server.connected = True
        for peer in (None, (BAD, 443), ("10.0.0.1", 443), ("17.32.194.22", 8443)):
            c.server.peername = peer
            self.assertEqual(self.tls.decision(c, host), "deny", peer)
        c.server.peername = ("17.32.194.22", 443)
        self.assertEqual(self.tls.decision(c, host), "opaque")
        c.client.transport_protocol = "udp"
        self.assertEqual(self.tls.decision(c, host), "deny")
        c.client.transport_protocol = "tcp"
        for address in ((BAD, 443), ("17.23.96.10", 80), ("17.23.96.10", 8443)):
            c.server.address = address
            self.assertEqual(self.tls.decision(c, host), "deny", address)

    def test_only_winning_private_root_rules_qualify(self):
        c = context("17.23.96.10")
        c.client.pureline_block_undecided = True
        for host in ("gs.apple.com", "register.appattest.apple.com", "a.ess.apple.com", "x.push.apple.com"):
            self.assertEqual(self.tls.decision(c, host), "opaque", host)
        c.client.pureline_block_undecided = False
        for host in ("testflight.apple.com", "api.openai.com", "mask.icloud.com",
                     "mask-h2.icloud.com", "apple-relay.apple.com"):
            self.assertEqual(self.tls.decision(c, host), "deny", host)
        c.client.pureline_app_choices = {"instagram": "open"}
        for host in ("i.instagram.com", "amp-api.apps.apple.com", "gsa.apple.com.example"):
            self.assertEqual(self.tls.decision(c, host), "inspect", host)
        self.assertFalse(self.tls.cache or self.tls.pending)


class LearnedOpenings(unittest.TestCase):
    host = "i.instagram.com"

    def setUp(self):
        self.now = 1000
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "openings.json"
        self.key = self.path.with_suffix(".json.key")
        self.enterContext(patch.dict(os.environ, PURELINE_OPENINGS_PATH=str(self.path)))
        self.enterContext(patch("opening_store.time.time", side_effect=lambda: 1800000000 + self.now))
        self.c = context(sni=self.host)
        self.data = types.SimpleNamespace(conn=self.c.client, context=self.c)
        self.tls = self.new()

    def new(self):
        return tc.TLSCompatibility(HERE / "tls-compatibility.json", clock=lambda: self.now,
                                   resolver=lambda h: {IP}, catalog=HERE / "cloudflare-do-not-inspect.json",
                                   apps=HERE / "unfiltered-apps.json")

    def restart(self):
        self.tls.stop()
        self.tls = self.new()
        self.tls.start()
        self.addCleanup(self.tls.stop)

    def decision(self):
        self.tls.observe(self.host, [IP])
        return self.tls.decision(self.c, self.host)

    def drop(self, cid, sent=True):
        self.c.client.id = str(cid)
        return self.tls.failure(self.data, tc.DISCONNECT, certificate_sent=sent)

    def test_pre_certificate_drops_never_open_and_one_late_drop_only_gives_an_hour(self):
        self.assertEqual(self.decision(), "inspect")
        for i in range(6):
            self.assertFalse(self.drop(i, False))
        self.assertFalse(self.tls.pending)
        self.assertTrue(self.drop(6))
        self.now += 3599
        self.assertEqual(self.decision(), "adaptive_opaque")
        self.assertEqual(self.tls.decision(context(client="10.0.0.3"), self.host), "inspect")
        self.now += 1
        self.assertEqual(self.decision(), "inspect")
        self.assertTrue(self.drop(7))
        self.now += 86399
        self.assertEqual(self.decision(), "adaptive_opaque")
        self.now += 1
        self.assertEqual(self.decision(), "inspect")

    def test_alert_upgrades_short_opening_and_repeats_do_not_extend_it(self):
        self.decision()
        self.assertTrue(self.drop(1))
        self.now += 10
        self.assertTrue(self.tls.failure(self.data, "certificate_rejected"))
        self.now += 3600
        self.assertEqual(self.decision(), "adaptive_opaque")
        self.assertFalse(self.tls.failure(self.data, "unknown_ca"))
        self.now += 82800
        self.assertEqual(self.decision(), "inspect")

    def test_success_before_dns_still_requires_five_consecutive_sent_drops(self):
        self.tls.successful_inspection(self.data)
        self.decision()
        for i in range(4):
            self.assertFalse(self.drop(i))
        self.tls.successful_inspection(self.data)
        for i in range(4):
            self.assertFalse(self.drop(i))
        self.assertFalse(self.drop(3))
        self.assertTrue(self.drop(4))
        self.now += 3601
        self.assertEqual(self.decision(), "adaptive_opaque")

    def test_private_restart_and_current_binding_choice_and_policy(self):
        self.c.client.pureline_enrollment = "private-enrollment"
        self.restart()
        self.assertTrue(self.tls.failure(self.data, "unknown_ca"))
        self.restart()
        for path in (self.path, self.key):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            for name in (self.host, "10.0.0.2", "private-enrollment"):
                self.assertNotIn(name, path.read_text())
        self.assertNotIn(json.loads(self.key.read_text())["data"], self.path.read_text())
        self.c.client.pureline_app_choices = {"instagram": "block"}
        self.assertEqual(self.decision(), "inspect")
        self.c.client.pureline_app_choices = {}
        self.assertEqual(self.tls.decision(context(), self.host), "inspect")
        self.c.server.peername = (BAD, 443)
        self.assertEqual(self.decision(), "inspect")
        self.c.server.peername = None
        self.assertEqual(self.decision(), "adaptive_opaque")
        self.restart()
        self.tls.install(tc.replace(self.tls.policy, revision=self.tls.policy.revision + 1))
        self.assertEqual(self.decision(), "inspect")

    def test_restart_only_carries_openings_and_preserves_short_expiry(self):
        self.restart()
        self.tls.successful_inspection(self.data)
        self.assertFalse(self.drop(1))
        self.restart()
        self.assertFalse(self.tls.pending or self.tls.succeeded or self.tls.store.restored)
        self.assertTrue(self.drop(2))
        self.now += 600
        self.restart()
        self.assertEqual(self.decision(), "adaptive_opaque")
        self.now += 3000
        self.assertEqual(self.decision(), "inspect")
        self.assertTrue(self.drop(3))
        self.now += 3601
        self.assertEqual(self.decision(), "adaptive_opaque")

    def test_family_restart_and_expired_entries_are_discarded(self):
        self.restart()
        self.c.client.sni = "a.oaiusercontent.com"
        self.tls.observe(self.c.client.sni, [IP])
        self.assertTrue(self.drop(1))
        self.now += 3500
        self.restart()
        self.host = "b.oaiusercontent.com"
        self.assertEqual(self.decision(), "adaptive_opaque")
        self.now += 100
        self.restart()
        self.assertFalse(self.tls.store.restored)
        self.assertEqual(self.decision(), "inspect")

    def test_withdraw_then_approve_cannot_restore_old_opening(self):
        self.host = self.c.client.sni = "connect.independent.example"
        self.restart()
        self.tls.approved_path = self.path.with_name("approved")
        with patch.object(tc, "read_approved", return_value={self.host: "a"*32}):
            self.tls.reload_approvals()
        self.decision()
        self.assertTrue(self.tls.failure(self.data, "unknown_ca"))
        self.restart()
        self.tls.approved_path = self.path.with_name("approved")
        with patch.object(tc, "read_approved", return_value={self.host: "b"*32}):
            self.tls.reload_approvals()
        self.assertEqual(self.decision(), "inspect")

    def test_corrupt_unsafe_and_missing_files_start_empty(self):
        self.restart()
        self.assertTrue(self.tls.failure(self.data, "unknown_ca"))
        self.tls.stop()
        for path in (self.path, self.key):
            raw = path.read_bytes()
            for bad in (b"{", b"x" * (refusal_store.MAX_BYTES + 1), b'"' + b"a"*64 + b'"', None):
                path.unlink()
                if bad is not None:
                    path.write_bytes(bad)
                    path.chmod(0o600)
                store = self.new().store
                store.load(self.now, self.tls.policy_id)
                self.assertFalse(store.restored)
                path.write_bytes(raw)
                path.chmod(0o600)
            path.chmod(0o644)
            store = self.new().store
            store.load(self.now, self.tls.policy_id)
            self.assertFalse(store.restored)
            path.chmod(0o600)
            target = path.with_name("moved")
            path.rename(target)
            path.symlink_to(target)
            store = self.new().store
            store.load(self.now, self.tls.policy_id)
            self.assertFalse(store.restored)
            path.unlink()
            target.rename(path)

    def test_unknown_cache_or_key_version_never_grants_or_overwrites(self):
        self.restart()
        self.assertTrue(self.tls.failure(self.data, "unknown_ca"))
        self.tls.stop()
        for path in (self.key, self.path):
            original = path.read_bytes()
            for version in (0, 2, True):
                record = json.loads(original)
                record["version"] = version
                path.write_text(json.dumps(record))
                before = path.read_bytes()
                self.restart()
                self.assertEqual(self.decision(), "inspect")
                self.assertTrue(self.tls.failure(self.data, "unknown_ca"))
                self.tls.stop()
                self.assertEqual(path.read_bytes(), before)
            path.write_bytes(original)

    def test_shutdown_preserves_newer_file_written_while_running(self):
        self.restart()
        self.assertTrue(self.tls.failure(self.data, "unknown_ca"))
        self.tls.stop()
        self.restart()
        record = json.loads(self.path.read_bytes())
        record["version"] = 2
        self.path.write_text(json.dumps(record))
        self.tls.stop()
        self.assertEqual(json.loads(self.path.read_bytes()), record)

    def test_wall_correction_and_same_version_writer(self):
        self.restart()
        other = self.new().store
        other.load(self.now, self.tls.policy_id)
        self.decision()
        self.assertTrue(self.drop(1))
        self.tls.stop()
        original = self.path.read_bytes()
        other.save((self.now, self.tls.policy_id, {}, [], []))
        self.assertEqual(self.path.read_bytes(), original)
        for elapsed, kept in ((-60, False), (3601, False), (1800, True)):
            with patch("opening_store.time.time", return_value=1800000000 + self.now + elapsed):
                other.load(self.now, self.tls.policy_id)
                self.assertEqual(bool(other.restored), kept)
                if kept:
                    self.assertEqual(next(iter(other.restored.values())), (self.now + 1800, True))

    def test_authenticated_lifetimes_must_fit_their_own_ceiling(self):
        self.restart()
        store = self.new().store
        store.load(self.now, self.tls.policy_id)
        for lifetime, short in ((3601, True), (86401, False)):
            saved = 1800000000 + self.now
            rows = [["0" * 64, lifetime, short]]
            digest = store.mac(["file", self.tls.policy_id, saved, rows])
            self.path.write_text(json.dumps({"version": 1, "data": [saved, rows, digest]}))
            self.path.chmod(0o600)
            store.load(self.now, self.tls.policy_id)
            self.assertFalse(store.restored)

    def test_success_overflow_cannot_allow_a_single_drop(self):
        with patch.object(tc, "MAX_CACHE", 2):
            self.tls.successful_inspection(self.data)
            for name in ("claude.ai", "login.microsoftonline.com"):
                c = context(sni=name)
                self.tls.successful_inspection(types.SimpleNamespace(conn=c.client, context=c))
            self.decision()
            self.assertFalse(self.drop(1))

    def test_bounded_file_and_authenticated_expiries(self):
        with patch.object(tc, "MAX_CACHE", 2):
            self.restart()
            for i in range(4):
                c = context(client=f"10.0.0.{i+1}", sni=self.host)
                self.assertTrue(self.tls.failure(types.SimpleNamespace(conn=c.client, context=c), "unknown_ca"))
            self.tls.stop()
            saved, rows, digest = json.loads(self.path.read_text())["data"]
            self.assertEqual(len(rows), 2)
            self.assertEqual(len(rows[0][0]), 64)
            rows[0][1] -= 1
            self.path.write_text(json.dumps({"version": 1, "data": [saved, rows, digest]}))
            self.restart()
            self.assertFalse(self.tls.store.restored)

    def test_disk_write_never_holds_routing_lock(self):
        self.restart()
        started, release = threading.Event(), threading.Event()

        def slow(snapshot):
            started.set()
            release.wait(3)
            raise OSError()
        with patch.object(self.tls.store, "save", side_effect=slow):
            try:
                self.assertTrue(self.tls.failure(self.data, "unknown_ca"))
                self.assertTrue(started.wait(2))
                self.assertTrue(self.tls.lock.acquire(timeout=0.5))
                try:
                    self.assertEqual(self.decision(), "adaptive_opaque")
                finally:
                    self.tls.lock.release()
            finally:
                release.set()

    def test_no_path_keeps_only_memory(self):
        with patch.dict(os.environ, PURELINE_OPENINGS_PATH=""):
            self.restart()
            self.assertTrue(self.tls.failure(self.data, "unknown_ca"))
            self.restart()
            self.assertEqual(self.decision(), "inspect")
            self.assertFalse(self.path.exists() or self.key.exists())


class ChatGPTFiles(unittest.TestCase):
    names = ("oaiusercontent.com", "files.oaiusercontent.com", "a.oaiusercontent.com",
             "b.oaiusercontent.com", "c.region.oaiusercontent.com")

    def setUp(self):
        self.now = 1000
        self.tls = tc.TLSCompatibility(HERE / "tls-compatibility.json", clock=lambda: self.now,
                                       resolver=lambda h: {IP}, catalog=HERE / "cloudflare-do-not-inspect.json",
                                       apps=HERE / "unfiltered-apps.json")
        self.a, self.b = context(), context(client="10.0.0.3")
        for name in self.names:
            self.tls.observe(name, [IP])

    def event(self, name, cid, kind=tc.DISCONNECT, device=None):
        c = device or self.a
        c.client.sni, c.client.id = name, cid
        data = types.SimpleNamespace(conn=c.client, context=c)
        if kind is None:
            return self.tls.successful_inspection(data)
        return self.tls.failure(data, kind)

    def test_rotating_uploads_share_only_one_devices_refusals(self):
        a, exact, b, c, d = self.names
        self.assertFalse(self.event(b, "1"))
        self.assertFalse(self.event(exact, "1"))
        self.assertFalse(self.event(c, "2", device=self.b))
        self.assertFalse(self.event(exact, "2"))
        self.assertTrue(self.event(d, "3"))
        for host in self.names:
            self.assertEqual(self.tls.decision(self.a, host), "adaptive_opaque")
            self.assertEqual(self.tls.decision(self.b, host), "inspect")
        self.assertEqual(len(self.tls.cache), 1)
        self.now += tc.CACHE_TTL
        self.tls.observe(a, [IP])
        self.assertEqual(self.tls.decision(self.a, a), "inspect")

    def test_success_anywhere_resets_drops_and_five_uninterrupted_drops_count(self):
        for i in range(6):
            self.event("fresh.oaiusercontent.com" if i == 0 else self.names[i % 5], "ok", None)
            for j in range(4):
                self.assertFalse(self.event(self.names[j], f"{i}-{j}"))
            self.assertEqual(self.tls.decision(self.a, self.names[-1]), "inspect")
        self.event(self.names[2], "ok", None, self.b)
        self.assertTrue(self.event(self.names[4], "last"))
        self.assertEqual(self.tls.decision(self.a, self.names[0]), "adaptive_opaque")

    def test_alert_needs_current_individual_dns_bindings(self):
        _, exact, b, c, _ = self.names
        self.assertFalse(self.event(exact, "3"))
        self.assertFalse(self.event("new.oaiusercontent.com", "4", "unknown_ca"))
        self.a.server.peername = (BAD, 443)
        self.assertFalse(self.event(c, "5", "unknown_ca"))
        self.a.server.peername = None
        self.assertTrue(self.event(exact, "6", "unknown_ca"))
        new = "new.oaiusercontent.com"
        self.assertEqual(self.tls.decision(context(), new), "inspect")
        self.tls.observe(new, [OTHER])
        self.assertEqual(self.tls.decision(context(), new), "inspect")
        self.assertEqual(self.tls.decision(context(OTHER), new), "adaptive_opaque")
        self.assertEqual(self.tls.decision(context(OTHER), b), "inspect")
        self.now += tc.OBSERVED_TTL
        self.assertEqual(self.tls.decision(context(OTHER), new), "inspect")

    def test_alert_is_sufficient_even_after_success(self):
        self.event(self.names[0], "ok", None)
        for i in range(4):
            self.assertFalse(self.event(self.names[i], str(i)))
        self.assertTrue(self.event(self.names[-1], "alert", "unknown_ca"))
        self.assertFalse(self.event(self.names[0], "one more"))
        self.assertFalse(self.event(self.names[2], "second alert", "certificate_rejected"))

    def test_block_prevents_learning_and_overrides_cache(self):
        self.a.client.pureline_app_choices = {"chatgpt": "block"}
        for i, host in enumerate(self.names):
            self.assertFalse(self.event(host, str(i), "unknown_ca"))
        self.assertFalse(self.tls.pending or self.tls.cache)
        self.a.client.pureline_app_choices.clear()
        self.assertTrue(self.event(self.names[1], "1", "unknown_ca"))
        self.assertFalse(self.event(self.names[3], "2", "unknown_ca"))
        self.a.client.pureline_app_choices = {"chatgpt": "block"}
        for host in self.names:
            self.assertEqual(self.tls.decision(self.a, host), "inspect")
        self.a.client.pureline_app_choices.clear()
        self.a.client.pureline_block_undecided = True
        self.assertEqual(self.tls.decision(self.a, self.names[1]), "inspect")

    def test_shared_domains_and_other_families_never_pool(self):
        self.assertEqual(tc.ADAPTIVE_FAMILIES, {"oaiusercontent.com"})
        with patch.object(tc, "SHARED_DOMAINS", tc.SHARED_DOMAINS | {"oaiusercontent.com"}):
            for i, host in enumerate(self.names):
                self.assertFalse(self.event(host, str(i)))
        self.assertFalse(self.tls.cache)
        for i in range(5):
            name = f"server{i}.chase.com"
            self.tls.observe(name, [IP])
            self.assertEqual(self.tls.decision(self.a, name), "inspect")
            self.assertTrue(self.event(name, str(i), "unknown_ca"))
        for host in ("notoaiusercontent.com", "oaiusercontent.com.example", "a.oaiusercontent.com.example"):
            self.assertFalse(self.tls.observe(host, [IP]))
            self.assertEqual(self.tls.decision(self.a, host), "inspect")


class AppChoices(unittest.TestCase):
    def setUp(self):
        self.rows = tc.read_json(HERE / "unfiltered-apps.json")
        self.tls = tc.TLSCompatibility(HERE / "tls-compatibility.json", resolver=lambda h: {IP},
                                       catalog=HERE / "cloudflare-do-not-inspect.json",
                                       apps=HERE / "unfiltered-apps.json")
        self.a, self.b = context(), context(client="10.0.0.3")
        self.a.client.pureline_app_choices = {}

    def test_reject_unknown_and_overlapping_references(self):
        for refs in ({"services": ["bad"]}, {"entries": ["instagram.com"]}, {"streams": ["bad"]},
                     {"stream_hosts": ["bad"]}, {"entries": ["*.unknown.example"]},
                     {"entries": ["i.instagram.com", "i.instagram.com"]}, {"services": ["social-api"]},
                     {"streams": ["mail"]}, {"entries": ["*.whatsapp.net"]}, {"typo": ["signal"]}):
            row = {"id": "new", "name": {"he": "חדש", "en": "New"}, "group": "work", **refs}
            with self.assertRaises(ValueError, msg=refs):
                tc.with_apps(self.tls.policy, [*self.rows, row])
        with self.assertRaises(ValueError):
            tc.with_apps(self.tls.policy, self.rows * 2)

    def test_system_routes_cannot_be_assigned_even_by_exact_entry(self):
        policy = self.tls.policy
        services = ("apple-app-install", "apple-private-root", "apple-system-pinning", "apple-private-relay",
                    "windows-update-private-root", "microsoft-sign-in", "google-app-backends")
        probe = {"id": "probe", "name": {"en": "Probe", "he": "בדיקה"}, "group": "work"}
        entries = set(policy.services["google-gemini"]) - {"gemini.google.com"}
        for service in services:
            self.assertNotIn(service, policy.apps)
            entries.update(policy.services[service])
            with self.assertRaisesRegex(ValueError, "system entry"):
                tc.with_apps(policy, [{**probe, "services": [service]}])
        for app in tc.read_json(HERE / "cloudflare-do-not-inspect.json")["apps"]:
            if app["name"] in ("Apple", "Duo", "Okta", "Stripe"):
                for domain in app["domains"]:
                    entries.add(policy.match(domain)[1] or "*." + domain)
        entries.update(("auth.openai.com", "auth0.openai.com", "setup.auth.openai.com", "*.login.gov.il",
                        "accounts.spotify.com", "login5.spotify.com", "ims-na1.adobelogin.com",
                        "identity.bitwarden.com", "login.tailscale.com", "api.amazon.com", "*.captive.apple.com"))
        for entry in entries:
            self.assertNotIn(entry, policy.owners)
            with self.assertRaisesRegex(ValueError, "system entry", msg=entry):
                tc.with_apps(policy, [{**probe, "entries": [entry]}])

    def test_install_and_system_routing_ignore_the_blocked_default(self):
        self.a.client.pureline_block_undecided = True
        self.a.client.pureline_app_choices = {app: "block" for app in self.tls.policy.apps}
        for host in ("testflight.apple.com", "buy.itunes.apple.com", "iosapps.itunes.apple.com",
                     "iosapps-ssl.itunes.apple.com", "api.push.apple.com", "tas02.cws.update.microsoft.com"):
            self.tls.observe(host, [IP])
            self.assertEqual(self.tls.decision(self.a, host), "opaque", host)
            self.a.server.address = (BAD, 443)
            self.assertEqual(self.tls.decision(self.a, host), "deny", host)
            self.a.server.address = (IP, 443)
        for host in ("p51-buy.itunes.apple.com", "amp-api.apps.apple.com", "captive.apple.com",
                     "play.google.com", "accounts.google.com", "content-push.googleapis.com"):
            self.tls.observe(host, [IP])
            self.assertEqual(self.reject_twice(self.a, host), [True, False], host)
            self.assertEqual(self.tls.decision(self.a, host), "adaptive_opaque", host)
        for host in ("is1-ssl.mzstatic.com", "video-ssl.itunes.apple.com", "play.itunes.apple.com",
                     "cvws.icloud-content.com"):
            self.assertEqual(self.tls.decision(self.a, host), "inspect", host)

    def test_five_drops_cannot_promote_a_blocked_or_undecided_app(self):
        host = "gemini.google.com"
        self.tls.observe(host, [IP])
        for client, explicit in ((self.a.client, True), (self.b.client, False)):
            client.pureline_app_choices = {"gemini": "block"} if explicit else {}
            client.pureline_block_undecided = not explicit
            client.sni = host
            ctx = self.a if explicit else self.b
            data = types.SimpleNamespace(conn=client, context=ctx)
            self.tls.successful_inspection(data)
            for i in range(10):
                client.id = str(i)
                self.assertFalse(self.tls.failure(data, tc.DISCONNECT))
                self.assertEqual(self.tls.last_refusal, "refusal_app_choice")
            self.assertEqual(self.tls.decision(ctx, host), "inspect")
            self.assertFalse(self.tls.pending or self.tls.cache)

            # Learn on this same address under the old default, then reapply its block.
            client.pureline_app_choices, client.pureline_block_undecided = {}, False
            for i in range(5):
                client.id = str(i)
                self.assertEqual(self.tls.failure(data, tc.DISCONNECT), i == 4)
            self.assertEqual(self.tls.decision(ctx, host), "adaptive_opaque")
            client.pureline_app_choices = {"gemini": "block"} if explicit else {}
            client.pureline_block_undecided = not explicit
            self.assertEqual(self.tls.decision(ctx, host), "inspect")
            self.tls.cache.clear()

    def test_gemini_backend_blocks_override_learning_on_this_device_only(self):
        for parent in ("googleapis.com", "clients6.google.com"):
            for label in ("robinfrontend-pa", "proactivebackend-pa"):
                host = label + "." + parent
                self.tls.observe(host, [IP])
                self.a.client.pureline_app_choices = {"gemini": "block"}
                self.a.client.sni = host
                data = types.SimpleNamespace(conn=self.a.client, context=self.a)
                self.tls.successful_inspection(data)
                for i in range(5):
                    self.a.client.id = str(i)
                    self.assertFalse(self.tls.failure(data, tc.DISCONNECT), host)
                self.assertEqual(self.reject_twice(self.a, host), [False, False], host)
                self.assertEqual(self.tls.decision(self.a, host), "inspect")
                self.assertEqual(self.reject_twice(self.b, host), [True, False])
                self.a.client.pureline_app_choices = {}
                self.a.client.pureline_block_undecided = True
                self.assertEqual(self.reject_twice(self.a, host), [False, False])
                self.a.client.pureline_app_choices = {"gemini": "open"}
                self.assertEqual(self.tls.decision(self.a, host), "inspect")
                self.tls.successful_inspection(data)
                for i in range(5):
                    self.a.client.id = str(i)
                    self.assertEqual(self.tls.failure(data, tc.DISCONNECT), i == 4)
                self.assertEqual(self.tls.decision(self.a, host), "adaptive_opaque")
                for choices in ({}, {"gemini": "block"}):
                    self.a.client.pureline_app_choices = choices
                    self.assertEqual(self.tls.decision(self.a, host), "inspect")
                    self.assertEqual(self.tls.decision(self.b, host), "adaptive_opaque")

    def test_gemini_block_does_not_capture_shared_google_services(self):
        self.a.client.pureline_block_undecided = True
        self.a.client.pureline_app_choices = {"gemini": "block"}
        for host in ("accounts.google.com", "oauth2.googleapis.com", "oauthaccountmanager.googleapis.com",
                     "content-push.googleapis.com", "push.clients6.google.com", "play.google.com",
                     "other-pa.googleapis.com", "other-pa.clients6.google.com"):
            self.tls.observe(host, [IP])
            self.assertEqual(self.reject_twice(self.a, host), [True, False], host)
            self.assertEqual(self.tls.decision(self.a, host), "adaptive_opaque")

    def test_device_identifiers_belong_to_one_app_per_platform(self):
        for platform in ("android", "ios"):
            with self.subTest(platform=platform):
                identifiers = [value for row in self.rows for value in row.get(platform, [])]
                self.assertEqual(len(identifiers), len(set(identifiers)))
                first, second = [row for row in self.rows if platform in row][:2]
                duplicate = {**second, platform: [first[platform][0]]}
                with self.assertRaisesRegex(ValueError, f"duplicate app reference: {platform}:"):
                    tc.with_apps(self.tls.policy, [first, duplicate])

    def test_no_choice_for_every_reviewed_entry(self):
        policy = tc.read_policy(HERE / "tls-compatibility.json", catalog=HERE / "cloudflare-do-not-inspect.json")
        hosts = set(policy.rules) | set(policy.suffixes) | {"probe." + h for h in policy.suffixes}
        hosts.update("probe" + e + "." + h for h, e in policy.label_endings.items())
        files_learned = False
        for host in sorted(hosts):
            mode = policy.mode(host)
            self.assertEqual(self.tls.decision(self.a, host), "deny" if mode in ("deny", "opaque") else "inspect", host)
            self.tls.observe(host, [IP])
            if host == "oaiusercontent.com" or host.endswith(".oaiusercontent.com"):
                if files_learned:
                    self.assertEqual(self.tls.decision(self.a, host), "adaptive_opaque")
                    self.assertEqual(self.tls.decision(self.b, host), "inspect")
                    continue
                files_learned = True
            self.assertEqual(self.tls.decision(self.a, host), "inspect" if mode == "adaptive" else mode, host)
            if mode == "adaptive":
                self.assertEqual(self.reject_twice(self.a, host), [True, False], host)
                self.assertEqual(self.tls.decision(self.a, host), "adaptive_opaque", host)
                self.assertEqual(self.tls.decision(self.b, host), "inspect", host)
        for stream in policy.streams:
            for host in stream.hosts:
                self.tls.observed.clear()
                self.tls.observe(host, [IP])
                for port in stream.ports:
                    self.a.server.address = (IP, port)
                    self.assertTrue(self.tls.stream_allowed(self.a, stream.kind), host)
            for net in stream.networks:
                for port in stream.ports:
                    self.a.server.address = (str(net[1]), port)
                    self.assertTrue(self.tls.stream_allowed(self.a, stream.kind), net)

    def reject_twice(self, c, host):
        c.client.sni = host
        data = types.SimpleNamespace(conn=c.client, context=c)
        result = []
        for c.client.id in ("first", "second"):
            result.append(self.tls.failure(data, "unknown_ca"))
        return result

    def test_blocked_start_applies_only_to_app_entries(self):
        self.a.client.pureline_block_undecided = True
        for host in ("chat.signal.org", "i.instagram.com", "x.push.apple.com", "auth.openai.com",
                     "tas03.sls.update.microsoft.com", "api.stripe.com", "firestore.googleapis.com",
                     "login.microsoftonline.com", "ingest.sentry.io"):
            self.tls.observe(host, [IP])
        self.assertEqual(self.tls.decision(self.a, "chat.signal.org"), "deny")
        self.assertEqual(self.tls.decision(self.b, "chat.signal.org"), "opaque")  # imported WireGuard
        self.assertEqual(self.reject_twice(self.a, "i.instagram.com"), [False, False])
        self.assertEqual(self.tls.decision(self.a, "i.instagram.com"), "inspect")
        self.a.client.pureline_app_choices = {"instagram": "open", "signal": "open"}
        self.assertEqual(self.tls.decision(self.a, "i.instagram.com"), "adaptive_opaque")
        self.assertEqual(self.tls.decision(self.a, "chat.signal.org"), "opaque")
        for host in ("x.push.apple.com", "auth.openai.com", "tas03.sls.update.microsoft.com"):
            self.assertEqual(self.tls.decision(self.a, host), "opaque")
        for host in ("api.stripe.com", "firestore.googleapis.com", "login.microsoftonline.com", "ingest.sentry.io"):
            self.assertEqual(self.reject_twice(self.a, host), [True, False])
            self.assertEqual(self.tls.decision(self.a, host), "adaptive_opaque")
        self.a.server.address = self.b.server.address = ("149.154.167.51", 443)
        self.assertFalse(self.tls.stream_allowed(self.a, "raw"))
        self.assertTrue(self.tls.stream_allowed(self.b, "raw"))

    def test_shared_sign_in_never_inherits_blocks_or_explicit_opens(self):
        self.a.client.pureline_block_undecided = True
        self.b.client.pureline_app_choices = {app: "open" for app in self.tls.policy.apps}
        for host in ("accounts.spotify.com", "login5.spotify.com", "api.amazon.com", "identity.bitwarden.com",
                     "api.x.com", "api.twitter.com", "graph.facebook.com", "api-m.paypal.com", "app.asana.com",
                     "api.dropboxapi.com", "api.ebay.com"):
            self.tls.observe(host, [IP])
            self.assertEqual(self.tls.decision(self.b, host), "inspect", host)
            self.assertEqual(self.reject_twice(self.a, host), [True, False], host)
            self.assertEqual(self.tls.decision(self.a, host), "adaptive_opaque", host)
        self.tls.observe("api.spotify.com", [IP])
        self.assertEqual(self.tls.decision(self.b, "api.spotify.com"), "adaptive_opaque")

    def test_shared_mail_address_survives_expiry_and_stops_after_a_gap(self):
        now = 0
        self.tls.clock = lambda: now
        self.a.client.pureline_app_choices = {"gmail": "block", "fastmail": "open"}
        self.a.server.address = self.b.server.address = (IP, 993)
        self.tls.observe("imap.gmail.com", [IP])
        now = 60
        self.tls.observe("imap.fastmail.com", [IP])
        self.assertEqual(self.tls.stream_decision(self.a, "mail"), "deny")
        now = tc.OBSERVED_TTL + 1
        self.assertEqual(self.tls.stream_decision(self.a, "mail"), "deny")
        self.assertTrue(self.tls.stream_allowed(self.b, "mail"))
        now += tc.OBSERVED_TTL
        self.assertFalse(self.tls.stream_allowed(self.b, "mail"))  # History cannot grant access.
        for now in range(8000, 91000, 1800):
            self.tls.observe("imap.fastmail.com", [IP])
            self.assertEqual(self.tls.stream_decision(self.a, "mail"), "deny")
        now += tc.OBSERVED_TTL + 1
        self.tls.observe("imap.fastmail.com", [IP])
        self.assertTrue(self.tls.stream_allowed(self.a, "mail"))

    def test_resolver_mail_history_and_capacity(self):
        from unittest.mock import patch
        now = 0
        self.tls.clock = lambda: now
        self.a.client.pureline_app_choices = {"gmail": "block"}
        self.a.server.address = (IP, 993)
        self.tls.resolve = lambda h: {IP} if h == "imap.gmail.com" else set()
        self.tls.refresh()
        now += tc.DNS_TTL + 1
        self.tls.resolve = lambda h: {IP} if h == "imap.fastmail.com" else set()
        self.tls.refresh()
        self.assertEqual(self.tls.stream_decision(self.a, "mail"), "deny")
        with patch.object(tc, "MAX_MAIL_HISTORY", 1):
            self.tls.observe("imap.gmail.com", [OTHER])
            self.assertEqual(len(self.tls.mail_history), 1)
            self.assertFalse(self.tls.stream_allowed(self.a, "mail"))

    def test_mail_overflow_is_address_specific_and_recovers(self):
        from unittest.mock import patch
        now = 0
        self.tls.clock = lambda: now
        self.a.client.pureline_app_choices = {"gmail": "block", "fastmail": "open"}
        self.a.server.address = (IP, 993)
        with patch.object(tc, "MAX_MAIL_HISTORY", 1):
            self.tls.observe("imap.fastmail.com", [IP])
            now = 100
            self.tls.observe("imap.gmail.com", [OTHER])
            self.assertEqual(self.tls.stream_decision(self.a, "mail"), "pass")
            now += tc.OBSERVED_TTL + 1
            self.tls.observe("imap.fastmail.com", [OTHER])
            self.a.server.address = (OTHER, 993)
            self.assertEqual(self.tls.stream_decision(self.a, "mail"), "deny")
            now = tc.MAIL_HISTORY_TTL + 1
            self.tls.observe("imap.fastmail.com", [OTHER])
            self.assertFalse(self.tls.mail_overflow)
            self.assertEqual(self.tls.stream_decision(self.a, "mail"), "deny")
            now += tc.OBSERVED_TTL + 1
            self.tls.observe("imap.fastmail.com", [OTHER])
            self.assertEqual(self.tls.stream_decision(self.a, "mail"), "pass")

    def test_full_mail_overflow_expires_without_affecting_known_addresses(self):
        from unittest.mock import patch
        now = 0
        self.tls.clock = lambda: now
        self.a.client.pureline_app_choices = {"gmail": "block", "fastmail": "open"}
        with patch.multiple(tc, MAX_MAIL_HISTORY=1, MAX_MAIL_OVERFLOW=1, MAIL_OVERFLOW_BUCKETS=1):
            self.tls.observe("imap.fastmail.com", [IP, OTHER])
            self.tls.observe("imap.gmail.com", [BAD])
            self.tls.observe("imap.fastmail.com", [BAD])
            for ip, expected in ((IP, "pass"), (OTHER, "pass"), (BAD, "deny")):
                self.a.server.address = (ip, 993)
                self.assertEqual(self.tls.stream_decision(self.a, "mail"), expected)
            now = tc.OBSERVED_TTL + 1
            self.tls.observe("imap.fastmail.com", [BAD])
            self.assertEqual(self.tls.stream_decision(self.a, "mail"), "deny")
            now += tc.MAIL_HISTORY_TTL + 1
            self.tls.observe("imap.fastmail.com", [BAD])
            self.assertEqual(self.tls.stream_decision(self.a, "mail"), "pass")

    def test_muse_opens_only_its_two_addresses_on_the_device_that_refused(self):
        # Muse closes silently after our certificate. It stayed broken on 2026-12-27 because neither was listed.
        for host in ("hatch-api.meta.ai", "hatch.metaaivm.com"):
            self.tls.observe(host, [IP])
            self.assertEqual(self.tls.decision(self.a, host), "inspect", host)
            self.a.client.sni, self.a.client.id = host, "first"
            data = types.SimpleNamespace(conn=self.a.client, context=self.a)
            self.assertTrue(self.tls.failure(data, tc.DISCONNECT, certificate_sent=True), host)
            self.assertEqual(self.tls.decision(self.a, host), "adaptive_opaque", host)
            self.assertEqual(self.tls.decision(self.b, host), "inspect", host)
            self.a.client.pureline_app_choices = {"muse": "block"}
            self.assertEqual(self.tls.decision(self.a, host), "inspect", host)
            self.a.client.pureline_app_choices = {}
        # Pictures, pages and every other address of Meta or of someone's Muse computer stay filtered.
        for host in ("meta.ai", "muse.ai", "gateway.meta.ai", "rupload.meta.ai", "metaaivm.com", "other.metaaivm.com",
                     "x.scontent.metaaiusercontent.com", "scontent.xx.fbcdn.net", "www.facebook.com"):
            self.tls.observe(host, [IP])
            self.assertEqual(self.reject_twice(self.a, host), [False, False], host)
            self.assertEqual(self.tls.decision(self.a, host), "inspect", host)

    def test_block_overrides_promotions_and_never_trains_the_cache(self):
        host = "i.instagram.com"
        self.tls.observe(host, [IP])
        self.assertEqual(self.reject_twice(self.a, host), [True, False])
        self.a.client.pureline_app_choices = {"instagram": "block"}
        self.assertEqual(self.tls.decision(self.a, host), "inspect")
        other = "graph.instagram.com"
        self.tls.observe(other, [IP])
        self.assertEqual(self.reject_twice(self.a, other), [False, False])
        self.assertFalse(self.tls.pending)
        self.assertEqual(self.reject_twice(self.b, other), [True, False])
        self.assertEqual(self.tls.decision(self.b, other), "adaptive_opaque")
        self.assertEqual(self.tls.decision(self.a, other), "inspect")

    def test_open_requires_binding_and_matches_only_the_winning_entry(self):
        for app, host in (("instagram", "i.instagram.com"), ("spotify", "de-spclient.spotify.com"),
                          ("chase", "api.chase.com"), ("leumi", "online.leumi.co.il")):
            self.a.client.pureline_app_choices = {app: "open"}
            self.assertEqual(self.tls.decision(self.a, host), "inspect")
            self.tls.observe(host, [IP])
            self.assertEqual(self.tls.decision(self.a, host), "adaptive_opaque")
            self.assertEqual(self.tls.decision(self.b, host), "inspect")
            self.a.server.peername = (BAD, 443)
            self.assertEqual(self.tls.decision(self.a, host), "inspect")
            self.a.server.peername = None
            self.a.server.address = (BAD, 443)
            self.assertEqual(self.tls.decision(self.a, host), "inspect")
            self.a.server.address = (IP, 443)
        self.a.client.pureline_app_choices = {app: "open" for app in self.tls.policy.apps}
        for host in ("mask.icloud.com", "www.instagram.com", "accounts.google.com", "api.stripe.com",
                     "login.gov.il", "robinfrontend-pa.googleapis.com", "ingest.sentry.io"):
            self.tls.observe(host, [IP])
            self.assertEqual(self.tls.decision(self.a, host), "deny" if host == "mask.icloud.com" else "inspect")
        self.a.client.pureline_app_choices = {"instagram": "open"}
        self.tls.observe("graph.facebook.com", [IP])
        self.assertEqual(self.tls.decision(self.a, "graph.facebook.com"), "inspect")

    def test_opaque_and_always_on(self):
        for host in ("chat.signal.org", "new.openai.com", "auth.openai.com", "x.push.apple.com",
                     "tas03.sls.update.microsoft.com"):
            self.tls.observe(host, [IP])
            self.a.client.pureline_app_choices = {"signal": "block", "chatgpt": "block"}
            expected = "deny" if host in ("chat.signal.org", "new.openai.com") else "opaque"
            self.assertEqual(self.tls.decision(self.a, host), expected)
            self.assertEqual(self.tls.decision(self.b, host), "opaque")
            self.a.client.pureline_app_choices = {"signal": "open", "chatgpt": "open"}
            self.assertEqual(self.tls.decision(self.a, host), "opaque")
            self.a.server.address = (BAD, 443)
            self.assertEqual(self.tls.decision(self.a, host), "deny")
            self.a.server.address = (IP, 443)

    def test_stream_blocks_cover_ranges_and_shared_ips_but_leave_web_filtered(self):
        self.tls.observe("g.whatsapp.net", [IP])
        self.tls.observe("imap.gmail.com", [OTHER])
        self.tls.observe("smtp.fastmail.com", [OTHER])
        for app, ip, port, kind in (("whatsapp", IP, 5222, "raw"), ("gmail", OTHER, 993, "mail"),
                                    ("telegram", "149.154.167.51", 443, "raw"),
                                    ("telegram", "2001:b28:f23d::1", 80, "raw")):
            self.a.server.address = self.b.server.address = (ip, port)
            self.a.client.pureline_app_choices = {app: "block", "fastmail": "open"}
            self.assertFalse(self.tls.stream_allowed(self.a, kind))
            self.assertTrue(self.tls.stream_allowed(self.b, kind))
            self.assertEqual(self.tls.decision(self.a, "web.telegram.org"), "inspect")
            self.a.client.pureline_app_choices = {app: "open"}
            self.assertTrue(self.tls.stream_allowed(self.a, kind))
            self.a.server.address = (BAD, port)
            self.assertFalse(self.tls.stream_allowed(self.a, kind))


class RefusedAddresses(unittest.TestCase):
    host = "connect.independent.example"

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path, self.approved = root / "refused.json", root / "approved.json"
        self.now = 1000
        with patch.dict(os.environ, PURELINE_REFUSED_ADDRESSES_PATH=str(self.path)):
            self.tls = tc.TLSCompatibility(HERE / "tls-compatibility.json", clock=lambda: self.now,
                                           resolver=lambda h: {IP}, catalog=HERE / "cloudflare-do-not-inspect.json",
                                           apps=HERE / "unfiltered-apps.json", approved_path=self.approved)
        self.base = self.tls.policy

    def event(self, cid, kind="unknown_ca", source="10.0.0.2", host=None, blocked=False):
        c = context(client=source, cid=cid, sni=host or self.host)
        c.client.pureline_block_undecided = blocked
        data = types.SimpleNamespace(conn=c.client, context=c)
        if kind is None:
            return self.tls.successful_inspection(data)
        return self.tls.failure(data, kind, certificate_sent=True)

    def flush(self, day=None):
        self.tls.recorder.flush(self.tls.lock, self.now, day)
        return json.loads(self.path.read_text())["data"] if self.path.exists() else {}

    def manage(self, action, host=None):
        out = io.StringIO()
        with redirect_stdout(out):
            owner.manage(action, host or self.host, self.base, self.path, self.approved)
        return out.getvalue()

    def trusted_folder(self):
        # Exercise the real file checks as a normal user, substituting only the fixture UID.
        real_stat, real_fstat = Path.stat, os.fstat

        def root(info):
            return types.SimpleNamespace(st_mode=info.st_mode, st_size=info.st_size, st_uid=0, st_nlink=info.st_nlink)

        self.enterContext(patch.object(Path, "stat", lambda path, **kw: root(real_stat(path, **kw))))
        self.enterContext(patch.object(os, "fstat", lambda fd: root(real_fstat(fd))))

    def test_apple_family_is_per_host_and_device_even_with_system_default(self):
        one, two = "appstoreconnect.apple.com", "api.appstoreconnect.apple.com"
        for host in (one, two, "new.icloud.com", "new.apple-cloudkit.com", "new.cdn-apple.com"):
            self.assertTrue(self.tls.observe(host, [IP]))
            self.assertEqual(self.tls.decision(context(), host), "inspect")
        self.assertFalse(self.event("bad", host="other.apple.com"))
        self.assertTrue(self.event("a", host=one, blocked=True))
        self.assertEqual(self.tls.decision(context(), one), "adaptive_opaque")
        self.assertEqual(self.tls.decision(context(client="10.0.0.3"), one), "inspect")
        self.assertEqual(self.tls.decision(context(BAD), one), "inspect")
        self.assertEqual(self.tls.decision(context(), two), "inspect")
        self.assertTrue(self.event("b", host=two))
        self.assertFalse(self.flush())

    def test_family_requires_own_refusal_even_when_app_is_open(self):
        for domain, app in self.base.families.items():
            host = "new." + domain
            self.assertEqual(self.base.mode(domain), "inspect", domain)
            self.assertEqual(self.base.mode("www." + domain), "inspect", domain)
            self.assertTrue(self.tls.observe(host, [IP]), host)
            c = context(sni=host)
            data = types.SimpleNamespace(context=c, conn=c.client)
            if app not in ("apple", "stripe"):
                c.client.pureline_block_undecided = True
                self.assertFalse(self.tls.failure(data, "unknown_ca"), host)
                c.client.pureline_app_choices = {app: "block"}
                self.assertFalse(self.tls.failure(data, "unknown_ca"), host)
                c.client.pureline_app_choices = {app: "open"}
            self.assertEqual(self.tls.decision(c, host), "inspect")
            self.assertTrue(self.tls.failure(data, "unknown_ca"), host)
            self.assertEqual(self.tls.decision(c, host), "adaptive_opaque")
            if app not in ("apple", "stripe"):
                c.client.pureline_app_choices = {app: "block"}
                self.assertEqual(self.tls.decision(c, host), "inspect")
        self.assertFalse(self.tls.recorder.changes)

    def test_media_explicit_rules_and_family_boundaries(self):
        for name in ("music", "podcasts", "books", "media", "video", "tv", "image", "artwork", "mzstatic", "photos"):
            for domain in (*tc.APPLE_DOMAINS, "apps.apple.com", "itunes.apple.com"):
                host = "new-" + name + "." + domain
                self.assertEqual(self.base.mode(host), "inspect", host)
                self.assertFalse(feed.usable(657, host))
                self.assertFalse(self.event("a", host=host))
        for host in ("notapple.com", "foo.apple.com.example", "music.todoist.com", "www.apple.com"):
            self.assertEqual(self.base.mode(host), "inspect", host)
        for mode in ("inspect", "deny"):
            policy = tc.replace(self.base, rules={**self.base.rules, "one.apple.com": mode},
                                suffixes={**self.base.suffixes, "two.apple.com": mode})
            self.assertEqual(policy.mode("one.apple.com"), mode)
            self.assertEqual(policy.mode("a.two.apple.com"), mode)

    def test_shared_and_media_companies_cannot_expand(self):
        self.trusted_folder()
        excluded = ("meta.com facebook.com instagram.com x.com twitter.com tiktok.com snapchat.com pinterest.com "
                    "reddit.com google.com youtube.com netflix.com spotify.com amazon.com ebay.com imgur.com "
                    "twitch.tv temu.com whatsapp.com github.io").split()
        for domain in (*tc.SHARED_DOMAINS, *excluded):
            with self.subTest(domain=domain):
                with self.assertRaises(ValueError):
                    tc.read_families([dict(id="test", company="Example", domains=[domain])])
                for host in (domain, "new." + domain):
                    self.assertFalse(feed.usable(649, host))
                    with self.assertRaises(ValueError):
                        self.manage("approve", host)
        self.assertFalse(self.approved.exists())

    def test_public_ech_names_cannot_be_approved_or_inherit_a_rule(self):
        self.trusted_folder()
        for domain in ("cloudflare-ech.com", "provider-ech.example"):
            with self.assertRaises(ValueError):
                tc.read_families([dict(id="provider", company="Provider", domains=[domain])])
            with self.assertRaises(ValueError):
                tc.suffix_name(domain)
        for name in ("cloudflare-ech.com", "edge.cloudflare-ech.com", "provider-ech.example",
                     "ech.provider.example", "public-ech.apple.com", "ech.openai.com"):
            with self.subTest(name=name):
                self.assertEqual(self.base.match(name), ("inspect", None))
                self.assertFalse(feed.usable(649, name))
                with self.assertRaises(ValueError):
                    self.manage("approve", name.upper() + ".")
        self.manage("approve", "provider.example")
        self.tls.reload_approvals()
        self.assertEqual(self.tls.policy.match("ech.provider.example"), ("inspect", None))
        self.assertEqual(self.tls.policy.mode("tech.provider.example"), "adaptive")
        denied = tc.replace(self.base, suffixes={"provider.example": "deny"})
        self.assertEqual(denied.mode("ech.provider.example"), "deny")

    def test_public_and_uncertain_families_removed(self):
        for domain in "deepseek.com mistral.ai 1password.com bitwarden.com todoist.com trello.com evernote.com monday.com surveymonkey.com moovitapp.com southwest.com teslamotors.com uber.com paypal.com squareup.com stripe.com".split():
            self.assertNotIn(domain, self.base.families)
            self.assertTrue(tc.family_problem(domain))
            self.assertEqual(self.base.mode("new." + domain), "inspect", domain)

    def test_canonical_commands_can_repair_policy_conflicts(self):
        self.trusted_folder()
        self.manage("approve", self.host.upper() + ".")
        self.manage("approve", "xn--bcher-kva.example")
        for bad in ("bücher.example", "site.test..", "bad\n.example"):
            with self.assertRaises(ValueError):
                self.manage("approve", bad)
        self.base = tc.replace(self.base, rules={**self.base.rules, self.host: "deny"})
        with self.assertRaises(ValueError):
            tc.read_approved(self.approved, self.base)
        self.assertIn("inactive - existing policy rule", self.manage("list"))
        self.manage("withdraw", self.host.upper() + ".")
        self.assertEqual(list(tc.read_approved(self.approved, self.base)), ["xn--bcher-kva.example"])

    def test_owner_approves_and_withdraws_a_company_once(self):
        self.trusted_folder()
        domain = "independent.example"
        self.manage("approve", domain)
        self.tls.reload_approvals()
        self.assertIn("approved family", self.manage("list"))
        for host in (domain, "www." + domain, "video." + domain, "new.not" + domain):
            self.assertEqual(self.tls.policy.mode(host), "inspect")
        for host in (self.host, "other." + domain):
            self.assertTrue(self.tls.observe(host, [IP]))
            self.assertEqual(self.tls.decision(context(), host), "inspect")
            self.assertFalse(self.event("a", host=host, blocked=True))
            self.assertTrue(self.event("b", host=host))
            self.assertEqual(self.tls.decision(context(), host), "adaptive_opaque")
        self.manage("withdraw", domain)
        self.manage("approve", domain)
        self.tls.reload_approvals()
        self.assertEqual(self.tls.decision(context(), self.host), "inspect")
        self.manage("withdraw", domain)
        self.tls.reload_approvals()
        self.assertFalse(self.tls.observe(self.host, [IP]))

    def fake_api(self):
        self.trusted_folder()
        self.tls.runtime_path = self.path.with_name("hosts.json")
        config = self.path.parent
        self.enterContext(patch.object(feed, "CONFIG", config))
        (config / "account-id").write_text("a" * 32)
        (config / "cloudflare-resource-library.token").write_text("fixture-only")
        self.api = self.enterContext(patch.object(feed, "HTTPSConnection")).return_value
        return {app: dict(id=app, name="Test " + feed.MARK, hostnames=list(domains))
                for app, domains in self.base.catalog.items()}

    def refresh(self, rows):
        from unittest.mock import Mock
        pages = [dict(success=True, result=list(rows.values())[:4], result_info={"cursor": "next"}),
                 dict(success=True, result=list(rows.values())[4:])]
        self.api.getresponse.side_effect = [Mock(status=200, read=Mock(return_value=json.dumps(p).encode()))
                                            for p in pages]
        return feed.refresh(self.base, self.tls.runtime_path)

    def test_daily_refresh_pagination_new_app_exclusions_reload_and_fallback(self):
        rows = self.fake_api()
        host = "login.new-notion.example"
        rows[649]["hostnames"] += [host, "new.google.com", "cdn.netflix.com", "images.fresh.example",
                                   "www.fresh.example", "fresh.example", "mask.icloud.com"]
        rows[98989] = dict(id=98989, name="Future\x1b " + feed.MARK, hostnames=["future.fresh.example"])
        self.assertTrue(self.refresh(rows))
        self.assertIn("cursor=next", self.api.request.call_args.args[1])
        path = self.tls.runtime_path
        self.assertEqual(path.stat().st_mode & 0o777, 0o644)
        output = io.StringIO()
        with redirect_stdout(output):
            feed.report(path)
        self.assertIn("98989", output.getvalue())
        self.assertNotIn(chr(27), output.getvalue())
        self.assertNotIn("fixture-only", output.getvalue())
        self.assertEqual(self.base.mode(host), "inspect")
        with patch.object(Path, "read_text", side_effect=AssertionError("no credentials in proxy")):
            self.tls.reload_approvals()
        self.assertEqual(self.tls.policy.additions, {host: "notion"})
        self.assertEqual(self.tls.policy.mode("sub." + host), "inspect")
        self.assertEqual(self.tls.policy.mode("mask.icloud.com"), "deny")
        self.assertTrue(self.tls.observe(host, [IP]))
        c = context(sni=host)
        c.client.pureline_app_choices = {"notion": "block"}
        self.assertFalse(self.tls.failure(types.SimpleNamespace(conn=c.client, context=c), "unknown_ca"))
        self.assertEqual(self.tls.decision(context(), host), "inspect")
        self.assertTrue(self.event("1", host=host))
        self.assertEqual(self.tls.decision(context(), host), "adaptive_opaque")
        self.assertEqual(self.tls.decision(context(client="10.0.0.3"), host), "inspect")
        for broken in ("{", "null", '{"schema":1,"hosts":[[98989,"api.future.example"]]}'):
            path.write_text(broken)
            self.tls.reload_approvals()
            self.assertEqual(self.tls.policy.mode(host), "inspect")
            self.assertEqual(self.tls.policy.mode("api.chase.com"), "adaptive")

    def test_daily_app_block_overrides_existing_exact_and_company_approvals(self):
        rows = self.fake_api()
        self.manage("approve", self.host)
        self.manage("approve", "second.example")
        for host in (self.host, "new.second.example"):
            rows[649]["hostnames"].append(host)
        self.assertTrue(self.refresh(rows))
        self.tls.reload_approvals()
        for host in (self.host, "new.second.example"):
            self.tls.observe(host, [IP])
            self.assertTrue(self.event("a", host=host))
            c = context()
            c.client.pureline_app_choices = {"notion": "block"}
            self.assertEqual(self.tls.decision(c, host), "inspect")
            self.assertEqual(self.tls.decision(context(), host), "adaptive_opaque")

    def test_daily_removal_and_unsafe_runtime_revert_to_shipped_policy(self):
        rows = self.fake_api()
        added = "added.work.example"
        rows[649]["hostnames"].append(added)
        removed = "api.monday.com"
        rows[681]["hostnames"] = ["new.monday.com"]
        self.assertTrue(self.refresh(rows))
        self.tls.reload_approvals()
        self.assertEqual(self.tls.policy.mode(removed), "inspect")
        self.assertEqual(self.tls.policy.mode(added), "adaptive")
        path = self.tls.runtime_path
        path.chmod(0o666)
        self.tls.reload_approvals()
        self.assertEqual(self.tls.policy.mode(removed), "adaptive")
        self.assertEqual(self.tls.policy.mode(added), "inspect")
        path.chmod(0o644)
        target = path.with_suffix(".other")
        path.rename(target)
        path.symlink_to(target)
        self.tls.reload_approvals()
        self.assertEqual(self.tls.policy.mode(added), "inspect")

    def test_bad_daily_answer_preserves_last_good_file_and_reports_failure(self):
        rows = self.fake_api()
        self.assertTrue(self.refresh(rows))
        path = self.tls.runtime_path
        original = path.read_bytes()
        too_many = [f"host{i}.fresh.example" for i in range(101)]
        for bad in ({}, {**rows, 648: {**rows[648], "hostnames": [" "]}},
                    {**rows, 648: {**rows[648], "hostnames": ["www.example.com"]}},
                    {**rows, 649: {**rows[649], "hostnames": too_many}},
                    {**rows, 657: {**rows[657], "hostnames": ["one.apple.com"]}},
                    {**rows, 649: {**rows[649], "hostnames": []}}):
            self.assertFalse(self.refresh(bad))
            self.assertEqual(original, path.read_bytes())
            self.assertNotEqual(json.loads(path.with_name(feed.STATUS).read_text())["result"], "ok")
        with patch.object(feed, "MAX_ANSWER", 16):
            self.assertFalse(self.refresh(rows))
        self.api.request.side_effect = RuntimeError("fixture-only")
        self.assertFalse(self.refresh(rows))
        self.assertNotIn("fixture-only", path.with_name(feed.STATUS).read_text())
        self.assertEqual(original, path.read_bytes())

    def test_no_opt_in_no_records_and_no_disk_in_connection_hooks(self):
        with patch.dict(os.environ, PURELINE_REFUSED_ADDRESSES_PATH=""):
            self.assertIsNone(tc.TLSCompatibility(HERE / "tls-compatibility.json").recorder)
        with patch.object(os, "open", side_effect=AssertionError):
            for i in range(4):
                self.assertFalse(self.event(str(i)))
            self.event("ok", None)
            self.assertEqual(self.tls.decision(context(), self.host), "inspect")
        self.assertFalse(self.path.exists())
        self.assertFalse(self.tls.cache or self.tls.pending)
        self.assertNotIn(self.host, str((self.tls.refusals, self.tls.last_refusal, self.tls.snapshot())))

    def test_browser_drops_never_combine_with_alerts_or_other_devices(self):
        for i in range(4):
            self.event(str(i), tc.DISCONNECT)
        self.event("a")
        self.event("a")
        self.event("b", source="10.0.0.3")
        self.assertFalse(self.flush())
        self.now += tc.FAIL_WINDOW
        self.event("c")
        self.assertFalse(self.flush())
        self.event("ok", None)
        for i in range(30):
            self.event(str(i), tc.DISCONNECT)
        self.assertFalse(self.flush())
        self.assertFalse(self.path.exists())
        for i in range(5):
            self.event(str(i), tc.DISCONNECT, source="10.0.0.3")
        self.assertFalse(self.flush())
        self.now += tc.SUCCESS_TTL
        for i in range(5):
            self.event(str(i), tc.DISCONNECT, source="10.0.0.3")
        self.assertEqual(self.flush()[self.host]["count"], 5)

    def test_eviction_cannot_turn_a_browser_into_a_silent_refusal(self):
        with patch.object(refusal_store, "MAX_KEYS", 2):
            self.event("ok", None)
            for n in range(3):
                self.event("other", None, host=f"site{n}.example")
            for i in range(5):
                self.event(str(i), tc.DISCONNECT)
            self.assertFalse(self.flush())
            self.now += tc.SUCCESS_TTL
            for i in range(5):
                self.event(str(i), tc.DISCONNECT)
            self.assertEqual(self.flush()[self.host]["count"], 5)

    def test_only_unlisted_eligible_failures(self):
        for host in ("video-ssl.itunes.apple.com", "mask.icloud.com", "i.instagram.com", "testflight.apple.com",
                     "api.chase.com", "imap.gmail.com", "1.2.3.4", "bad/name", "user@site.test"):
            for i in range(6):
                self.event(str(i), host=host)
        for i in range(6):
            self.event(str(i), blocked=True)
            self.event(str(i), "timeout")
        self.assertFalse(self.flush())

    def test_only_summary_reaches_disk_and_success_does_not_extend_retention(self):
        first = date(2026, 10, 1)
        for n, expected in enumerate((1, 2, "3+", "3+")):
            source = f"10.0.0.{n + 2}"
            with patch.object(refusal_store, "utc_day", return_value=first + timedelta(days=n)):
                self.event("private-id", source=source)
                self.event("private-other", "certificate_rejected", source)
            row = self.flush(first + timedelta(days=n))[self.host]
            self.assertEqual(row, dict(first=str(first), last=str(first + timedelta(days=n)), count=2*n + 2,
                                       devices=expected, kind="certificate_rejected"))
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("10.0.0.", self.path.read_text())
        self.assertNotIn("private", self.path.read_text())
        self.assertIn(self.host, self.flush(first + timedelta(days=16)))
        with patch.object(refusal_store, "utc_day", return_value=first + timedelta(days=17)):
            self.tls.stop_event.set()
            self.tls.file_loop()
        self.assertEqual(json.loads(self.path.read_text())["data"], {})

    def test_any_success_erases_and_suppresses_all_refusals_for_one_day(self):
        for i in range(3):
            self.event(str(i))
        self.assertIn(self.host, self.flush())
        self.event("extra")
        self.event("ok", None, source="10.0.0.3", blocked=True)
        self.assertFalse(self.flush())
        self.now += 86399
        for cid in ("a", "b"):
            self.event(cid)
        self.assertFalse(self.flush())
        self.now += 1
        for cid in ("c", "d"):
            self.event(cid)
        self.assertNotIn("opened", self.flush()[self.host])

    def test_failed_deletion_outlasts_success_window(self):
        other = "keep.independent.example"
        for host in (self.host, other):
            for cid in ("a", "b"):
                self.event(cid, host=host)
        self.assertIn(self.host, self.flush())
        self.event("ok", None, source="10.0.0.3")
        with patch.object(os, "replace", side_effect=OSError), self.assertRaises(OSError):
            self.flush()
        self.now += tc.SUCCESS_TTL + 1
        self.assertEqual(set(self.flush()), {other})
        self.assertNotIn(self.host, self.path.read_text())

    def test_legacy_success_rows_and_flags_are_removed_on_idle_flush(self):
        self.event("a")
        self.event("b")
        row = self.flush()[self.host]
        self.path.write_text(json.dumps({"version": 1, "data": {
            self.host: dict(row, opened=False), "visited.example": dict(row, opened=True)}}))
        self.assertEqual(self.flush(), {self.host: row})
        self.assertNotIn("visited", self.path.read_text())
        self.assertNotIn("opened", self.path.read_text())

    def test_unknown_summary_format_survives_proxy_and_owner_writes(self):
        self.event("a")
        self.event("b")
        self.flush()
        record = json.loads(self.path.read_bytes())
        for version in (0, 2, True):
            record["version"] = version
            self.path.write_text(json.dumps(record))
            before = self.path.read_bytes()
            self.event(str(version))
            with self.assertRaisesRegex(ValueError, "unknown TLS state format"):
                self.flush()
            with self.assertRaisesRegex(ValueError, "unknown TLS state format"):
                self.manage("dismiss")
            self.assertEqual(self.path.read_bytes(), before)

    def test_reject_non_printing_names_before_any_output(self):
        self.event("a")
        self.event("b")
        row = self.flush()[self.host]
        for control in ("\n", "\r", "\x1b", "\x00", "\u202e"):
            host = "address" + control + ".example"
            self.assertFalse(tc.host_name(host))
            self.path.write_text(json.dumps({"version": 1, "data": {self.host: row, host: row}}))
            output = io.StringIO()
            with redirect_stdout(output), self.assertRaisesRegex(ValueError, "invalid refusal"):
                owner.manage("list", None, self.base, self.path, self.approved)
            self.assertEqual(output.getvalue(), "")
            with patch.object(owner.sys, "argv", ["refused_addresses.py", "approve", host]), \
                    redirect_stderr(output), self.assertRaises(SystemExit):
                owner.main()
            self.assertNotIn(host, output.getvalue())
        self.assertFalse(self.approved.exists())

    def test_file_byte_limit_before_creating_temporary_file(self):
        with refusal_store.directory(self.path) as folder, patch.object(os, "open", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "oversized"):
                refusal_store.replace_json(folder, self.path.name, ["a" * refusal_store.MAX_BYTES])
        self.assertFalse(list(self.path.parent.iterdir()))

    def test_capacity_expiry_and_atomic_failure(self):
        for i in range(257):
            for cid in ("a", "b"):
                self.event(cid, host=f"h{i}.example")
            if i == 0:
                self.flush()
        self.assertEqual(len(self.flush()), 256)
        self.assertNotIn("h0.example", self.flush())
        before = self.path.read_bytes()
        self.event("a")
        self.event("b")
        with patch.object(os, "replace", side_effect=OSError), self.assertRaises(OSError):
            self.flush()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(self.flush()[self.host]["count"], 2)
        self.now += tc.FAIL_WINDOW
        for n in range(refusal_store.MAX_COUNT + 10):
            self.event(str(n))
        self.assertEqual(self.flush()[self.host]["count"], refusal_store.MAX_COUNT)
        with patch.object(refusal_store, "MAX_KEYS", 3):
            self.now += tc.SUCCESS_TTL
            for n in range(10):
                self.event("one", host=f"site{n}.example")
            self.assertEqual(len(self.tls.recorder.pending), 3)
            self.now += tc.FAIL_WINDOW
            self.flush()
            self.assertFalse(self.tls.recorder.pending)

    def test_symlink_and_disk_fault_do_not_affect_routing(self):
        target = self.path.with_name("target")
        target.write_text("unchanged")
        self.path.symlink_to(target)
        self.event("a")
        self.event("b")
        with self.assertRaises(OSError):
            self.flush()
        self.assertTrue(self.path.is_symlink())
        self.assertEqual(target.read_text(), "unchanged")
        entered, release = threading.Event(), threading.Event()

        def stall(*args):
            entered.set()
            release.wait(5)
            raise OSError

        with patch.object(self.tls.recorder, "flush", side_effect=stall):
            worker = threading.Thread(target=self.tls.file_loop)
            worker.start()
            try:
                self.assertTrue(entered.wait(2))
                self.assertTrue(self.tls.lock.acquire(timeout=1))
                self.tls.lock.release()
                self.assertFalse(self.event("c"))
                self.assertEqual(self.tls.decision(context(), "mask.icloud.com"), "deny")
            finally:
                self.tls.stop()
                release.set()
                worker.join(2)
            self.assertFalse(worker.is_alive())

    def test_list_reasons_dismiss_and_no_automatic_approval(self):
        for host in (self.host, "a.google.com", "i.pinimg.com"):
            self.event("a", host=host)
            self.event("b", host=host)
        self.flush()
        self.trusted_folder()
        text = self.manage("list")
        for part in (self.host, "pending", "shared domain", "protected"):
            self.assertIn(part, text)
        self.assertFalse(self.approved.exists())
        self.manage("dismiss")
        self.assertNotIn(self.host, self.manage("list"))
        self.assertFalse(self.approved.exists())

    def test_approval_checks_exact_names_shared_domains_and_existing_rules(self):
        self.trusted_folder()
        for host in ("*.example.com", ".example.com", "example", "127.0.0.1", "0x7f.0x1", "::1", "app.example.com/path",
                     "mask.icloud.com", "video-ssl.itunes.apple.com", "a.openai.com", "api.chase.com",
                     "imap.gmail.com", "is1-ssl.mzstatic.com", "outlook.office365.com", "www.instagram.com",
                     *tc.SHARED_DOMAINS, *("a.b." + domain for domain in tc.SHARED_DOMAINS)):
            with self.assertRaises(ValueError, msg=host):
                self.manage("approve", host)
        self.assertFalse(self.approved.exists())
        self.approved.write_text(json.dumps([[f"h{i}.example", "0"*32] for i in range(128)]))
        self.approved.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "limit"):
            self.manage("approve")

    def test_explicit_adaptive_only_bound_device_cache_and_withdraw(self):
        self.trusted_folder()
        self.event("before")
        self.event("before2")
        self.manage("approve")
        self.tls.reload_approvals()
        self.assertEqual(self.tls.policy.mode(self.host), "adaptive")
        self.assertEqual(self.tls.policy.mode("x." + self.host), "inspect")
        self.assertFalse(self.event("a"))
        self.assertFalse(self.event("b"))
        self.tls.observe(self.host, [IP])
        self.assertEqual(self.tls.decision(context(), self.host), "inspect")
        self.assertTrue(self.event("1"))
        self.assertFalse(self.event("2"))
        self.assertEqual(self.tls.decision(context(), self.host), "adaptive_opaque")
        self.assertEqual(self.tls.decision(context(BAD), self.host), "inspect")
        self.assertEqual(self.tls.decision(context(client="10.0.0.3"), self.host), "inspect")
        blocked = context()
        blocked.client.pureline_block_undecided = True
        self.assertEqual(self.tls.decision(blocked, self.host), "inspect")
        self.now += tc.CACHE_TTL
        self.tls.observe(self.host, [IP])
        self.assertEqual(self.tls.decision(context(), self.host), "inspect")
        for i in range(6):
            self.assertFalse(self.event(str(i), blocked=True))
        self.assertFalse(self.tls.pending or self.tls.cache)
        self.assertTrue(self.event("3"))
        self.assertFalse(self.event("4"))
        self.event("5", source="10.0.0.3")
        self.manage("withdraw")
        self.manage("approve")
        self.tls.reload_approvals()
        self.assertFalse(self.tls.cache or self.tls.pending)
        self.manage("withdraw")
        self.tls.reload_approvals()
        self.assertIs(self.tls.policy, self.base)
        self.assertFalse(self.tls.observe(self.host, [IP]))

    def test_reload_without_restart_and_base_policy_changes_win(self):
        self.trusted_folder()
        self.manage("approve")
        activated, withdrawn = threading.Event(), threading.Event()
        reload = self.tls.reload_approvals

        def checked():
            reload()
            (activated if self.tls.approved else withdrawn).set()

        self.tls.reload_approvals = checked
        self.tls.recorder = None
        self.tls.start()
        try:
            self.assertTrue(activated.wait(3))
            self.manage("withdraw")
            self.assertTrue(withdrawn.wait(3))
            self.assertIs(self.tls.policy, self.base)
        finally:
            self.tls.stop()
        self.manage("approve")
        reload()
        for mode in ("inspect", "deny"):
            self.tls.install(tc.replace(self.base, revision=self.base.revision + 1,
                                        rules={**self.base.rules, self.host: mode}))
            reload()
            self.assertEqual(self.tls.decision(context(), self.host), mode)
            self.assertFalse(self.tls.approved)
            self.assertTrue(self.tls.rollback())
            self.assertIs(self.tls.policy, self.base)

    def test_any_unsafe_approval_invalidates_the_entire_file(self):
        self.trusted_folder()
        good = [self.host, "a"*32]
        for bad in ("{", " " * (tc.MAX_POLICY_BYTES + 1), "null", json.dumps([good, good]),
                    json.dumps([good, ["www.youtube.com", "b"*32]]), json.dumps([good, ["mask.icloud.com", "b"*32]]),
                    json.dumps([[f"app{i}.example", "b"*32] for i in range(129)]), "missing", "symlink", "mode", "owner"):
            self.approved.write_text(json.dumps([good]))
            self.approved.chmod(0o644)
            self.tls.reload_approvals()
            self.assertIn(self.host, self.tls.approved)
            self.tls.observe(self.host, [IP])
            self.assertTrue(self.event("a"))
            if bad in ("missing", "symlink"):
                self.approved.unlink()
                if bad == "symlink":
                    self.path.write_text(json.dumps([good]))
                    self.path.chmod(0o644)
                    self.approved.symlink_to(self.path)
            elif bad == "mode":
                self.approved.chmod(0o666)
            elif bad != "owner":
                self.approved.write_text(bad)
            if bad == "owner":
                with patch.object(os, "fstat", return_value=types.SimpleNamespace(st_uid=42, st_size=1, st_mode=0o100644)):
                    self.tls.reload_approvals()
            else:
                self.tls.reload_approvals()
            self.assertIs(self.tls.policy, self.base)
            self.assertFalse(self.tls.cache)
            self.assertEqual(self.tls.decision(context(), "mask.icloud.com"), "deny")
            self.approved.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

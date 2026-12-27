"""Suffix rules, silent certificate pinning and the Cloudflare snapshot."""
import json, types, unittest
from pathlib import Path
import tls_compatibility as tc

HERE = Path(__file__).resolve().parent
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

    def test_common_app_backends_stay_inspected_until_rejected(self):
        for host in ("i.instagram.com", "gew4-spclient.spotify.com", "login.bankhapoalim.co.il", "claude.ai",
                     "restaurant-api.wolt.com", "online.maccabi4u.co.il", "login.microsoftonline.com"):
            self.tls.observe(host, [IP])
            self.assertEqual(self.tls.decision(context(), host), "inspect", host)
            self.fail(host, "certificate_rejected", "1"); self.fail(host, "certificate_rejected", "2")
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
                    self.assertEqual(self.tls.policy.mode(host), "adaptive", host)
        self.tls.observe("www.chase.com", [IP])
        self.assertEqual(self.tls.decision(context(), "www.chase.com"), "inspect")

    def test_catalog_app_is_exempt_after_rejections_across_rotating_addresses(self):
        host = "api.chase.com"
        self.tls.observe(host, [IP]); self.tls.observe(host, [OTHER])
        self.assertFalse(self.fail(host, "certificate_rejected", "1", IP))
        self.assertTrue(self.fail(host, "unknown_ca", "2", OTHER))
        self.assertEqual(self.tls.decision(context(OTHER), host), "adaptive_opaque")
        self.assertEqual(self.tls.decision(context(BAD), host), "inspect")
        self.assertEqual(self.tls.decision(context(client="10.0.0.9"), host), "inspect")
        self.assertEqual(self.tls.decision(context(), "www.chase.com"), "inspect")

    def test_silent_disconnect_needs_three_and_a_family_no_prior_success(self):
        host = "m.revolut.com"
        self.tls.observe(host, [IP])
        self.assertEqual([self.fail(host, tc.DISCONNECT, str(i)) for i in range(3)], [False, False, True])
        host = "oaiusercontent.com"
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
                    entries.add(policy.match(domain)[1])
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
            self.assertEqual(self.reject_twice(self.a, host), [False, True], host)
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
                self.assertEqual(self.reject_twice(self.b, host), [False, True])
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
            self.assertEqual(self.reject_twice(self.a, host), [False, True], host)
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
        for host in sorted(hosts):
            mode = policy.mode(host)
            self.assertEqual(self.tls.decision(self.a, host), "deny" if mode in ("deny", "opaque") else "inspect", host)
            self.tls.observe(host, [IP])
            self.assertEqual(self.tls.decision(self.a, host), "inspect" if mode == "adaptive" else mode, host)
            if mode == "adaptive":
                self.assertEqual(self.reject_twice(self.a, host), [False, True], host)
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
            self.assertEqual(self.reject_twice(self.a, host), [False, True])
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
            self.assertEqual(self.reject_twice(self.a, host), [False, True], host)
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

    def test_block_overrides_promotions_and_never_trains_the_cache(self):
        host = "i.instagram.com"
        self.tls.observe(host, [IP])
        self.assertEqual(self.reject_twice(self.a, host), [False, True])
        self.a.client.pureline_app_choices = {"instagram": "block"}
        self.assertEqual(self.tls.decision(self.a, host), "inspect")
        other = "graph.instagram.com"
        self.tls.observe(other, [IP])
        self.assertEqual(self.reject_twice(self.a, other), [False, False])
        self.assertFalse(self.tls.pending)
        self.assertEqual(self.reject_twice(self.b, other), [False, True])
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


if __name__ == "__main__":
    unittest.main(verbosity=2)

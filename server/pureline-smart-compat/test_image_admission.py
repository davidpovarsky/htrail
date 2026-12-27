"""Run the image admission hooks without a proxy, network, or classifier runtime."""
import asyncio
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as Info
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
with patch.object(sys, "path", [str(HERE), str(HERE.parent / "pureline-image-speed"),
                               str(HERE.parents[1] / "tools/filter-quality"), *sys.path]), patch.dict(sys.modules, {
    "runtime_contract": Info(prepare_runtime=Mock()),
    "mitmproxy": Info(ctx=Mock(), http=Mock()),
    "downstream.pureline_http_addon": Info(LocalImageFilterAddon=object, apply_replacement=Mock()),
    "local_image_filter.image.rewrite": Info(create_failure_placeholder=Mock()),
    "downstream.http_body_bounds": Info(install_http_body_bounds=Mock()),
}):
    from downstream.pureline_addon_candidate import BODYLESS_KEY, UNTYPED_PLACES, PurelineVerifiedFilter
    from downstream.scroll_admission import ScrollAdmission


def flow(number, owner):
    return Info(id=str(number), client_conn=Info(id=owner), metadata={BODYLESS_KEY: True},
                request=Info(method="GET", path="/photo.png", headers={}), response=None)


class Admission(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.proxy = PurelineVerifiedFilter()
        self.proxy.bounds = object()
        self.proxy.pool = Info(closed=False)
        self.proxy.admission = ScrollAdmission(3)

    async def test_bursts_wait_before_downloading_and_finish_on_all_connections(self):
        proxy = self.proxy
        for count in (10, 50, 100, 200):
            admitted, finished = [], []
            release = asyncio.Event()

            async def download(item):
                await proxy.requestheaders(item)
                self.assertIn(item.id, proxy.reserved_images)
                admitted.append(item.id)
                await release.wait()
                await asyncio.sleep(0)
                finished.append(item.client_conn.id)
                proxy._release(item.id)

            jobs = [asyncio.create_task(download(flow(n, n % 5))) for n in range(count)]
            await asyncio.sleep(0)
            self.assertEqual(len(proxy.request_waiters), count - 3)
            self.assertEqual(admitted, ["0", "1", "2"])
            release.set()
            await asyncio.gather(*jobs)
            self.assertEqual([finished.count(n) for n in range(5)], [count // 5] * 5)
            self.assertEqual(proxy.header_peak_active, 3)
            self.assertFalse(proxy.reserved_images or proxy.admission.pending or proxy.admission.active)

    async def test_disconnect_returns_only_that_connections_untyped_places(self):
        proxy = self.proxy
        for n in range(3):
            self.assertTrue(proxy.admission.try_acquire(f"busy{n}", "busy"))
        for n in range(UNTYPED_PLACES):
            item = flow(n, "leaving" if n else "staying")
            item.response = Info(status_code=200, headers={"content-type": "application/octet-stream"})
            proxy.responseheaders(item)
        self.assertEqual(len(proxy.untyped), UNTYPED_PLACES)
        proxy.client_disconnected(Info(id="leaving"))
        self.assertEqual(proxy.untyped, {"0"})
        self.assertEqual(set(proxy.reserved_images), {"0"})
        self.assertEqual(len(proxy.admission.active), 3)


if __name__ == "__main__":
    unittest.main()

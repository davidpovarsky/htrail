import json

import pytest

import policy
from test_cleaner import look
from test_gateway import drive, site  # noqa: F401


def test_rule(tmp_path):
    file = tmp_path / "p.json"
    w = policy.WholeVideo(file)
    assert not any(w.add("v", bytes([i]), True) for i in range(50)) and not w.closed("v")  # off by default
    file.write_text(json.dumps({"whole_video": {"enabled": True, "share": .5, "at_least": 3}}))
    w.checked = 0
    assert [w.add("v", x, b) for x, b in [(b"1", 1), (b"1", 1), (b"2", 1), (b"3", 0)]] == [False] * 4
    assert w.add("v", b"4", True) and w.closed("v") and not w.closed("other")
    file.write_text("{broken")
    w.checked = 0
    assert w.closed("v")  # keeps the last good rule


@pytest.mark.parametrize("name", ["a.mp4", "ts.m3u8", "d.mpd"])
def test_closed_video_stays_closed(site, name, tmp_path, monkeypatch):  # noqa: F811
    file = tmp_path / "p.json"
    file.write_text(json.dumps({"whole_video": {"enabled": True, "share": .1, "at_least": 3}}))
    monkeypatch.setattr(policy.WholeVideo.__init__, "__defaults__", (file,))

    async def work(get):
        async def whole():
            text = (await get("/" + name))[2]
            if name == "a.mp4":
                return text
            if name == "d.mpd":
                parts = ["dinit0.m4s", *sorted(p.name for p in site.glob("dseg0-*.m4s"))]
            else:
                parts = [x for x in text.decode().splitlines() if x and x[0] != "#"]
            return b"".join([(await get("/" + p))[2] for p in parts])
        return await whole(), await whole()
    first, second = drive(site, work)
    red, green, count = look(first)
    assert not red and count == 250 and green and not [t for t in green if t > 8.5]
    red, green, count = look(second)
    assert not red and not green and count == 250

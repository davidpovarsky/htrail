"""What the SVG checker draws for the model. Needs cairosvg, so run it on Linux: python3 -B test_svg.py"""
import base64
import io
import pathlib
import subprocess
import sys
import unittest

from PIL import Image

WORKER = pathlib.Path(__file__).with_name("downstream") / "svg_worker.py"
TOP = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '


def draw(svg):
    r = subprocess.run([sys.executable, "-B", str(WORKER)], input=svg.encode(), capture_output=True)
    return (Image.open(io.BytesIO(r.stdout)).convert("RGB") if r.returncode == 0 else None), r.stderr.decode()


class SVG(unittest.TestCase):
    def test_every_icon_of_a_hidden_collection_is_drawn(self):
        # Inside <defs> and with size 0, as nationalgeographic.com sends them. They were judged as a blank picture.
        icon = '<symbol id="%s" viewBox="0 0 9 9"><rect width="9" height="9" fill="%s"/></symbol>'
        im, _ = draw(TOP + 'style="position:absolute;width:0;height:0"><defs>' + icon % ("a", "#f00") + icon % ("b", "#00f") + "</defs></svg>")
        seen = {c for _, c in im.getcolors(1 << 20)}
        self.assertTrue({(255, 0, 0), (0, 0, 255)} <= seen, seen)

    def test_white_parts_are_visible(self):
        im, note = draw(TOP + 'viewBox="0 0 90 30"><g style="mix-blend-mode:soft-light"><rect width="30" height="30" fill="#311"/>'
                        '<rect x="40" width="20" height="30" fill="#fff"/></g></svg>')
        self.assertEqual((im.getpixel((50, 15)), im.getpixel((80, 15))), ((255,) * 3, (80,) * 3))
        # Our renderer ignores blending, so the viewer must get this drawing and not the file.
        self.assertIn("PURELINE_RASTERIZED_ALLOW", note)

    def test_outer_size_is_the_drawn_size(self):
        im, _ = draw(TOP + 'width="10" height="10" style="width:60px;height:20px"><rect x="40" width="20" height="20"/></svg>')
        self.assertEqual((im.size, im.getpixel((50, 10))), ((60, 20), (0, 0, 0)))

    def test_harmless_leftovers_are_accepted(self):
        self.assertIsNotNone(draw(TOP + 'viewBox="0 0 9 9"><image width="3" height="3"/><mask id="1a" style="mask-type:alpha">'
                                  '<rect width="9" height="9"/></mask><g mask="url(#1a)"><rect width="9" height="9"/></g></svg>')[0])

    def test_a_photo_under_a_cover_is_never_passed_on(self):
        # A browser drops these covers and shows the photo, while our drawing shows the cover.
        data = io.BytesIO()
        Image.new("RGB", (9, 9), "red").save(data, "PNG")
        photo = '<image width="9" height="9" href="data:image/png;base64,%s"/>' % base64.b64encode(data.getvalue()).decode()
        cover = '<rect width="9" height="9" fill="#00f" %s="url(#a)"/>'
        mask = '<mask id="a"><rect width="9" height="9"/></mask>'
        clear = '<filter id="a"><feFlood flood-opacity="0"/></filter>'
        for body in (photo, mask + photo + cover % "mask", clear + photo + cover % "filter"):
            im, note = draw(TOP + 'viewBox="0 0 9 9">' + body + "</svg>")
            self.assertIsNotNone(im)
            self.assertIn("PURELINE_RASTERIZED_ALLOW", note)
        symbol = '<symbol id="b" viewBox="0 0 9 9">%s</symbol>'
        self.assertIsNone(draw(TOP + 'viewBox="0 0 9 9">' + mask + symbol % (photo + cover % "mask") + "</svg>")[0])
        self.assertIsNotNone(draw(TOP + 'viewBox="0 0 9 9">' + symbol % photo + "</svg>")[0])
        # Plain drawings stay sharp SVG files.
        self.assertNotIn("PURELINE_RASTERIZED_ALLOW", draw(TOP + 'viewBox="0 0 9 9">' + mask + cover % "mask" + "</svg>")[1])

    def test_still_refused(self):
        for bad in ('<rect style="width:9px"/>', '<image href="https://example.com/a.png"/>', "<script/>",
                    '<rect style="fill:url(https://example.com/a)"/>', '<rect style="mix-blend-mode:plus-lighter"/>',
                    "<style>svg{width:900px}</style>", '<rect><animate attributeName="x"/></rect>'):
            self.assertIsNone(draw(TOP + 'viewBox="0 0 9 9">' + bad + "</svg>")[0], bad)


if __name__ == "__main__":
    unittest.main()

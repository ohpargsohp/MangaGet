"""圖片完整性與章節標記。"""

import json
import unittest

from tests.helper import JPG, NO_END, Case
from core import chapter_store as cs
from core.image_check import check_file, looks_like_image

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 500 + b"\0\0\0\0IEND\xaeB`\x82"
GIF = b"GIF89a" + b"\1" * 300 + b"\0;"
WEBP = b"RIFF" + (404).to_bytes(4, "little") + b"WEBPVP8 " + b"\1" * 396


class ImageTest(Case):
    def state(self, data):
        f = self.dir / "001.jpg"
        f.write_bytes(data)
        return check_file(f)

    def test_whole_images(self):
        for data in (JPG, PNG, GIF, WEBP, JPG + b"\0" * 100):
            self.assertEqual(self.state(data), "ok", data[:8])

    def test_half_images(self):
        for data in (JPG[:len(JPG) // 3], PNG[:200], GIF[:100], WEBP[:200]):
            self.assertEqual(self.state(data), "cut", data[:8])

    def test_text_is_not_an_image(self):
        for data in (b"", b"  \n", b"<html>", b'{"error":1}', b"[1]", b"Service busy, try later",
                     "網站忙碌中，請稍後再試一次，謝謝您的耐心等候喔".encode(), b"\xef\xbb\xbf<html>"):
            self.assertEqual(self.state(data), "bad", data)

    def test_unknown_binary_format_is_allowed(self):
        self.assertTrue(looks_like_image(b"\x00\x00\x00\x20ftypavif"))
        self.assertTrue(looks_like_image(bytes(range(128, 192))))


class ChapterTest(Case):
    def pages(self, **files):
        for name, data in files.items():
            (self.dir / f"{name[1:]}.jpg").write_bytes(data)

    def old_marker(self, images):
        (self.dir / cs.MARKER).write_text(json.dumps({"images": images, "url": "u"}), encoding="utf-8")

    def test_scan(self):
        self.pages(p001=JPG, p002=NO_END, p003=b"busy")
        self.assertEqual(cs.scan(self.dir), ({1}, {2}))

    def test_good_old_marker_is_upgraded(self):
        self.pages(p001=JPG, p002=JPG)
        self.old_marker(2)
        self.assertTrue(cs.is_complete(self.dir))
        self.assertTrue(cs.read_marker(self.dir)["checked"])

    def test_old_marker_with_half_image_is_rechecked(self):
        self.pages(p001=JPG, p002=NO_END)
        self.old_marker(2)
        self.assertFalse(cs.is_complete(self.dir))

    def test_page_missing_on_site_counts_as_complete(self):
        self.pages(p001=JPG)
        cs.mark_complete(self.dir, 2, "u", [2])
        self.assertTrue(cs.is_complete(self.dir))
        self.assertEqual(cs.site_missing(self.dir), [2])
        (self.dir / "001.jpg").unlink()             # 事後刪掉的圖仍然要補
        self.assertFalse(cs.is_complete(self.dir))


if __name__ == "__main__":
    unittest.main()

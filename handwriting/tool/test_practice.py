import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

import practice_sheet as ps
from pen import mask_sample
from shape import extent


def fake_photo(page, path, turn=True):
    """Fill every box of a page with typed letters and 'photograph' it at an angle."""
    dpi = 200
    k = dpi / 25.4
    img = cv2.cvtColor(np.array(ps.draw_page(page, dpi=dpi)), cv2.COLOR_RGB2BGR)
    for b in ps.boxes(page):
        x = int((b["x"] + 2) * k)
        y = int((b["y"] + ps.BASELINE) * k)
        cv2.putText(img, b["text"], (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.3 * k, (85, 85, 85), 3, cv2.LINE_AA)
    h, w = img.shape[:2]
    src = np.float32([[0, 0], [w, 0], [0, h], [w, h]])
    dst = np.float32([[90, 60], [w + 40, 110], [40, h + 70], [w + 110, h + 20]])
    shot = cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (w + 200, h + 160),
                               borderValue=(120, 110, 100))
    if turn:
        shot = cv2.rotate(shot, cv2.ROTATE_90_COUNTERCLOCKWISE)
    shot = cv2.GaussianBlur(shot, (3, 3), 0)
    cv2.imwrite(str(path), shot)


class PracticeSheetTest(unittest.TestCase):
    def test_reads_page_number_and_every_box(self):
        with tempfile.TemporaryDirectory() as d:
            for page in (1, 2, 3):
                p = Path(d) / f"p{page}.jpg"
                fake_photo(page, p, turn=page != 1)
                got, samples = ps.read_photo(p)
                self.assertEqual(got, page)
                self.assertEqual(len(samples), len(ps.boxes(page)))

    def test_letter_sits_on_baseline(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "p.jpg"
            fake_photo(1, p)
            _, samples = ps.read_photo(p)
            a = next(s for s in samples if s[0] == "a")
            smp = mask_sample(a[2], a[3], a[4], a[5])
            bottom, top = extent(smp)
            self.assertLess(abs(bottom), 0.3)
            self.assertTrue(0.6 < top < 1.6)


if __name__ == "__main__":
    unittest.main()

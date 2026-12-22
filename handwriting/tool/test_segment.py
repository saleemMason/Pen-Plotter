import unittest

import cv2
import numpy as np

import segment


def page():
    img = np.full((400, 600, 3), 245, np.uint8)
    cv2.line(img, (0, 300), (599, 300), (230, 180, 120), 2)            # blue ruled line (BGR)
    cv2.putText(img, "cat", (40, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (110, 110, 110), 3)
    cv2.putText(img, "dog", (330, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (110, 110, 110), 3)
    return img


class SegmentTest(unittest.TestCase):
    def test_ruled_line_is_not_ink(self):
        mask = segment.ink_mask(page())
        self.assertFalse(mask[300, 10:590].any())

    def test_pencil_is_ink(self):
        self.assertGreater(segment.ink_mask(page())[80:130, 30:200].sum(), 200)

    def test_two_words_two_boxes(self):
        boxes, _ = segment.word_boxes(segment.ink_mask(page()))
        self.assertEqual(len(boxes), 2)
        self.assertLess(boxes[0]["x"], boxes[1]["x"])


if __name__ == "__main__":
    unittest.main()

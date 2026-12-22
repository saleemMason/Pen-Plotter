import unittest

import numpy as np

import cut
import pen
import shape


class SamplesTest(unittest.TestCase):
    def test_dot_merges_with_stem(self):
        groups = cut.merge_pieces([(0, 4, "stem"), (1, 3, "dot"), (10, 20, "n")])
        self.assertEqual(len(groups), 2)
        self.assertEqual(sorted(groups[0][2]), ["dot", "stem"])

    def test_letters_assigned_when_counts_match(self):
        groups = [(0, 5, [1]), (8, 12, [2]), (15, 20, [3])]
        self.assertEqual([c for c, _ in cut.assign_letters("cat", groups)], ["c", "a", "t"])

    def test_no_letters_when_counts_differ(self):
        self.assertIsNone(cut.assign_letters("cat", [(0, 5, [1]), (8, 12, [2])]))

    def test_split_at_widest_gap(self):
        groups = [(0, 5, [1]), (7, 12, [2]), (40, 45, [3]), (47, 50, [4])]
        runs = cut.split_words(["an", "ox"], groups)
        self.assertEqual([len(r) for r in runs], [2, 2])

    def test_baseline_and_xheight_ignore_descender(self):
        m = np.zeros((60, 40), bool)
        m[20:40, 0:40] = True      # x-band, rows 20-39
        m[40:58, 5:7] = True       # thin descender
        base, xh = cut.baseline_xheight(m)
        self.assertEqual(base, 39)
        self.assertEqual(xh, 20)

    def test_bar_becomes_one_straight_stroke(self):
        m = np.zeros((40, 100), bool)
        m[18:23, 10:90] = True
        s = pen.strokes(m, baseline=30, xh=20, left=10)
        self.assertEqual(len(s), 1)
        ys = [p[1] for p in s[0]]
        self.assertTrue(all(abs(y - 0.5) < 0.1 for y in ys))

    def test_tall_piece_is_not_an_a(self):
        # baseline 100, x-height 20: a piece reaching 35 px up is an ascender
        self.assertFalse(cut.plausible("a", top=65, bottom=100, width=12, baseline=100, xh=20))
        self.assertTrue(cut.plausible("h", top=65, bottom=100, width=12, baseline=100, xh=20))
        self.assertTrue(cut.plausible("a", top=80, bottom=100, width=14, baseline=100, xh=20))
        self.assertTrue(cut.plausible("g", top=80, bottom=112, width=14, baseline=100, xh=20))

    def test_cut_letters_at_gaps(self):
        crop = np.zeros((20, 60), bool)
        crop[5:15, 2:14] = True
        crop[5:15, 22:36] = True
        crop[5:15, 44:58] = True
        cuts = cut.cut_letters("cat", crop, xh=10)
        self.assertEqual(len(cuts), 3)
        self.assertTrue(14 <= cuts[0][1] <= 22 and 36 <= cuts[1][1] <= 44)

    def test_odd_sample_is_dropped(self):
        bar = {"w": 1, "s": [[[0, 0.5], [1, 0.5]]]}
        post = {"w": 1, "s": [[[0.5, 0], [0.5, 1.5]]]}
        kept = shape.drop_outliers([bar] * 6 + [post], keep=0.9)
        self.assertNotIn(post, kept)

    def test_smoothing_flattens_wobble(self):
        wobble = [(i, 10 + (1 if i % 2 else -1)) for i in range(40)]
        out = pen.smooth(wobble, 5)
        self.assertEqual(out[0], wobble[0])
        self.assertLess(max(abs(y - 10) for _, y in out[3:-3]), 0.5)

    def test_letters_lined_up(self):
        low = {"w": 1, "s": [[[0, 0.2], [1, 1.1]]]}
        high = {"w": 1, "s": [[[0, -0.1], [1, 0.8]]]}
        shape.line_up_letters({"a": [low, high]})
        for smp in (low, high):
            self.assertEqual(shape.extent(smp), (0.0, 1.0))

    def test_stray_dots_removed_but_i_dot_kept(self):
        smp = {"w": 1, "s": [[[0, 0], [0, 1]], [[0.5, 0.4], [0.5, 0.4]], [[0, 1.5], [0, 1.5]]]}
        shape.drop_stray_dots("it", smp)
        self.assertEqual(len(smp["s"]), 2)
        other = {"w": 1, "s": [[[0, 0], [0, 1]], [[0, 1.5], [0, 1.5]]]}
        shape.drop_stray_dots("on", other)
        self.assertEqual(len(other["s"]), 1)

    def test_word_band_ignores_ascender(self):
        word = {"w": 3, "s": [[[0, 0], [0, 1.8]],
                              [[0.5, 0], [0.5, 0.5], [1, 0.5], [1, 0]],
                              [[1.5, 0], [1.5, 0.5], [2, 0.5], [2, 0]]]}
        lo, hi = shape.xband(word)
        self.assertLess(abs(lo), 0.05)
        self.assertLess(abs(hi - 0.5), 0.08)

    def test_straight_tail_gets_a_curl(self):
        g = {"w": 0.6, "s": [[[0.5, 1.0], [0.5, -0.6]]]}
        shape.swoop_tails(g)
        st = g["s"][0]
        self.assertGreater(len(st), 2)
        self.assertLess(min(x for x, _ in st), 0.2)          # curls round to the left
        self.assertGreater(st[-1][1], min(y for _, y in st))  # and comes back up

    def test_curled_tail_left_alone(self):
        g = {"w": 0.6, "s": [[[0.5, 1.0], [0.5, -0.6], [0.2, -0.7], [0.0, -0.5]]]}
        shape.swoop_tails(g)
        self.assertEqual(len(g["s"][0]), 4)

    def test_split_stroke_is_joined(self):
        s = {"w": 1, "s": [[[0.6, 1.0], [0.1, 0.8], [0.5, 0.5]], [[0.55, 0.45], [0.9, 0.2], [0.2, 0.0]]]}
        shape.heal_gaps(s)
        self.assertEqual(len(s["s"]), 1)
        self.assertEqual(s["s"][0][0], [0.6, 1.0])
        self.assertEqual(s["s"][0][-1], [0.2, 0.0])

    def test_separate_strokes_stay_apart(self):
        t = {"w": 1, "s": [[[0.3, 1.4], [0.3, 0.0]], [[0.0, 1.0], [0.7, 1.0]]]}   # t: stem and crossbar
        shape.heal_gaps(t)
        self.assertEqual(len(t["s"]), 2)

    def test_g_is_circle_then_straight_down(self):
        import math
        circle = [[round(0.4 + 0.4 * math.cos(a), 3), round(0.5 + 0.5 * math.sin(a), 3)]
                  for a in [i * 2 * math.pi / 24 for i in range(25)]]
        g = shape.g_from_o({"w": 0.8, "s": [circle]}, "g1")
        self.assertEqual(len(g["s"]), 1)                          # one continuous stroke
        st = g["s"][0]
        lowest = min(range(len(st)), key=lambda i: st[i][1])
        self.assertLess(st[lowest][1], -0.5)                       # goes well below the line
        # just before the swoop the line runs straight down near the circle's right side
        down = [p for p in st if -0.4 < p[1] < 0.3 and p[0] > 0.5 * g["w"]]
        self.assertTrue(down)
        self.assertGreater(st[-1][1], st[lowest][1])               # and the swoop comes back up

    def test_y_is_u_then_straight_down(self):
        u = {"w": 0.8, "s": [[[0.0, 1.0], [0.05, 0.3], [0.3, 0.0], [0.6, 0.2], [0.75, 1.0]]]}
        y = shape.y_from_u(u, "y1")
        st = y["s"][0]
        self.assertEqual(len(y["s"]), 1)
        self.assertLess(min(p[1] for p in st), -0.5)
        top = max(range(len(st)), key=lambda i: st[i][0] + st[i][1])
        below = [p for p in st[top:] if p[1] < 0]
        # from the top of the right arm the line runs down and stays near that arm's x
        self.assertTrue(all(abs(p[0] - st[top][0]) < 0.35 for p in below[:3]))

    def test_tick_beside_a_stroke_is_dropped(self):
        stem = [[0.0, 0.0], [0.0, 1.0]]
        tick = [[0.08, 0.3], [0.08, 0.5]]
        bar = [[-0.3, 0.6], [0.3, 0.6]]
        dot = [[0.0, 1.4], [0.0, 1.4]]
        self.assertEqual(pen.drop_ticks([stem, tick, bar, dot]), [stem, bar, dot])

    def test_width_is_measured_from_the_strokes(self):
        s = {"w": 2.0, "s": [[[0.5, 0.0], [0.9, 1.0]], [[0.7, 0.5], [1.1, 0.5]]]}
        shape.tighten(s)
        self.assertEqual(s["w"], 0.6)
        self.assertEqual(s["s"][0][0], [0.0, 0.0])

    def test_i_with_a_dash_for_a_dot_gets_a_full_stem(self):
        s = {"w": 0.2, "s": [[[0.1, 0.0], [0.1, 0.5]], [[0.0, 1.0], [0.2, 0.95]]]}
        shape.line_up_i(s)
        self.assertEqual(s["s"][0], [[0.1, 0.0], [0.1, 0.95]])
        self.assertAlmostEqual(np.mean(s["s"][1], axis=0)[1], 1.45, places=2)

    def test_low_crossbar_is_lifted(self):
        t = {"w": 0.6, "s": [[[0.3, 1.3], [0.3, 0.4], [0.3, 0.0]], [[0.0, 0.4], [0.6, 0.4]]]}
        shape.line_up_t(t)
        self.assertEqual(t["s"], [[[0.3, 1.5], [0.3, 0.95], [0.3, 0.0]], [[0.0, 0.95], [0.6, 0.95]]])

    def test_k_arm_touches_its_stem(self):
        k = {"w": 0.8, "s": [[[0.1, 0.0], [0.1, 1.5]], [[0.7, 1.4], [0.3, 0.6], [0.7, 0.0]]]}
        shape.line_up_k(k)
        self.assertEqual(k["s"][1], [[0.5, 1.4], [0.1, 0.6], [0.5, 0.0]])
        self.assertEqual(k["s"][0], [[0.1, 0.0], [0.1, 1.5]])

    def test_j_is_an_i_with_a_tail(self):
        i = {"id": "a", "w": 0.1, "s": [[[0.1, 0.0], [0.1, 1.0]], [[0.1, 1.4], [0.1, 1.4]]]}
        j = shape.j_from_i(i, "j1")
        self.assertLess(min(y for _, y in j["s"][0]), -0.5)
        self.assertEqual(j["s"][1], i["s"][1])                      # keeps its dot
        self.assertEqual(i["s"][0], [[0.1, 0.0], [0.1, 1.0]])       # and the i is left alone


if __name__ == "__main__":
    unittest.main()

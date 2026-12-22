"""Work out which ink in a labeled word belongs to which letter."""
import statistics

import cv2
import numpy as np

DESCENDERS = set("gjpqy,;")
ASCENDERS = set("bdfhklt0123456789")
XCHARS = set("acemnorsuvwxz")          # letters exactly one x-height tall


def tall(ch):
    return ch.isupper() or ch.isdigit() or ch in ASCENDERS


def merge_pieces(boxes):
    """Merge ink pieces that sit over each other (i dots, t crossbars, broken strokes).

    boxes: list of (x0, x1, payload). Returns groups sorted left to right,
    each (x0, x1, [payloads])."""
    groups = [[x0, x1, [p]] for x0, x1, p in sorted(boxes, key=lambda b: b[0])]
    changed = True
    while changed:
        changed = False
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                a, b = groups[i], groups[j]
                overlap = min(a[1], b[1]) - max(a[0], b[0])
                narrow = max(1, min(a[1] - a[0], b[1] - b[0]))
                if overlap >= 0.5 * narrow:
                    a[0], a[1], a[2] = min(a[0], b[0]), max(a[1], b[1]), a[2] + b[2]
                    del groups[j]
                    changed = True
                    break
            if changed:
                break
    groups.sort(key=lambda g: g[0])
    return [tuple(g) for g in groups]


def assign_letters(text, groups):
    """Pair each character with a group when the counts match one-to-one, else None."""
    chars = [c for c in text if not c.isspace()]
    return list(zip(chars, groups)) if len(chars) == len(groups) else None


def split_words(words, groups):
    """Split groups into len(words) runs at the widest gaps."""
    if len(words) == 1:
        return [groups]
    gaps = sorted(range(1, len(groups)), key=lambda i: groups[i][0] - groups[i - 1][1], reverse=True)
    cuts = sorted(gaps[: len(words) - 1])
    if len(cuts) < len(words) - 1:
        return None
    runs, prev = [], 0
    for c in cuts + [len(groups)]:
        runs.append(groups[prev:c])
        prev = c
    return runs


def baseline_xheight(mask):
    """Rows holding at least 35% of the busiest row's ink form the x-band."""
    rows = mask.sum(axis=1)
    if rows.max() == 0:
        return mask.shape[0] - 1, 1.0
    busy = np.nonzero(rows >= 0.35 * rows.max())[0]
    return int(busy.max()), float(max(1, busy.max() - busy.min() + 1))


def letter_metrics(pairs, comp_boxes):
    """Baseline and x-height from assigned letters, or None if not enough of them."""
    bottoms, heights = [], []
    for ch, (_, _, ids) in pairs:
        y0 = min(comp_boxes[i][1] for i in ids)
        y1 = max(comp_boxes[i][1] + comp_boxes[i][3] for i in ids)
        if ch.isalnum() and ch not in DESCENDERS:
            bottoms.append(y1)
        if ch in XCHARS:
            heights.append(y1 - y0)
    if not bottoms or not heights:
        return None
    return statistics.median(bottoms), float(statistics.median(heights))


def plausible(ch, top, bottom, width, baseline, xh):
    """Does a piece's size and position fit the character it was paired with?"""
    up, down, wide = (baseline - top) / xh, (bottom - baseline) / xh, width / xh
    if ch in ".,":
        return up < 0.6 and wide < 0.6
    if ch in "'\"":
        return up > 0.9 and bottom < baseline - 0.4 * xh
    if ch.isupper() or ch in ASCENDERS:
        ok = up > (1.2 if ch == "t" else 1.35) and down < 0.4
    elif ch in "gpqy":
        ok = down > 0.3 and up < 1.5
    elif ch == "j":
        ok = down > 0.3
    elif ch == "i":
        ok = 0.6 < up < 2.0 and down < 0.35
    elif ch in XCHARS:
        ok = 0.6 < up < 1.45 and down < 0.35
    else:
        return False
    if ch in "il":
        return ok and wide < 0.6
    if ch in "mw":
        return ok and wide > 0.9
    return ok and 0.25 < wide < 2.2


def prior_width(ch):
    if ch in "il.,'!:;|":
        return 0.35
    if ch in "tfrj1":
        return 0.55
    if ch in "MW":
        return 1.4
    if ch in "mw":
        return 1.3
    return 1.0 if ch.isupper() else 0.8


def cut_letters(text, crop, xh):
    """Split a word crop into one column range per character, cutting at ink valleys.

    Expected widths come from prior_width scaled to the word's width."""
    chars = list(text)
    W = crop.shape[1]
    if len(chars) == 1:
        return [(0, W)]
    prof = np.convolve(crop.sum(axis=0).astype(float), np.ones(3) / 3, "same")
    cand = []
    x = 2
    while x < W - 2:
        if prof[x] <= prof[x - 1] and prof[x] <= prof[x + 1]:
            run = x
            while run + 1 < W - 2 and prof[run + 1] == prof[x]:
                run += 1
            cand.append((x + run) // 2)
            x = run + 1
        else:
            x += 1
    if len(cand) < len(chars) - 1:
        return None
    pri = np.array([prior_width(c) for c in chars])
    exp = pri / pri.sum() * W
    pos = [0] + cand + [W]
    n, m = len(chars), len(pos)
    INF = float("inf")
    cost = np.full((n + 1, m), INF)
    back = np.zeros((n + 1, m), int)
    cost[0][0] = 0
    for k in range(1, n + 1):
        for j in range(1, m):
            if k == n and j != m - 1:
                continue
            if k < n and j == m - 1:
                continue
            cut_ink = prof[pos[j]] / (0.5 * xh) if j < m - 1 else 0
            for i in range(j):
                if cost[k - 1][i] == INF:
                    continue
                seg = pos[j] - pos[i]
                c = cost[k - 1][i] + ((seg - exp[k - 1]) / (0.45 * exp[k - 1] + 0.15 * xh)) ** 2 + cut_ink
                if c < cost[k][j]:
                    cost[k][j], back[k][j] = c, i
    if cost[n][m - 1] == INF:
        return None
    cuts, j = [], m - 1
    for k in range(n, 0, -1):
        i = back[k][j]
        cuts.append((pos[i], pos[j]))
        j = i
    return cuts[::-1]


def clean(m, min_area=10):
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8), connectivity=8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= min_area
    return keep[lab]

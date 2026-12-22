"""Turn an ink mask into single pen lines.

A sample is {"id", "w", "s"}: where it came from, its width, and its strokes. Units: x-height = 1,
baseline at y = 0, y points up, x starts at the sample's left edge. A stroke is a list of [x, y]
points; a pen tap (the dot of an i) is the same point twice.
"""
import cv2
import numpy as np

# all in x-heights
SIMPLIFY = 0.02        # how far a simplified line may stray from the traced one
SMOOTH = 0.12          # moving-average window along a stroke
SPUR = 0.25            # side branches shorter than this are thinning noise
DOT = 0.12             # strokes shorter than this are pen taps

NB = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]


def trace(skel):
    h, w = skel.shape
    on = skel > 0
    pad = np.zeros((h + 2, w + 2), bool)
    pad[1:-1, 1:-1] = on
    deg = sum(np.roll(np.roll(pad, -dy, 0), -dx, 1) for dx, dy in NB)[1:-1, 1:-1] * on
    seen = np.zeros_like(on)
    ys, xs = np.nonzero(on)
    order = np.argsort(deg[ys, xs], kind="stable")
    paths = []
    for k in order:
        x, y = int(xs[k]), int(ys[k])
        if seen[y, x]:
            continue
        pts, pdx, pdy, sx, sy = [], 0, 0, x, y
        while True:
            seen[y, x] = True
            pts.append((x, y))
            best, score = None, -9
            for dx, dy in NB:
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h and on[ny, nx] and not seen[ny, nx]:
                    s = (dx * pdx + dy * pdy) / np.hypot(dx, dy) - (0.01 if dx and dy else 0)
                    if s > score:
                        best, score = (dx, dy), s
            if not best:
                break
            pdx, pdy = best
            x, y = x + pdx, y + pdy
        touching = deg[sy, sx] > 2 or deg[pts[-1][1], pts[-1][0]] > 2
        paths.append((pts, touching))
    return paths


def simplify(pts, tol):
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        ln = np.hypot(dx, dy) or 1e-9
        best, idx = 0, -1
        for i in range(a + 1, b):
            d = abs(dy * (pts[i][0] - ax) - dx * (pts[i][1] - ay)) / ln
            if d > best:
                best, idx = d, i
        if best > tol:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [p for p, k in zip(pts, keep) if k]


def smooth(pts, win):
    """Moving average over `win` points; both ends stay where they are."""
    if len(pts) < 5 or win < 3:
        return pts
    a = np.asarray(pts, float)
    n, h = len(a), win // 2
    c = np.vstack([[0.0, 0.0], np.cumsum(a, axis=0)])
    out = a.copy()
    for i in range(1, n - 1):
        k = min(h, i, n - 1 - i)
        out[i] = (c[i + k + 1] - c[i - k]) / (2 * k + 1)
    return [tuple(p) for p in out]


def chaikin(pts, rounds=2):
    """Round off corners by cutting each one (Chaikin), keeping the ends."""
    for _ in range(rounds):
        if len(pts) < 3:
            break
        new = [pts[0]]
        for p, q in zip(pts, pts[1:]):
            new += [(0.75 * p[0] + 0.25 * q[0], 0.75 * p[1] + 0.25 * q[1]),
                    (0.25 * p[0] + 0.75 * q[0], 0.25 * p[1] + 0.75 * q[1])]
        new.append(pts[-1])
        pts = new
    return pts


def drop_ticks(lines, near=0.16, short=0.35):
    """Remove little leftover ticks that lie right against a longer stroke (they'd plot as stray marks)."""
    def dense(st):
        out = []
        for (x0, y0), (x1, y1) in zip(st, st[1:]):
            n = max(1, int(np.hypot(x1 - x0, y1 - y0) / 0.04))
            out += [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(n + 1)]
        return np.array(out)
    pts = [dense(st) for st in lines]
    size = [float(np.hypot(*(np.diff(np.array(st), axis=0).T)).sum()) for st in lines]
    keep = []
    for i, st in enumerate(lines):
        if size[i] < short:
            others = [pts[j] for j in range(len(lines)) if size[j] > max(short, 1.5 * size[i])]
            if others:
                o = np.vstack(others)
                far = max(float(np.hypot(o[:, 0] - x, o[:, 1] - y).min()) for x, y in pts[i])
                if far < near:
                    continue
        keep.append(st)
    return keep


def strokes(mask, baseline, xh, left):
    """Pen strokes for an ink mask, in x-height units (y up, baseline 0)."""
    m = np.pad(mask.astype(np.uint8) * 255, 2)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    # soften the ragged pencil edge so the centre line doesn't wobble
    m = (cv2.GaussianBlur(m, (0, 0), max(1.0, 0.05 * xh)) > 110).astype(np.uint8) * 255
    skel = cv2.ximgproc.thinning(m, thinningType=cv2.ximgproc.THINNING_ZHANGSUEN)
    out = []
    for pts, touching in trace(skel):
        length = sum(np.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]) for i in range(1, len(pts)))
        if length < SPUR * xh and touching:
            continue
        if length < DOT * xh:
            cx, cy = np.mean([p[0] for p in pts]), np.mean([p[1] for p in pts])
            pts = [(cx, cy), (cx, cy)]
        else:
            pts = smooth(pts, max(3, int(SMOOTH * xh) | 1))
            pts = simplify(pts, SIMPLIFY * xh)
            pts = simplify(chaikin(pts), 0.006 * xh)
        out.append([[round((x - 2 - left) / xh, 3), round((baseline - (y - 2)) / xh, 3)] for x, y in pts])
    return drop_ticks(out)


def sample(lab, comp_boxes, ids, baseline, xh, sid):
    """Crop the pieces `ids` out of the labeled mask and turn them into a sample."""
    x0 = min(comp_boxes[i][0] for i in ids)
    x1 = max(comp_boxes[i][0] + comp_boxes[i][2] for i in ids)
    y0 = min(comp_boxes[i][1] for i in ids)
    y1 = max(comp_boxes[i][1] + comp_boxes[i][3] for i in ids)
    crop = np.isin(lab[y0:y1, x0:x1], list(ids))
    s = strokes(crop, baseline - y0, xh, 0)
    return {"id": sid, "w": round((x1 - x0) / xh, 3), "s": s} if s else None


def mask_sample(m, baseline, xh, sid):
    """Sample from an ink mask whose baseline row is `baseline`."""
    cols = np.nonzero(m.any(axis=0))[0]
    if not len(cols):
        return None
    s = strokes(m, baseline, xh, int(cols[0]))
    return {"id": sid, "w": round((cols[-1] + 1 - cols[0]) / xh, 3), "s": s} if s else None

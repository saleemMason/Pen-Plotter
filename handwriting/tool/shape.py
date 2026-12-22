"""Tidy up samples: drop odd ones, line them up, close breaks, and give g, y and j proper tails."""
import copy
import statistics

import cv2
import numpy as np

from cut import XCHARS, tall


# ---------- outliers ----------

def raster(smp, size=32):
    """Blurred picture of a sample, width stretched to fit, baseline fixed."""
    img = np.zeros((size, size), np.float32)
    w = max(smp["w"], 0.05)
    for st in smp["s"]:
        pts = np.array([[x / w * (size - 4) + 2, (2.0 - y) / 2.7 * (size - 4) + 2] for x, y in st], np.int32)
        cv2.polylines(img, [pts], False, 1.0, 2)
    return cv2.GaussianBlur(img, (0, 0), 1.5).ravel()


def drop_outliers(samples, keep=0.7, min_count=5):
    """Keep the samples most like the rest of their character (removes wrong cut-outs)."""
    if len(samples) < min_count:
        return samples
    r = np.array([raster(x) for x in samples])
    r /= np.linalg.norm(r, axis=1, keepdims=True) + 1e-6
    d = 1 - r @ r.T
    score = np.median(d, axis=1)
    cut = np.quantile(score, keep)
    return [x for x, sc in zip(samples, score) if sc <= cut]


# ---------- lining up ----------

def is_dot(st):
    return len(st) == 2 and st[0] == st[1]


def extent(smp):
    """Lowest and highest y of a sample, ignoring dots."""
    ys = [y for st in smp["s"] if st[0] != st[-1] or len(st) > 2 for _, y in st]
    return (min(ys), max(ys)) if ys else None


def remap(smp, bottom, top, new_bottom, new_top):
    """Stretch a sample so `bottom`..`top` lands on `new_bottom`..`new_top` (same scale for x)."""
    s = float(np.clip((new_top - new_bottom) / max(top - bottom, 1e-3), 0.6, 1.6))
    smp["s"] = [[[round(x * s, 3), round(new_bottom + (y - bottom) * s, 3)] for x, y in st] for st in smp["s"]]
    smp["w"] = round(smp["w"] * s, 3)


def line_up_i(smp, height=0.95, dot_y=1.45):
    """Stem on the line and as tall as a small letter; the dot (or the little dash he makes) above it."""
    stem = min(smp["s"], key=lambda st: min(y for _, y in st))
    b, t = min(y for _, y in stem), max(y for _, y in stem)
    if t - b < 0.1:
        return
    k = height / (t - b)
    foot = float(np.mean([x for x, _ in stem]))
    out = []
    for st in smp["s"]:
        if st is stem:
            out.append([[x, round((y - b) * k, 3)] for x, y in st])
        elif min(y for _, y in st) >= t - 0.05:
            mx, my = np.mean(st, axis=0)
            shift = float(np.clip(mx - foot, -0.15, 0.2)) + foot - mx
            out.append([[round(x + shift, 3), round(y - my + dot_y, 3)] for x, y in st])
    smp["s"] = out


def line_up_t(smp, height=1.5, bar=0.95):
    """His crossbars sit low, which reads as an l with a foot: stretch the part below the bar and
    squeeze the part above, so the bar is level with the small letters."""
    parts = [(p, q) for st in smp["s"] for p, q in zip(st, st[1:])]
    flat = [(abs(q[0] - p[0]), (p[1] + q[1]) / 2) for p, q in parts if abs(q[0] - p[0]) > abs(q[1] - p[1])]
    e = extent(smp)
    if not flat or not e:
        return
    low, high = e
    at = sum(w * y for w, y in flat) / sum(w for w, _ in flat)
    if low + 0.2 < at < high - 0.1:
        smp["s"] = [[[x, round(float(np.interp(y, [low, at, high], [0, bar, height])), 3)] for x, y in st]
                    for st in smp["s"]]


def line_up_k(smp):
    """Bring the arm and leg up against the stem; a gap there makes a k read as l and h."""
    stem = max(smp["s"], key=lambda st: max(y for _, y in st) - min(y for _, y in st))
    rest = [st for st in smp["s"] if st is not stem]
    if not rest:
        return
    x, y = min((p for st in rest for p in st), key=lambda p: p[0])
    up = sorted(stem, key=lambda p: p[1])
    shift = float(np.interp(y, [p[1] for p in up], [p[0] for p in up])) - x
    if shift < 0:
        smp["s"] = [stem] + [[[round(a + shift, 3), b] for a, b in st] for st in rest]


def line_up_letters(letters):
    """Every sample of a letter sits on the baseline and reaches the same height."""
    for ch, smps in letters.items():
        ext = [(x, extent(x)) for x in smps]
        ext = [(x, e) for x, e in ext if e]
        if not ext or not (ch.isalnum()):
            continue
        tops = statistics.median(e[1] for _, e in ext)
        bottoms = statistics.median(e[0] for _, e in ext)
        if ch.isupper():
            tops = 1.5                  # all capitals the same height, however few there are
        for x, (b, t) in ext:
            if ch == "i":
                line_up_i(x)
            elif ch == "t":
                line_up_t(x)
            elif ch in "gjpqy":
                remap(x, b, t, bottoms, 1.0 if ch != "j" else tops)
            elif tall(ch):
                remap(x, b, t, 0.0, tops)
            else:
                remap(x, b, t, 0.0, 1.0 if ch in XCHARS else tops)
            if ch == "k":
                line_up_k(x)


def xband(smp, step=0.02, col=0.05):
    """Baseline and small-letter height of a word, from the lowest and highest ink in each thin column.

    Most columns top out at the small-letter height (ascenders are few); columns that reach
    down to the line give the baseline (tails are few, arch tops are skipped)."""
    pts = []
    for st in smp["s"]:
        if is_dot(st):
            continue
        for (x0, y0), (x1, y1) in zip(st, st[1:]):
            n = max(1, int(np.hypot(x1 - x0, y1 - y0) / step))
            pts += [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(n + 1)]
    if len(pts) < 10:
        return None
    cols = {}
    for x, y in pts:
        lo, hi = cols.get(int(x / col), (y, y))
        cols[int(x / col)] = (min(lo, y), max(hi, y))
    lows = np.array([lo for lo, _ in cols.values()])
    tops = np.array([hi for _, hi in cols.values()])
    top = float(np.median(tops))                       # most columns reach the small-letter height
    floor = float(np.percentile(lows, 10))
    tall_enough = lows[tops - lows >= 0.4 * (top - floor)]   # skip arches of n, m, h
    base = float(np.median(tall_enough)) if len(tall_enough) else floor
    return base, top


def line_up_words(words, approved=()):
    """Whole words sit on the baseline; any whose small letters come out clearly off-size compared
    with his other words are dropped (the page then builds that word from letters instead).
    Words in `approved` were checked by eye and always stay."""
    bands = {}
    for w, smps in words.items():
        has_asc = any(tall(c) for c in w)
        has_desc = any(c in "gjpqy" for c in w)
        for x in smps:
            e = extent(x)
            if not e:
                continue
            b, t = e
            base = 0.0 if has_desc else b
            if has_asc:
                remap(x, base, t, 0.0, t - base)     # already sized by its small letters: sit it on the line
            else:
                remap(x, base, t, 0.0, 1.0)
            bands[id(x)] = xband(x)
    known = [v for v in bands.values() if v]
    if not known:
        return
    h_med = statistics.median(v[1] - v[0] for v in known)
    b_med = statistics.median(v[0] for v in known)
    for w in words:
        words[w] = [x for x in words[w] if bands.get(id(x)) is None or x["id"] in approved or
                    (0.6 * h_med < bands[id(x)][1] - bands[id(x)][0] < 1.6 * h_med
                     and abs(bands[id(x)][0] - b_med) < 0.3)]


# ---------- tails ----------

def swoop_tails(smp, below=-0.15, rx=0.22, ry=0.2, sweep=200):
    """Give a straight tail (g, j, y) a curl: where the lowest stroke ends at its lowest point below
    the line, carry it on round to the left and back up, so a g doesn't read as a 9."""
    lines = [st for st in smp["s"] if len(st) >= 2 and st[0] != st[-1]]
    if not lines:
        return
    st = min(lines, key=lambda st: min(y for _, y in st))
    low = min(y for _, y in st)
    for end in (-1, 0):
        x0, y0 = st[end]
        if y0 < below and y0 <= low + 0.03:
            turn = -np.radians(sweep) * np.arange(1, 9) / 8
            hook = [[round(x0 - rx + rx * np.cos(t), 3), round(y0 + ry * np.sin(t), 3)] for t in turn]
            if end == -1:
                st.extend(hook)
            else:
                st[:0] = hook[::-1]
            return


def g_from_o(smp, new_id, depth=-0.6):
    """A g the way it's written: go round the circle (one of his o's) starting and ending at its
    top right, then one straight line down from there into the swoop."""
    lines = [st for st in smp["s"] if not is_dot(st)]
    if len(lines) != 1 or len(lines[0]) < 6:
        return None
    loop = [list(p) for p in lines[0]]
    xs = [p[0] for p in loop]
    ys = [p[1] for p in loop]
    if np.hypot(loop[0][0] - loop[-1][0], loop[0][1] - loop[-1][1]) > 0.35 * (max(ys) - min(ys)):
        return None                                   # not a closed circle
    if loop[0] == loop[-1]:
        loop = loop[:-1]
    area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(loop, loop[1:] + loop[:1]))
    if area < 0:
        loop.reverse()                                # anticlockwise, as a g's circle is written
    k = max(range(len(loop)), key=lambda i: loop[i][0] + 0.6 * loop[i][1])   # top-right point
    loop = loop[k:] + loop[:k] + [loop[k]]
    x0, y0 = loop[-1]
    right = max(xs)
    stem = [[round(x0 + (right - x0) * t - 0.03 * t, 3), round(y0 + (depth - y0) * t, 3)]
            for t in np.linspace(0.15, 1.0, 7)]
    s = {"id": new_id, "w": smp["w"], "s": [loop + stem]}
    swoop_tails(s, below=-0.3)
    tighten(s)
    return s


def y_from_u(smp, new_id, depth=-0.6):
    """A y the way it's written: one of his u's, finishing at its top right, then one straight
    line down from there into the swoop."""
    lines = [st for st in smp["s"] if not is_dot(st)]
    if len(lines) != 1 or len(lines[0]) < 5:
        return None
    st = [list(p) for p in lines[0]]
    if st[0][0] > st[-1][0]:
        st.reverse()                                  # finish on the right-hand arm
    x0, y0 = st[-1]
    if y0 < 0.6:
        # the arm comes back down to the line: go from the top of that arm instead
        top = max(range(len(st)), key=lambda i: st[i][1] + 0.3 * st[i][0])
        if st[top][0] < 0.5 * smp["w"]:
            return None
        st = st[: top + 1]
        x0, y0 = st[-1]
    stem = [[round(x0 - 0.04 * t, 3), round(y0 + (depth - y0) * t, 3)] for t in np.linspace(0.12, 1.0, 8)]
    s = {"id": new_id, "w": smp["w"], "s": [st + stem]}
    swoop_tails(s, below=-0.3)
    tighten(s)
    return s


def j_from_i(smp, new_id, depth=-0.55):
    """A j from one of his i's: carry the foot of the stem on down below the line.
    swoop_tails then curls the end."""
    s = copy.deepcopy(smp)
    ends = [(-st[end][1], si, end) for si, st in enumerate(s["s"]) if len(st) >= 2 and st[0] != st[-1]
            for end in (0, -1) if st[end][1] < 0.35]
    if not ends:
        return None
    _, si, end = max(ends)
    st = s["s"][si]
    if end == 0:
        st.reverse()
    x0, y0 = st[-1]
    st += [[round(x0 - 0.04 * k / 5, 3), round(y0 + (depth - y0) * k / 5, 3)] for k in range(1, 6)]
    s["id"] = new_id
    return s


# ---------- cleaning ----------

def heal_gaps(smp, gap=0.15):
    """Join stroke pieces whose ends nearly touch (pencil skips, breaks in the traced line),
    so an s or c is drawn as one smooth line instead of two with a split."""
    lines = [st for st in smp["s"] if not is_dot(st)]
    dots = [st for st in smp["s"] if is_dot(st)]
    while True:
        best = None
        for i in range(len(lines)):
            for j in range(i + 1, len(lines)):
                for ei in (0, -1):
                    for ej in (0, -1):
                        a, b = lines[i][ei], lines[j][ej]
                        d = float(np.hypot(a[0] - b[0], a[1] - b[1]))
                        if d < gap and (best is None or d < best[0]):
                            best = (d, i, j, ei, ej)
        if best is None:
            break
        _, i, j, ei, ej = best
        a = lines[i] if ei == -1 else lines[i][::-1]      # a ends where b starts
        b = lines[j] if ej == 0 else lines[j][::-1]
        lines[i] = a + b
        del lines[j]
    smp["s"] = lines + dots


def drop_stray_dots(text, smp):
    """Keep pen taps only where the writing has them: i/j dots and full stops."""
    keep = []
    for st in smp["s"]:
        if is_dot(st):
            y = st[0][1]
            dotted = any(c in "ij" for c in text) and y > 1.1
            stop = text in ".,:;!?" and y < 0.6
            if not (dotted or stop):
                continue
            if dotted and y > 1.6:          # i/j dot floating too high: bring it down
                st = [[st[0][0], 1.6], [st[0][0], 1.6]]
        keep.append(st)
    smp["s"] = keep


def tighten(smp):
    """Measure a sample from its strokes, so removed ticks don't leave gaps beside it."""
    xs = [x for st in smp["s"] for x, _ in st]
    if xs:
        left = min(xs)
        smp["s"] = [[[round(x - left, 3), y] for x, y in st] for st in smp["s"]]
        smp["w"] = round(max(xs) - left, 3)

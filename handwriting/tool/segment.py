"""Find handwritten words on a photo and make numbered contact sheets for labeling.

    python handwriting/tool/segment.py sheet12 [sheet13 ...]

Writes handwriting/labels/<sheet>.boxes.json (where each box is) and handwriting/work/<sheet>.contactN.png
(the boxes with their numbers). Then write what they say in handwriting/labels/<sheet>.json and run build.py.
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PHOTOS = ROOT / "photos"
LABELS = ROOT / "labels"
WORK = ROOT / "work"
SHEETS = json.loads((Path(__file__).parent / "sheets.json").read_text())

INK_LEVEL = 205        # normalized grey (0-255) below which a pixel is ink
FAINT_LEVEL = 222      # on lined paper, pencil this faint counts if it touches darker pencil
ZOOM = 2               # lined pages are traced this many times enlarged
RULE_BLUE = 18         # blue minus red above this = notebook ruling
RULE_RED = 30          # red minus blue above this = margin line
TABLE_LINE_PX = 90     # straight runs at least this long are table borders
MIN_PIECE_AREA = 12


def load(sheet):
    img = cv2.imread(str(PHOTOS / f"{sheet}.jpg"))
    if img is None:
        raise SystemExit(f"Can't read {sheet}.jpg")
    turns = SHEETS.get(sheet, {}).get("rotate_cw", 0) // 90 % 4
    for _ in range(turns):
        img = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    return img


def normalized_grey(bgr):
    """Grey image with the paper flattened to white (removes shadows and shading)."""
    grey = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))
    bg = cv2.morphologyEx(grey, cv2.MORPH_CLOSE, kernel)
    bg = cv2.GaussianBlur(bg, (0, 0), 5)
    return np.clip(grey.astype(np.float32) / np.maximum(bg, 1) * 255, 0, 255).astype(np.uint8)


def ruled_lines(grey, step=8):
    """Follow each ruled line across an evened-out grey page. Returns one row-per-column array per line."""
    dark = cv2.blur(255 - grey.astype(np.float32), (121, 1))
    # a ruled line is a thin dark ridge: darker than the rows just above and below it
    ridge = dark - 0.5 * (np.roll(dark, 5, 0) + np.roll(dark, -5, 0))
    ridge[:6] = ridge[-6:] = 0
    H, W = ridge.shape
    mid = cv2.blur(ridge, (241, 1))[:, W // 2]
    starts = [y for y in range(6, H - 6) if mid[y] > 18 and mid[y] == mid[max(0, y - 20): y + 21].max()]
    lines = []
    for y0 in starts:
        rows = np.full(W, y0)
        for direction in (1, -1):
            y, x = y0, W // 2
            while 0 <= x < W:
                lo, hi = max(0, y - 2), min(H, y + 3)
                best = lo + int(np.argmax(ridge[lo:hi, x]))
                if ridge[best, x] > 12:
                    y = best
                end = x + direction * step
                a, c = sorted((x, end))
                rows[max(0, a): max(0, min(W, c + 1))] = y
                x = end
        lines.append(rows)
    return lines


def without_lines(ink, val, lines, k=1):
    """Take followed lines out of the ink, except where pencil crosses or is clearly darker.
    k: how many mask pixels per photo pixel."""
    H, W = ink.shape
    out = ink.copy()
    cols = np.arange(W)
    for rows in lines:
        at = lambda d: np.clip(rows + d, 0, H - 1)
        core = np.min([val[at(d), cols] for d in range(-k, k + 1)], axis=0)
        # typical darkness of the bare line nearby (pencil is the minority along it)
        pad = np.pad(core[::k], 100, mode="edge")
        bare = np.percentile(np.lib.stride_tricks.sliding_window_view(pad, 201), 60, axis=1)
        bare = np.repeat(bare, k)[:W]
        crossing = ink[at(-4 * k), cols] & ink[at(4 * k), cols]
        for d in range(-3 * k, 3 * k + 1):
            v = val[at(d), cols]
            out[at(d), cols] = ink[at(d), cols] & (crossing | (v < bare - 25))
    return out


def scale_lines(lines, k, width):
    """Followed lines (one row per photo column) in k-times-enlarged pixels."""
    xs = np.arange(width) / k
    return [np.round(np.interp(xs, np.arange(len(r)), r) * k + (k - 1) / 2).astype(int) for r in lines]


def ink_on_ruled_paper(raw, k=ZOOM):
    """Ink on lined paper, k times enlarged so small loops (the eye of an e) stay open.
    Ruled lines and the left margin are followed and taken out. How dark a pixel must be depends
    on how dark the pencil is around it, so heavy strokes don't swell and faint ones aren't lost."""
    grey = normalized_grey(raw)
    big = cv2.resize(grey, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    val = cv2.GaussianBlur(big, (0, 0), 0.6 * k).astype(np.int16)
    around = cv2.erode(val.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (6 * k + 1, 6 * k + 1)))
    around = cv2.GaussianBlur(around, (0, 0), 2 * k).astype(np.int16)
    ink = (val < FAINT_LEVEL) & (val < 245 - 0.45 * (245 - around))
    ink = without_lines(ink, val, scale_lines(ruled_lines(grey), k, big.shape[1]), k)
    margins = [m for m in ruled_lines(grey.T) if np.median(m) < 0.2 * grey.shape[1]]
    ink = without_lines(ink.T, val.T, scale_lines(margins, k, big.shape[0]), k).T
    m = cv2.morphologyEx(ink.astype(np.uint8) * 255, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    strong = np.bincount(lab[(val < INK_LEVEL) & (m > 0)], minlength=n)
    keep = (stats[:, cv2.CC_STAT_AREA] >= MIN_PIECE_AREA * k * k) & (strong >= 6 * k * k)
    keep[0] = False
    return keep[lab]


def ink_mask(bgr, ruled_paper=False):
    """True where there is pencil or pen, without ruled lines or table borders."""
    if ruled_paper:
        return ink_on_ruled_paper(bgr)
    norm = normalized_grey(bgr)
    ink = norm < INK_LEVEL
    b, _, r = [c.astype(np.int16) for c in cv2.split(bgr)]
    ruling = ((b - r > RULE_BLUE) | (r - b > RULE_RED)) & (norm > 120)
    ink &= ~ruling
    m = ink.astype(np.uint8) * 255
    lines = np.zeros_like(m)
    for k in ((TABLE_LINE_PX, 1), (1, TABLE_LINE_PX)):
        lines |= cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, k))
    lines = cv2.dilate(lines, np.ones((3, 3), np.uint8))
    m[lines > 0] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= MIN_PIECE_AREA
    return keep[lab]


def piece_height(mask):
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    hs = [s[cv2.CC_STAT_HEIGHT] for s in stats[1:] if s[cv2.CC_STAT_AREA] > 40]
    return float(np.median(hs)) if hs else 20.0


def word_boxes(mask):
    """Group ink pieces into word boxes, in reading order."""
    h = piece_height(mask)
    kx, ky = max(3, int(h * 0.55)), max(3, int(h * 0.22))
    grown = cv2.dilate(mask.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_RECT, (kx, ky)))
    n, _, stats, _ = cv2.connectedComponentsWithStats(grown, connectivity=8)
    H, W = mask.shape
    boxes = []
    for s in stats[1:]:
        x, y, w, hh = (int(s[0]), int(s[1]), int(s[2]), int(s[3]))
        # undo the growth
        x0, y0 = x + kx // 2, y + ky // 2
        w0, h0 = max(1, w - kx + 1), max(1, hh - ky + 1)
        if h0 < h * 0.4:
            continue
        if w0 > W * 0.6 or h0 > h * 6:
            continue
        boxes.append({"x": x0, "y": y0, "w": w0, "h": h0})
    boxes.sort(key=lambda b: (b["y"] + b["h"] / 2, b["x"]))
    rows, cur = [], []
    for b in boxes:
        cy = b["y"] + b["h"] / 2
        if cur and abs(cy - np.mean([c["y"] + c["h"] / 2 for c in cur])) > h * 0.9:
            rows.append(cur)
            cur = []
        cur.append(b)
    if cur:
        rows.append(cur)
    out = [b for row in rows for b in sorted(row, key=lambda b: b["x"])]
    for i, b in enumerate(out):
        b["id"] = i
    return out, h


def darkness(norm, mask, b):
    """How dark a box's ink is (20th percentile grey); printed text is darker than pencil."""
    sl = (slice(b["y"], b["y"] + b["h"]), slice(b["x"], b["x"] + b["w"]))
    m = mask[sl]
    return int(np.percentile(norm[sl][m], 20)) if m.any() else 255


def printed_cut(values):
    """Split box darkness into two groups; return the grey level between them, or None."""
    v = np.sort(np.asarray(values, float))
    if len(v) < 6:
        return None
    lo, hi = v[len(v) // 4], v[3 * len(v) // 4]
    for _ in range(20):
        cut = (lo + hi) / 2
        lo, hi = v[v < cut].mean(), v[v >= cut].mean()
    return (lo + hi) / 2 if hi - lo > 50 else None


def contact_sheets(norm, boxes, sheet, per_page=36, width=1500):
    pad, label_h, gap = 6, 18, 10
    pages, page, x, y, row_h = [], None, gap, gap, 0

    def new_page():
        return np.full((1500, width), 255, np.uint8)

    page = new_page()
    count = 0
    for b in boxes:
        crop = norm[max(0, b["y"] - pad): b["y"] + b["h"] + pad, max(0, b["x"] - pad): b["x"] + b["w"] + pad]
        scale = min(1.6, 90 / max(crop.shape[0], 1), (width - 2 * gap) / max(crop.shape[1], 1))
        crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        ch, cw = crop.shape
        if x + cw > width - gap:
            x, y, row_h = gap, y + row_h + gap, 0
        if y + label_h + ch > page.shape[0] - gap or count >= per_page:
            pages.append(page)
            page, x, y, row_h, count = new_page(), gap, gap, 0, 0
        cv2.putText(page, str(b["id"]), (x, y + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.55, 0, 2)
        page[y + label_h: y + label_h + ch, x: x + cw] = crop
        cv2.rectangle(page, (x - 2, y + label_h - 2), (x + cw + 1, y + label_h + ch + 1), 170, 1)
        x += cw + gap * 2
        row_h = max(row_h, label_h + ch)
        count += 1
    pages.append(page)
    paths = []
    for i, p in enumerate(pages):
        used = p.min(axis=1) < 255
        last = int(np.nonzero(used)[0].max()) + 12 if used.any() else 50
        path = WORK / f"{sheet}.contact{i + 1}.png"
        cv2.imwrite(str(path), p[:last])
        paths.append(path)
    return paths


def sheet_mask(sheet):
    info = SHEETS.get(sheet, {})
    mask = ink_mask(load(sheet), info.get("lined", False))
    if info.get("margin"):
        # everything left of the page's margin line is line numbers, not writing
        ys, xs = (np.array(info["margin"]) * ZOOM).T
        edge = np.interp(np.arange(mask.shape[0]), ys, xs)
        mask &= np.arange(mask.shape[1])[None, :] >= edge[:, None]
    return mask


def page_lines(sheet):
    """The ruled lines of a lined page, in mask pixels."""
    raw = load(sheet)
    return scale_lines(ruled_lines(normalized_grey(raw)), ZOOM, raw.shape[1] * ZOOM)


def rows_of(comp_boxes, lines):
    """Which ruled line each ink piece is written on: {piece id: line index}.

    comp_boxes: {id: (x, y, w, h)}. Tails that hang into the next row stay with their own row."""
    mids = [np.median(r) for r in lines]
    sp = float(np.median(np.diff(mids)))
    out = {}
    for i, (x, y, w, h) in comp_boxes.items():
        if h > 2.2 * sp or w > 14 * sp:
            continue                                  # page edge or a stray line
        at = [r[min(len(r) - 1, x + w // 2)] for r in lines]
        if h < 0.3 * sp:                              # dots, commas, dashes: the line just below
            below = [k for k, ly in enumerate(at) if ly + 0.15 * sp >= y + h / 2]
            if below:
                out[i] = below[0]
            continue
        over = [min(y + h, ly) - max(y, ly - 0.6 * sp) for ly in at]
        k = int(np.argmax(over))
        if over[k] > 0:
            out[i] = k
    return out


def lined_boxes(sheet, mask):
    """Word boxes for a page of lined paper, row by row."""
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    comps = {i: tuple(int(v) for v in stats[i][:4]) for i in range(1, n)}
    rows = {}
    for i, k in rows_of(comps, page_lines(sheet)).items():
        rows.setdefault(k, []).append(comps[i])
    h = piece_height(mask)
    out = []
    for k in sorted(rows):
        cur = None
        for x, y, w, hh in sorted(rows[k]):
            if cur and x - (cur["x"] + cur["w"]) < 0.48 * h:
                x1 = max(cur["x"] + cur["w"], x + w)
                y1 = max(cur["y"] + cur["h"], y + hh)
                cur["y"] = min(cur["y"], y)
                cur["w"], cur["h"] = x1 - cur["x"], y1 - cur["y"]
            else:
                cur = {"x": x, "y": y, "w": w, "h": hh, "row": k}
                out.append(cur)
    out = [b for b in out if b["w"] > 0.3 * h]
    for i, b in enumerate(out):
        b["id"] = i
    return out, h


def segment(sheet):
    if (LABELS / f"{sheet}.json").exists():
        raise SystemExit(f"{sheet} is already labeled. Finding its boxes again could renumber them, "
                         f"so delete handwriting/labels/{sheet}.json first if you really want to start over.")
    LABELS.mkdir(exist_ok=True)
    WORK.mkdir(exist_ok=True)
    img = load(sheet)
    mask = sheet_mask(sheet)
    lined = SHEETS.get(sheet, {}).get("lined", False)
    boxes, h = lined_boxes(sheet, mask) if lined else word_boxes(mask)
    norm = normalized_grey(img)
    if lined:
        norm = cv2.resize(norm, None, fx=ZOOM, fy=ZOOM, interpolation=cv2.INTER_CUBIC)
    for b in boxes:
        b["dark"] = darkness(norm, mask, b)
    cut = printed_cut([b["dark"] for b in boxes]) if SHEETS.get(sheet, {}).get("printed") else None
    for b in boxes:
        b["printed"] = bool(cut is not None and b["dark"] < cut)
    (LABELS / f"{sheet}.boxes.json").write_text(json.dumps({"piece_h": h, "boxes": boxes}))
    for old in WORK.glob(f"{sheet}.contact*.png"):
        old.unlink()
    shown = [b for b in boxes if not b["printed"]]
    paths = contact_sheets(norm, shown, sheet)
    print(f"{sheet}: {len(shown)} of {len(boxes)} boxes (cut {cut}), piece height {h:.0f}px, {len(paths)} contact sheet(s)")


if __name__ == "__main__":
    for s in sys.argv[1:]:
        segment(s)

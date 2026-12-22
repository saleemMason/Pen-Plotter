"""Printable practice sheet for clean handwriting samples, and the reader for filled-in photos.

    python handwriting/tool/practice_sheet.py     makes handwriting/practice-sheet.pdf

Photos of filled-in sheets go in handwriting/photos/practice/; build.py reads them.

The four black corner squares let a phone photo be straightened; the small
squares next to the top-middle say which page it is (1, 2 or 3 squares).
"""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

import segment

ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / "practice-sheet.pdf"
PHOTOS = ROOT / "photos" / "practice"

PAGE_W, PAGE_H = 210.0, 297.0
MARK = 10.0                                   # corner square size, mm
MARKS = [(12, 12), (198, 12), (12, 285), (198, 285)]   # centres: TL, TR, BL, BR
ID_Y, ID_SIZE, ID_STEP = 12.0, 4.0, 8.0
GRID_X, GRID_Y, ROW_H = 15.0, 34.0, 15.0
LABEL_W, BOX_W, GROUP_GAP = 10.0, 19.0, 8.0
WORD_LABEL_W, WORD_BOX_W = 30.0, 72.0
XLINE, BASELINE = 5.0, 10.0                   # guide lines, mm below the box top (x-height 5 mm)
INSET = 1.3                                   # stay clear of the printed box edge when reading

LOWER = list("abcdefghijklmnopqrstuvwxyz")
UPPER = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
WORDS = ["I", "you", "my", "me", "your", "love", "from", "Dear",
         "very", "like", "play", "day", "today"]


def pairs(chars):
    return [("chars", chars[i:i + 2]) for i in range(0, len(chars), 2)]


PAGES = [
    pairs(LOWER + list("012345")),
    pairs(list("6789") + UPPER + list(".,")),
    pairs(list("!?'\":-")) + [("word", w) for w in WORDS],
]


def boxes(page):
    """Every writing box on a page: (label, x, y, w, h) in mm, plus copy number."""
    out = []
    for r, (kind, content) in enumerate(PAGES[page - 1]):
        y = GRID_Y + r * ROW_H
        if kind == "chars":
            for g, ch in enumerate(content):
                x0 = GRID_X + g * (LABEL_W + 4 * BOX_W + GROUP_GAP)
                for k in range(4):
                    out.append({"text": ch, "word": False, "x": x0 + LABEL_W + k * BOX_W, "y": y,
                                "w": BOX_W, "h": ROW_H, "id": f"tpl{page}.{r}.{g}.{k}"})
        else:
            for k in range(2):
                out.append({"text": content, "word": True,
                            "x": GRID_X + WORD_LABEL_W + 2 + k * (WORD_BOX_W + 4), "y": y,
                            "w": WORD_BOX_W, "h": ROW_H, "id": f"tpl{page}.{r}.w.{k}"})
    return out


def label_spots(page):
    """Where the printed example goes for each row/group: (text, x, y) in mm."""
    out = []
    for r, (kind, content) in enumerate(PAGES[page - 1]):
        y = GRID_Y + r * ROW_H
        if kind == "chars":
            for g, ch in enumerate(content):
                out.append((ch, GRID_X + g * (LABEL_W + 4 * BOX_W + GROUP_GAP), y, LABEL_W))
        else:
            out.append((content, GRID_X, y, WORD_LABEL_W))
    return out


# ---------- making the sheet ----------

def draw_page(page, dpi=300):
    k = dpi / 25.4
    img = Image.new("RGB", (round(PAGE_W * k), round(PAGE_H * k)), "white")
    d = ImageDraw.Draw(img)
    mm = lambda v: round(v * k)
    for cx, cy in MARKS:
        d.rectangle([mm(cx - MARK / 2), mm(cy - MARK / 2), mm(cx + MARK / 2), mm(cy + MARK / 2)], fill="black")
    for i in range(page):
        cx = PAGE_W / 2 + (i - (page - 1) / 2) * ID_STEP
        d.rectangle([mm(cx - ID_SIZE / 2), mm(ID_Y - ID_SIZE / 2), mm(cx + ID_SIZE / 2), mm(ID_Y + ID_SIZE / 2)], fill="black")
    small = ImageFont.truetype("arial.ttf", mm(3.2))
    title = ImageFont.truetype("arialbd.ttf", mm(4.2))
    d.text((mm(GRID_X), mm(20)), f"Handwriting practice - page {page} of {len(PAGES)}", font=title, fill="black")
    d.text((mm(GRID_X), mm(26)),
           "Write the character on the left once in each box, sitting on the blue line. "
           "Dark pencil or black pen. Don't touch the box edges.", font=small, fill=(60, 60, 60))
    blue, grey = (140, 185, 240), (175, 175, 175)
    for b in boxes(page):
        x0, y0, x1, y1 = mm(b["x"]), mm(b["y"]), mm(b["x"] + b["w"]), mm(b["y"] + b["h"])
        d.rectangle([x0, y0, x1, y1], outline=grey, width=2)
        d.line([x0 + 6, mm(b["y"] + BASELINE), x1 - 6, mm(b["y"] + BASELINE)], fill=blue, width=3)
        for xx in range(x0 + 6, x1 - 6, 24):                # dashed x-height line
            d.line([xx, mm(b["y"] + XLINE), min(xx + 12, x1 - 6), mm(b["y"] + XLINE)], fill=blue, width=2)
    for text, x, y, w in label_spots(page):
        f = ImageFont.truetype("arial.ttf", mm(7 if len(text) == 1 else 5.5))
        tw = d.textlength(text, font=f)
        d.text((mm(x + w / 2) - tw / 2, mm(y + BASELINE)), text, font=f, fill=(120, 120, 120), anchor="ls")
    return img


def make():
    pages = [draw_page(p) for p in range(1, len(PAGES) + 1)]
    pages[0].save(PDF, save_all=True, append_images=pages[1:], resolution=300)
    print(PDF)


# ---------- reading a filled-in photo ----------

PX = 10.0          # pixels per mm in the straightened page


def find_squares(grey):
    """Dark, filled, square blobs: (cx, cy, side) in image pixels."""
    norm = cv2.divide(grey, cv2.GaussianBlur(grey, (0, 0), 25), scale=255)
    dark = (norm < 110).astype(np.uint8) * 255
    n, _, stats, cents = cv2.connectedComponentsWithStats(dark, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if w < 8 or h < 8:
            continue
        if 0.6 < w / h < 1.6 and area > 0.7 * w * h:
            out.append((float(cents[i][0]), float(cents[i][1]), float(np.sqrt(area))))
    return out


def locate(bgr):
    """Find the page: returns (homography photo->sheet px, page number) or raises."""
    grey = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    sq = find_squares(grey)
    if len(sq) < 4:
        raise ValueError("couldn't find the four corner squares")
    sq.sort(key=lambda s: -s[2])
    big = sq[0][2]
    corners = [s for s in sq if s[2] > 0.7 * big][:4]
    if len(corners) < 4:
        raise ValueError("couldn't find the four corner squares")
    small = [s for s in sq if 0.25 * big < s[2] < 0.6 * big]
    c = np.mean([(x, y) for x, y, _ in corners], axis=0)
    ang = [np.arctan2(y - c[1], x - c[0]) for x, y, _ in corners]
    ring = [corners[i] for i in np.argsort(ang)]            # going round the page
    best = None
    for i in range(4):                                       # edge ring[i] -> ring[i+1] as the top
        a, b = ring[i], ring[(i + 1) % 4]
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        reach = np.hypot(a[0] - b[0], a[1] - b[1]) * 0.12
        ids = [s for s in small if np.hypot(s[0] - mid[0], s[1] - mid[1]) < reach]
        if ids and (best is None or len(ids) > best[1]):
            best = (i, len(ids))
    if best is None:
        raise ValueError("couldn't find the page-number squares")
    i, page = best
    tl, tr = ring[i], ring[(i + 1) % 4]
    br, bl = ring[(i + 2) % 4], ring[(i + 3) % 4]
    # the ring may run either way round; the page must read left-to-right across the top
    v_top = np.array([tr[0] - tl[0], tr[1] - tl[1]])
    v_down = np.array([bl[0] - tl[0], bl[1] - tl[1]])
    if v_top[0] * v_down[1] - v_top[1] * v_down[0] < 0:
        tl, tr, bl, br = tr, tl, br, bl
    src = np.float32([(p[0], p[1]) for p in (tl, tr, bl, br)])
    dst = np.float32([(x * PX, y * PX) for x, y in MARKS])
    if not 1 <= page <= len(PAGES):
        raise ValueError(f"page number {page} doesn't exist")
    return cv2.getPerspectiveTransform(src, dst), page


def read_photo(path):
    """Page number and filled boxes of one sheet photo: a list of (text, is_word, mask, baseline_px, xh_px, id)."""
    pil = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    bgr = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
    H, page = locate(bgr)
    flat = cv2.warpPerspective(bgr, H, (int(PAGE_W * PX), int(PAGE_H * PX)), borderValue=(255, 255, 255))
    mask = segment.ink_mask(flat)
    out = []
    for b in boxes(page):
        x0, y0 = int((b["x"] + INSET) * PX), int((b["y"] + INSET) * PX)
        x1, y1 = int((b["x"] + b["w"] - INSET) * PX), int((b["y"] + b["h"] - INSET) * PX)
        m = mask[y0:y1, x0:x1].copy()
        if m.sum() < 30:
            continue                                         # box left empty
        out.append((b["text"], b["word"], m, (BASELINE - INSET) * PX, (BASELINE - XLINE) * PX, b["id"]))
    return page, out


def photos():
    return sorted(p for p in PHOTOS.glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png"))


if __name__ == "__main__":
    make()

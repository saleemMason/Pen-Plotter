"""Build handwriting/library.js (single-line pen strokes) from the labeled photos.

    python handwriting/tool/build.py            build it
    python handwriting/tool/build.py --all      also keep every raw cut-out, to look at with view.py --all

What each word box says is in handwriting/labels/<sheet>.json as {"<box id>": "text"}. A box that isn't
listed is ignored. "~text" means use its letters only, never the whole word (misspelled or partial words).
Also in handwriting/labels/:
    keep.json     for each letter, the samples picked by eye ("_words": whole words picked by eye)
    rejects.json  samples never to use
"""
import json
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

import practice_sheet
import segment
from cut import (assign_letters, baseline_xheight, clean, cut_letters, letter_metrics, merge_pieces,
                 plausible, split_words)
from pen import mask_sample, sample
from shape import (drop_outliers, drop_stray_dots, g_from_o, heal_gaps, is_dot, j_from_i, line_up_letters,
                   line_up_words, swoop_tails, tighten, y_from_u)

ROOT = Path(__file__).resolve().parents[1]
LABELS = ROOT / "labels"
OUT = ROOT / "library.js"
ALL_CUTOUTS = ROOT / "work" / "all-cutouts.json"

MIN_SAMPLES = 3                  # with fewer, a letter not checked by eye is left to the font
ONE_STROKE = set("socvzlS")      # letters drawn in a single stroke
PENCIL = 0.1                     # how wide his pencil line is, in x-heights
PUNCT = ".,;:!?\"'()-"


def read_json(path, otherwise):
    return json.loads(path.read_text()) if path.exists() else otherwise


# ---------- one page ----------

class Page:
    """The ink of one labeled photo, in connected pieces."""

    def __init__(self, sheet):
        self.sheet = sheet
        info = read_json(LABELS / f"{sheet}.boxes.json", None)
        self.piece_h = info["piece_h"]
        self.boxes = {str(b["id"]): b for b in info["boxes"]}
        mask = segment.sheet_mask(sheet).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        n, self.lab, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        self.comps = {i: tuple(int(v) for v in stats[i][:4]) for i in range(1, n)}
        self.rows = None
        if segment.SHEETS.get(sheet, {}).get("lined"):
            self.rows = segment.rows_of(self.comps, segment.page_lines(sheet))

    def pieces_in(self, b):
        """Ids of the ink pieces that belong to word box `b`."""
        ph, out = self.piece_h, []
        for i, (x, y, w, h) in self.comps.items():
            if x < b["x"] - 3 or x + w > b["x"] + b["w"] + 3:
                continue
            if self.rows is not None:                   # lined paper: the pieces on this word's own line
                if self.rows.get(i) == b["row"]:
                    out.append(i)
                continue
            cx, cy = x + w / 2, y + h / 2
            if not (b["x"] <= cx <= b["x"] + b["w"] and b["y"] - 0.9 * ph <= cy <= b["y"] + b["h"] + 0.2 * ph):
                continue
            # above the box only dots and apostrophes belong to this word
            if cy >= b["y"] or (h < 0.6 * ph and w < 0.6 * ph):
                out.append(i)
        return out

    def span(self, ids):
        """Left, right, top and bottom of some pieces together."""
        c = [self.comps[i] for i in ids]
        return min(x for x, *_ in c), max(x + w for x, _, w, _ in c), min(y for _, y, *_ in c), max(y + h for _, y, _, h in c)

    def words(self):
        """Every labeled word: (text, letters only?, ink groups left to right, its box, sample id)."""
        labels = read_json(LABELS / f"{self.sheet}.json", {})
        for bid, text in labels.items():
            if not text or bid not in self.boxes:
                continue
            b = self.boxes[bid]
            ids = self.pieces_in(b)
            if not ids:
                continue
            letters_only = text.startswith("~")
            texts = text.lstrip("~").split(" ")
            groups = merge_pieces([(self.comps[i][0], self.comps[i][0] + self.comps[i][2], i) for i in ids])
            for wi, (word, part) in enumerate(zip(texts, split_words(texts, groups) or [])):
                yield word, letters_only, part, b, f"{self.sheet}.{bid}.{wi}"


def read_sheet(sheet):
    """Cut one page into samples: ([(letter, sample)], [(word, sample)], letter gaps, word gaps)."""
    page = Page(sheet)
    lab, comps = page.lab, page.comps
    letters, words, letter_gaps, word_gaps = [], [], [], []

    found = []
    for item in page.words():
        ids = [i for g in item[2] for i in g[2]]
        _, _, y0, y1 = page.span(ids)
        found.append((item, ids, y0, y1, *baseline_xheight(np.isin(lab[y0:y1], ids))))
    long_xh = [xh for item, *_, xh in found if len(item[0]) >= 3]
    usual_xh = statistics.median(long_xh) if long_xh else page.piece_h * 0.6

    prev_right = {}
    for (text, letters_only, groups, b, sid), ids, y0, y1, row, xh in found:
        baseline = y0 + row
        if len(text) < 3 or not (0.6 * usual_xh < xh < 1.5 * usual_xh):
            xh = usual_xh

        # Best case: one ink group per letter, each the right size and place for its letter.
        pairs = assign_letters(text, groups)
        if pairs and not all(plausible(ch, *page.span(g[2])[2:], g[1] - g[0], baseline, xh) for ch, g in pairs):
            pairs = None
        if pairs:
            measured = letter_metrics(pairs, comps)
            if measured:
                baseline = measured[0]
                if len(text) >= 3:
                    xh = measured[1]
            for ci, (ch, g) in enumerate(pairs):
                s = sample(lab, comps, g[2], baseline, xh, f"{sid}.{ci}")
                if s:
                    letters.append((ch, s))
            letter_gaps += [(b2[0] - a[1]) / xh for (c1, a), (c2, b2) in zip(pairs, pairs[1:])
                            if c1.isalnum() and c2.isalnum()]
        else:
            # Letters touch: cut the word at its thinnest places, and use that only if it came out clean.
            x0, x1, *_ = page.span(ids)
            crop = np.isin(lab[y0:y1, x0:x1], ids)
            cuts = cut_letters(text, crop, xh) or []
            good = []
            for ci, (ch, (a, c)) in enumerate(zip(text, cuts)):
                part = np.zeros_like(crop)
                part[:, a:c] = crop[:, a:c]
                part = clean(part)
                rows = np.nonzero(part.any(axis=1))[0]
                if len(rows) and plausible(ch, rows[0], rows[-1] + 1, c - a, baseline - y0, xh):
                    good.append((ch, part, f"{sid}.{ci}"))
            if cuts and len(cuts) - len(good) <= 1:
                for ch, part, cid in good:
                    s = mask_sample(part, baseline - y0, xh, cid)
                    if s:
                        letters.append((ch, s))

        # The whole word, without any punctuation around it.
        key = text.strip(PUNCT)
        if letters_only or not any(c.isalpha() for c in key):
            continue
        if key != text:
            if not pairs:
                continue
            lead = len(text) - len(text.lstrip(PUNCT))
            ids = [i for _, g in pairs[lead: lead + len(key)] for i in g[2]]
        s = sample(lab, comps, ids, baseline, xh, f"{sid}.w")
        if s:
            words.append((key, s))
        line = round((b["y"] + b["h"]) / page.piece_h)
        left, right, *_ = page.span(ids)
        if line in prev_right and 0 < left - prev_right[line] < 4 * xh:
            word_gaps.append((left - prev_right[line]) / xh)
        prev_right[line] = right
    return letters, words, letter_gaps, word_gaps


# ---------- the library ----------

def practice_samples():
    """Samples from filled-in practice sheets: ({letter: [...]}, {word: [...]})."""
    letters, words = {}, {}
    for photo in practice_sheet.photos():
        try:
            page, items = practice_sheet.read_photo(photo)
        except ValueError as e:
            print(f"practice {photo.name}: skipped ({e})")
            continue
        for text, is_word, m, base, xh, sid in items:
            s = mask_sample(clean(m, 15), base, xh, sid)
            if s:
                (words if is_word else letters).setdefault(text, []).append(s)
        print(f"practice {photo.name}: page {page}, {len(items)} filled boxes")
    return letters, words


def choose_letters(letters, keep):
    """Letters checked by eye use exactly the samples listed in keep.json. For the rest, the odd ones
    out are dropped, and the whole letter if too few are left to trust."""
    out = {}
    for ch, smps in letters.items():
        if ch in keep:
            smps = [x for x in smps if x["id"] in set(keep[ch])]
        else:
            smps = drop_outliers(smps)
            if len(smps) < MIN_SAMPLES:
                continue
        if smps:
            out[ch] = smps
    return out


def make_tailed(letters, keep):
    """Most of his g, y and j are poor cut-outs: make them from his o, u and i with a real tail, and add
    the g's picked by eye. Once there are practice-sheet ones, those are used instead."""
    for ch, source, make in (("g", "o", g_from_o), ("y", "u", y_from_u), ("j", "i", j_from_i)):
        if any(x["id"].startswith("tpl") for x in letters.get(ch, [])):
            continue
        name = {"g": "g2", "y": "y2", "j": "j"}[ch]
        made = [make(x, f"syn-{name}-{x['id']}") for x in letters.get(source, [])]
        made = [x for x in made if x]
        if made:
            letters[ch] = made + (letters.get("g", []) if ch == "g" and keep.get("g") else [])


def finish(table, rejects, one_stroke=()):
    """Clean up every sample and leave out the rejected and the broken ones."""
    out = {}
    for key, smps in sorted(table.items()):
        for smp in smps:
            drop_stray_dots(key, smp)
            heal_gaps(smp)
            if any(c in "gjy" for c in key):
                swoop_tails(smp)
            tighten(smp)
        if key in one_stroke:       # one pen stroke; a sample still in pieces would plot with a split
            smps = [x for x in smps if sum(not is_dot(st) for st in x["s"]) == 1]
        smps = [x for x in smps if x["s"] and x["id"] not in rejects]
        if smps:
            out[key] = smps
    return out


def build(all_cutouts=False):
    sheets = sorted(p.stem for p in LABELS.glob("sheet*.json") if not p.stem.endswith(".boxes"))
    letters, words, letter_gaps, word_gaps = {}, {}, [], []
    with ProcessPoolExecutor(min(4, len(sheets) or 1)) as pool:       # pages don't depend on each other
        for ls, ws, lg, wg in pool.map(read_sheet, sheets):
            for table, found in ((letters, ls), (words, ws)):
                for key, s in found:
                    table.setdefault(key, []).append(s)
            letter_gaps += lg
            word_gaps += wg
    if all_cutouts:
        ALL_CUTOUTS.parent.mkdir(exist_ok=True)
        ALL_CUTOUTS.write_text(json.dumps({"letters": letters, "words": words}))

    keep = read_json(LABELS / "keep.json", {})
    rejects = set(read_json(LABELS / "rejects.json", []))
    letters = choose_letters(letters, keep)
    # Practice-sheet boxes hold exactly one known character or word: always use them.
    for table, extra in zip((letters, words), practice_samples()):
        for key, smps in extra.items():
            table.setdefault(key, []).extend(smps)
    line_up_letters(letters)
    make_tailed(letters, keep)
    line_up_words(words, set(keep.get("_words", [])))

    lib = {
        "version": 1,
        "letters": finish(letters, rejects, ONE_STROKE),
        "words": finish(words, rejects),
        "spacing": {
            # gaps were measured between ink edges, but samples are pen centre lines: add a pencil width
            "letter": round(statistics.median(letter_gaps) + PENCIL, 3) if letter_gaps else 0.3,
            "word": round(statistics.median(word_gaps), 3) if word_gaps else 1.0,
        },
    }
    OUT.write_text(f"window.HAND_LIBRARY={json.dumps(lib, separators=(',', ':'))};\n", newline="\n")
    for name in ("letters", "words"):
        print(f"{name}: {sum(map(len, lib[name].values()))} samples of {len(lib[name])}")
    return lib


def read_library():
    return json.loads(OUT.read_text().split("=", 1)[1].rstrip(";\n"))


if __name__ == "__main__":
    build(all_cutouts="--all" in sys.argv)

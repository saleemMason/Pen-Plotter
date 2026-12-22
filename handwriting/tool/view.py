"""Draw samples with their numbers, to check them by eye -> handwriting/work/view.png

    python handwriting/tool/view.py             a few of everything
    python handwriting/tool/view.py e r the     every sample of these letters or words, and their ids
    python handwriting/tool/view.py --all e r   the same from every raw cut-out (run build.py --all first)
"""
import json
import sys

import cv2
import numpy as np

import build
from shape import is_dot

XH, ROW, LEFT, WIDTH = 30, 100, 110, 1500


def draw(img, smp, x, base):
    for st in smp["s"]:
        pts = np.array([[x + a * XH, base - b * XH] for a, b in st], np.int32)
        if is_dot(st):
            cv2.circle(img, tuple(int(v) for v in pts[0]), 2, 0, -1)
        else:
            cv2.polylines(img, [pts], False, 0, 2, cv2.LINE_AA)


def main(args):
    everything = "--all" in args
    names = [a for a in args if a != "--all"]
    lib = json.loads(build.ALL_CUTOUTS.read_text()) if everything else build.read_library()
    table = {**lib["words"], **lib["letters"]}
    rows = []
    for name in names or [*lib["letters"], *lib["words"]]:
        smps = table.get(name, [])
        line, x = [], LEFT
        for i, s in enumerate(smps):
            step = max(s["w"] * XH, 8) + 26
            if x + step > WIDTH and line:
                rows.append((name, line))
                line, x = [], LEFT
                if not names:                    # the overview shows one row of each
                    break
            line.append((i, s, x))
            x += step
        if line:
            rows.append((name, line))
        if names:
            print(name, " ".join(f"{i}:{s['id']}" for i, s in enumerate(smps)))
    img = np.full((ROW * len(rows) + 20, WIDTH), 255, np.uint8)
    for r, (name, line) in enumerate(rows):
        base = 70 + r * ROW
        cv2.putText(img, name, (5, base), cv2.FONT_HERSHEY_SIMPLEX, 0.6, 100, 1)
        cv2.line(img, (LEFT - 5, base), (WIDTH, base), 225, 1)
        for i, s, x in line:
            cv2.putText(img, str(i), (int(x), base + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.4, 130, 1)
            draw(img, s, x, base)
    out = build.ALL_CUTOUTS.parent / "view.png"
    out.parent.mkdir(exist_ok=True)
    cv2.imwrite(str(out), img)
    print(out)


if __name__ == "__main__":
    main(sys.argv[1:])

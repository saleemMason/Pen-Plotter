// Pen strokes on the sheet (mm, y down from the top) and the G-code that draws them.
(function (root) {
    const PAPER_W = 210, PAPER_H = 297;
    const DRAW_FEED = 2000, TRAVEL_FEED = 6000;

    // Always draw the nearest stroke next, from whichever end is closer, to keep pen travel short.
    function orderStrokes(strokes, pos) {
        const left = strokes.slice(), out = [];
        while (left.length) {
            let best = null;
            left.forEach((s, i) => {
                for (const rev of [false, true]) {
                    const a = rev ? s[s.length - 1] : s[0];
                    const d = Math.hypot(a[0] - pos[0], a[1] - pos[1]);
                    if (!best || d < best.d) best = { d, i, rev };
                }
            });
            let s = left.splice(best.i, 1)[0];
            if (best.rev) s = s.slice().reverse();
            out.push(s);
            pos = s[s.length - 1];
        }
        return { out, pos };
    }

    // From a box's own mm (0,0 = its top-left) to the sheet, turned about the box's middle.
    function placeOnSheet(strokes, box) {
        const th = box.rot * Math.PI / 180, cos = Math.cos(th), sin = Math.sin(th);
        const cx = box.w / 2, cy = box.h / 2;
        return strokes.map(s => s.map(([x, y]) => {
            const dx = x - cx, dy = y - cy;
            return [box.x + cx + dx * cos - dy * sin, box.y + cy + dx * sin + dy * cos];
        }));
    }

    // Does any stroke leave a w x h area by more than `slack` mm?
    const runsOutside = (strokes, w, h, slack = 0) =>
        strokes.some(s => s.some(([x, y]) => x < -slack || y < -slack || x > w + slack || y > h + slack));

    // set: { paperX, paperY, bedX, bedY, penUp, penDown }
    function buildGcode(strokes, set) {
        const { paperX: px, paperY: py, bedX, bedY, penUp, penDown } = set;
        const at = (x, y, feed) => `X${x.toFixed(2)} Y${y.toFixed(2)} F${feed}`;
        const lines = ["G21 ; mm", "G90 ; absolute", "G28 ; set origin: pen must be on the paper's top-left corner", penUp];
        let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
        for (const s of strokes) {
            const pts = s.map(([x, y]) => [px + x, py + (PAPER_H - y)]);
            for (const [x, y] of pts) {
                minX = Math.min(minX, x); maxX = Math.max(maxX, x);
                minY = Math.min(minY, y); maxY = Math.max(maxY, y);
            }
            lines.push(`G0 ${at(...pts[0], TRAVEL_FEED)}`, penDown);
            for (const p of pts.slice(1)) lines.push(`G1 ${at(...p, DRAW_FEED)}`);
            lines.push(penUp);
        }
        // Back to the paper's top-left corner, where the next job starts.
        lines.push(`G0 ${at(px, py + PAPER_H, TRAVEL_FEED)}`, "M84 ; motors off");

        const warnings = [];
        if (minX < 0 || minY < 0 || maxX > bedX || maxY > bedY)
            warnings.push(`Some of the writing is outside your machine's range (X 0-${bedX}, Y 0-${bedY}).\n` +
                `It spans X ${minX.toFixed(0)} to ${maxX.toFixed(0)} and Y ${minY.toFixed(0)} to ${maxY.toFixed(0)}.`);
        if (runsOutside(strokes, PAPER_W, PAPER_H))
            warnings.push("Some of the writing goes off the edge of the paper; the pen would draw on the bed.");
        return { text: lines.join("\n") + "\n", warning: warnings.join("\n") };
    }

    const api = { PAPER_W, PAPER_H, orderStrokes, placeOnSheet, runsOutside, buildGcode };
    root.Plot = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);

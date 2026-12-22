// Characters the handwriting doesn't have yet: traced from the font file into single pen lines,
// or, for marks the font lacks too, drawn from a few plain strokes.
(function (root) {
    const RENDER_PX = 300;
    const MIN_STROKE_MM = 0.4;
    const SIMPLIFY_MM = 0.15;

    let family = "MyHand";
    let state = "loading";          // "loading", "ready" or "failed"
    let glyphCache = {}, pieceCache = {};

    const gcv = document.createElement("canvas");
    const gctx = gcv.getContext("2d", { willReadFrequently: true });

    // Load a font by its CSS name and draw with it from now on.
    async function use(name) {
        let faces = [];
        try { faces = await document.fonts.load(`16px "${name}"`); } catch (err) {}
        const ok = faces.length > 0 && faces[0].status === "loaded";
        if (ok) family = name;
        if (ok || state === "loading") state = ok ? "ready" : "failed";
        glyphCache = {};
        pieceCache = {};
        return ok;
    }

    function thin(img, w, h) {
        let changed = true;
        while (changed) {
            changed = false;
            for (let step = 0; step < 2; step++) {
                const del = [];
                for (let y = 1; y < h - 1; y++) {
                    for (let x = 1; x < w - 1; x++) {
                        const i = y * w + x;
                        if(!img[i]) continue;
                        const p2 = img[i - w], p3 = img[i - w + 1], p4 = img[i + 1], p5 = img[i + w + 1], p6 = img[i + w], p7 = img[i + w - 1], p8 = img[i - 1], p9 = img[i - w - 1];
                        const B = p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9;
                        if (B < 2 || B > 6) continue;
                        const A = (!p2 && p3) + (!p3 && p4) + (!p4 && p5) + (!p5 && p6) + (!p6 && p7) + (!p7 && p8) + (!p8 && p9) + (!p9 && p2);
                        if (A !== 1) continue;
                        if (step === 0) { if (p2 * p4 * p6 || p4 * p6 * p8) continue; }
                        else { if (p2 * p4 * p8 || p2 * p6 * p8) continue; }
                        del.push(i);
                    }
                }
                for (const i of del) img[i] = 0;
                if (del.length) changed = true;
            }
        }
    }

    function tracePaths(img, w, h) {
        const nb = [[-1,0],[1,0],[0,-1],[0,1],[-1,-1],[-1,1],[1,-1],[1,1]];
        const degree = (x, y) => nb.filter(([dx, dy]) => img[(y + dy) * w + x + dx]).length;
        const deg0 = new Uint8Array(w * h);
        for (let y = 1; y < h - 1; y++)
            for (let x = 1; x < w - 1; x++)
                if (img[y * w + x]) deg0[y * w + x] = degree(x, y);
        const seen = new Uint8Array(w * h);
        const starts = [];
        for (let y = 1; y < h - 1; y++)
            for (let x = 1; x < w - 1; x++)
                if (img[y * w + x]) starts.push({x, y, d: deg0[y * w + x]});
        starts.sort((a, b) => a.d - b.d);
        const paths = [];
        for (const s of starts) {
            if (seen[s.y * w + s.x]) continue;
            const pts = [];
            let x = s.x, y = s.y, pdx = 0, pdy = 0;
            for (;;) {
                seen[y * w + x] = 1;
                pts.push([x, y]);
                let best = null, bestScore = -9;
                for (const [dx, dy] of nb) {
                    const nx = x + dx, ny = y + dy;
                    if (!img[ny * w + nx] || seen[ny * w + nx]) continue;
                    const score = (dx * pdx + dy * pdy) / Math.hypot(dx, dy) - (dx && dy ? 0.01 : 0);
                    if (score > bestScore) { bestScore = score; best = [dx, dy]; }
                }
                if (!best) break;
                pdx = best[0]; pdy = best[1]; x += pdx; y += pdy;
            }
            if (pts.length) {
                const end = pts[pts.length - 1];
                const touching = deg0[s.y * w + s.x] > 2 || deg0[end[1] * w + end[0]] > 2;
                paths.push({ pts, touching });
            }
        }
        return paths;
    }

    function simplify(pts, tol) {
        if (pts.length < 3) return pts;
        const keep = new Uint8Array(pts.length);
        keep[0] = keep[pts.length - 1] = 1;
        const stack = [[0, pts.length - 1]];
        while (stack.length) {
            const [a, b] = stack.pop();
            const [ax, ay] = pts[a], [bx, by] = pts[b];
            const dx = bx - ax, dy = by - ay, len = Math.hypot(dx, dy) || 1e-9;
            let dmax = 0, idx = -1;
            for (let i = a + 1; i < b; i++) {
                const d = Math.abs(dy * (pts[i][0] - ax) - dx * (pts[i][1] - ay)) / len;
                if (d > dmax) { dmax = d; idx = i; }
            }
            if (dmax > tol) { keep[idx] = 1; stack.push([a, idx], [idx, b]); }
        }
        return pts.filter((_, i) => keep[i]);
    }

    // A character your font lacks is drawn by the fallback font instead, so it
    // measures exactly like the fallback on its own. Check two fallbacks.
    function hasGlyph(ch) {
        const width = font => {
            gctx.font = `${RENDER_PX}px ${font}`;
            return gctx.measureText(ch).width;
        };
        const same = fb => Math.abs(width(`"${family}", ${fb}`) - width(fb)) < 0.01;
        return !(same("monospace") && same("serif"));
    }

    function getGlyph(ch) {
        if (glyphCache[ch]) return glyphCache[ch];
        const g = { ok: false, paths: [] };
        glyphCache[ch] = g;
        if (state !== "ready" || !hasGlyph(ch)) return g;

        const font = `${RENDER_PX}px "${family}", serif`;
        gctx.font = font;
        const m = gctx.measureText(ch);
        const asc = Math.ceil(m.fontBoundingBoxAscent || RENDER_PX * 0.8);
        const desc = Math.ceil(m.fontBoundingBoxDescent || RENDER_PX * 0.2);
        const pad = 2;
        const W = Math.max(1, Math.ceil(m.width) + 2 * pad);
        const H = Math.max(1, asc + desc + 2 * pad);
        gcv.width = W; gcv.height = H;
        gctx.font = font;
        gctx.fillStyle = "#000";
        gctx.textBaseline = "alphabetic";
        gctx.fillText(ch, pad, pad + asc);
        const data = gctx.getImageData(0, 0, W, H).data;
        let x0 = W, y0 = H, x1 = -1, y1 = -1;
        for (let y = 0; y < H; y++)
            for (let x = 0; x < W; x++)
                if (data[(y * W + x) * 4 + 3] > 127) {
                    if (x < x0) x0 = x; if (x > x1) x1 = x;
                    if (y < y0) y0 = y; if (y > y1) y1 = y;
                }
        if (x1 < 0) return g;

        const w = x1 - x0 + 3, h = y1 - y0 + 3;
        const img = new Uint8Array(w * h);
        for (let y = y0; y <= y1; y++)
            for (let x = x0; x <= x1; x++)
                if (data[(y * W + x) * 4 + 3] > 127) img[(y - y0 + 1) * w + (x - x0 + 1)] = 1;
        thin(img, w, h);

        g.paths = tracePaths(img, w, h).map(p => ({
            touching: p.touching,
            pts: p.pts.map(([x, y]) => [x + x0 - 1 - pad, (pad + asc) - (y + y0 - 1)])
        }));
        g.ok = true;
        return g;
    }

    function glyphStrokes(g, ox, oy, sc) {
        const out = [];
        for (const p of g.paths) {
            let pts = p.pts.map(([x, y]) => [ox + x * sc, oy - y * sc]);
            let len = 0;
            for (let i = 1; i < pts.length; i++)
                len += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
            if (len < MIN_STROKE_MM) {
                if (p.touching) continue;
                const cx = pts.reduce((s, q) => s + q[0], 0) / pts.length;
                const cy = pts.reduce((s, q) => s + q[1], 0) / pts.length;
                pts = [[cx, cy], [cx, cy]];
            } else {
                pts = simplify(pts, SIMPLIFY_MM);
            }
            out.push(pts);
        }
        return out;
    }

    // Height of the font's "x" in mm at letter size `size`; the handwriting is scaled to match.
    function xHeight(size) {
        let top = 0;
        for (const p of getGlyph("x").paths) for (const [, y] of p.pts) top = Math.max(top, y);
        return top > 0 ? top * size / RENDER_PX : size * 0.45;
    }

    // Where the first line of writing sits below the top of a box, in mm.
    function firstLine(size, lineHeight) {
        gctx.font = `${RENDER_PX}px "${family}"`;
        const m = gctx.measureText("x"), k = size / RENDER_PX;
        const asc = (m.fontBoundingBoxAscent || RENDER_PX * 0.8) * k;
        const desc = (m.fontBoundingBoxDescent || RENDER_PX * 0.2) * k;
        return (lineHeight - asc - desc) / 2 + asc;
    }

    // Marks most handwriting fonts leave out. Units: x-height = 1, line at 0, y up.
    const arc = (cx, cy, rx, ry, from, to, n = 10) => Array.from({ length: n + 1 }, (_, i) => {
        const a = (from + (to - from) * i / n) * Math.PI / 180;
        return [cx + rx * Math.cos(a), cy + ry * Math.sin(a)];
    });
    const MARKS = {
        "-": [[[0, 0.5], [0.5, 0.52]]],
        "+": [[[0, 0.6], [0.7, 0.6]], [[0.35, 0.95], [0.35, 0.25]]],
        "=": [[[0, 0.75], [0.7, 0.75]], [[0, 0.42], [0.7, 0.42]]],
        "/": [[[0, -0.1], [0.6, 1.5]]],
        "<": [[[0.6, 1], [0, 0.6], [0.6, 0.2]]],
        ">": [[[0, 1], [0.6, 0.6], [0, 0.2]]],
        "(": [arc(0.45, 0.65, 0.4, 1, 125, 235)],
        ")": [arc(0, 0.65, 0.4, 1, 55, -55)],
        "[": [[[0.3, 1.5], [0, 1.5], [0, -0.2], [0.3, -0.2]]],
        "]": [[[0, 1.5], [0.3, 1.5], [0.3, -0.2], [0, -0.2]]],
        "_": [[[0, -0.1], [0.9, -0.1]]],
        "*": [[[0.25, 1.5], [0.25, 0.9]], [[0, 1.35], [0.5, 1.05]], [[0, 1.05], [0.5, 1.35]]],
        "#": [[[0.3, 1.4], [0.15, 0]], [[0.7, 1.4], [0.55, 0]], [[0, 0.95], [0.9, 0.95]], [[0, 0.45], [0.85, 0.45]]],
        "%": [arc(0.2, 1.15, 0.2, 0.27, 90, 450), [[0.9, 1.45], [0.15, 0]], arc(0.85, 0.28, 0.2, 0.27, 90, 450)],
        "$": [[...arc(0.4, 1.02, 0.36, 0.33, 40, 270), ...arc(0.4, 0.36, 0.36, 0.33, 90, -140)], [[0.4, 1.6], [0.4, -0.2]]],
        "&": [[[0.95, 0], [0.3, 0.95], ...arc(0.45, 1.18, 0.2, 0.25, 200, -30, 8), [0.2, 0.65],
            ...arc(0.38, 0.32, 0.34, 0.32, 140, 300, 8), [0.95, 0.55]]],
        "@": [[...arc(0.62, 0.62, 0.2, 0.25, 40, 330), [0.84, 0.86], ...arc(1, 0.55, 0.16, 0.2, 180, 330, 5),
            ...arc(0.65, 0.65, 0.62, 0.72, 10, 310, 16)]]
    };

    const isTap = s => s.length === 2 && s[0][0] === s[1][0] && s[0][1] === s[1][1];

    function trace(ch, size) {
        const g = getGlyph(ch);
        if (!g.ok) return MARKS[ch] || null;
        const xh = xHeight(size);
        // Pen taps from the font outline are noise, except on i, j and punctuation.
        const keepTaps = "ij.,:;!?".includes(ch);
        const st = glyphStrokes(g, 0, 0, size / RENDER_PX)
            .filter(s => keepTaps || !isTap(s))
            .map(s => s.map(([x, y]) => [x / xh, -y / xh]));
        // Capitals, numbers, ! and ? stand as tall as his own capitals.
        if (/[A-Z0-9!?]/.test(ch)) {
            const tallest = Math.max(0, ...st.flat().map(p => p[1]));
            const grow = Math.min(2, Math.max(1, 1.5 / (tallest || 1.5)));
            for (const s of st) for (const p of s) { p[0] *= grow; p[1] *= grow; }
        }
        return st;
    }

    // One character as a library-style sample {w, s} at letter size `size` (mm), or null if there's no way to draw it.
    function piece(ch, size) {
        const key = ch + size;
        if (key in pieceCache) return pieceCache[key];
        const st = trace(ch, size);
        if (!st || !st.length) return pieceCache[key] = null;
        const xs = st.flat().map(p => p[0]), left = Math.min(...xs);
        return pieceCache[key] = {
            w: Math.max(Math.max(...xs) - left, 0.2),
            s: st.map(s => s.map(([x, y]) => [x - left, y]))
        };
    }

    root.Font = { use, piece, xHeight, firstLine, get state() { return state; } };
})(window);

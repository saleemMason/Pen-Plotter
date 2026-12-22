// Lays out text with samples from handwriting/library.js.
// Units are the writer's x-height. Output y points DOWN from the first line's
// baseline, so the page can map it straight onto the sheet.
(function (root) {
    const PUNCT = ".,;:!?\"'()-";

    // Small seeded random generator: same seed, same handwriting.
    function mulberry32(seed) {
        let a = seed >>> 0;
        return function () {
            a = (a + 0x6D2B79F5) >>> 0;
            let t = a;
            t = Math.imul(t ^ (t >>> 15), t | 1);
            t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
            return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
        };
    }

    // Random sample, never the one used last time for the same key.
    function pick(list, key, rng, last) {
        let i = Math.floor(rng() * list.length);
        if (list.length > 1 && last[key] === i) i = (i + 1 + Math.floor(rng() * (list.length - 1))) % list.length;
        last[key] = i;
        return list[i];
    }

    // Pasted text often has curly quotes and long dashes; write them the way a pencil would.
    function plainText(text) {
        return String(text).replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"')
            .replace(/[\u2013\u2014]/g, "-").replace(/\u2026/g, "...").replace(/\r\n?/g, "\n");
    }

    function splitPunct(token) {
        let a = 0, b = token.length;
        while (a < b && PUNCT.includes(token[a])) a++;
        while (b > a && PUNCT.includes(token[b - 1])) b--;
        return [token.slice(0, a), token.slice(a, b), token.slice(b)];
    }

    // How much each natural touch varies: turn (radians, each way), slant (lean per word),
    // tilt (line rises or falls, per x-height of width), wave (baseline wander, in x-heights).
    const TOUCH = { turn: 3 * Math.PI / 180, slant: 0.06, tilt: 0.006, wave: 0.05 };

    // text: string; lib: the library; opts: { rng, lineWidth, lineHeight, fallback(ch) -> {w, s} | null }
    // Returns { glyphs: [[stroke, ...], ...], skipped: Set }.
    function layoutText(text, lib, opts) {
        const { rng, lineWidth, lineHeight, fallback } = opts;
        const sp = lib.spacing || { letter: 0.15, word: 1.0 };
        const last = {};
        const skipped = new Set();
        const jitter = amount => (rng() * 2 - 1) * amount;

        // One printable piece: a whole-word sample, a letter sample or a font glyph,
        // a touch bigger or smaller, higher or lower, and turned a little.
        const piece = (smp) => ({ w: smp.w, s: smp.s, scale: 1 + jitter(0.03), dy: jitter(0.02), turn: jitter(TOUCH.turn) });

        // Each line wanders a little: a slight tilt plus a gentle wave, like writing without a ruler.
        let lineFx;
        const newLine = () => {
            lineFx = { tilt: jitter(TOUCH.tilt), amp: TOUCH.wave * (0.5 + rng()), freq: 0.25 + rng() * 0.2, phase: rng() * 6.283 };
        };
        const drift = x => x * lineFx.tilt + lineFx.amp * Math.sin(x * lineFx.freq + lineFx.phase);
        newLine();

        const letterPieces = str => {
            const out = [];
            for (const ch of str) {
                const list = lib.letters[ch];
                const smp = list && list.length ? pick(list, "l" + ch, rng, last) : fallback(ch);
                if (!smp) { skipped.add(ch); continue; }
                out.push(piece(smp));
            }
            return out;
        };

        const wordPieces = token => {
            const [lead, core, trail] = splitPunct(token);
            const list = core && lib.words[core];
            const mid = list && list.length ? [piece(pick(list, "w" + core, rng, last))] : letterPieces(core);
            return [...letterPieces(lead), ...mid, ...letterPieces(trail)];
        };

        const glyphs = [];
        let line = 0;
        for (const para of plainText(text).split("\n")) {
            let x = 0;
            for (const token of para.split(/\s+/)) {
                if (!token) continue;
                const pieces = wordPieces(token);
                if (!pieces.length) continue;
                const gaps = pieces.map((_, i) => i ? sp.letter * (1 + jitter(0.15)) : 0);
                const w = pieces.reduce((s, p, i) => s + p.w * p.scale + gaps[i], 0);
                const space = x > 0 ? sp.word * (1 + jitter(0.15)) : 0;
                if (x > 0 && x + space + w > lineWidth) { line++; x = 0; newLine(); }
                else x += space;
                const base = line * lineHeight;
                const slant = jitter(TOUCH.slant);              // each word leans its own way, slightly
                pieces.forEach((p, i) => {
                    x += gaps[i];
                    const cx = p.w * p.scale / 2, c = Math.cos(p.turn), s = Math.sin(p.turn);
                    const lift = p.dy + drift(x + cx);
                    glyphs.push(p.s.map(st => st.map(([px, py]) => {
                        const dx = px * p.scale - cx, y0 = py * p.scale;
                        const rx = cx + dx * c - y0 * s, ry = dx * s + y0 * c;   // turned about its baseline middle
                        return [x + rx + ry * slant, base - (ry + lift)];
                    })));
                    x += p.w * p.scale;
                });
            }
            line++;
            newLine();
        }
        return { glyphs, skipped };
    }

    const api = { layoutText, mulberry32, plainText, splitPunct, pick };
    root.HandLayout = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);

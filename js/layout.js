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

    // Split off the punctuation around a word. Takes a string, or a list with a way to read each item.
    function splitPunct(word, char = c => c) {
        let a = 0, b = word.length;
        while (a < b && PUNCT.includes(char(word[a]))) a++;
        while (b > a && PUNCT.includes(char(word[b - 1]))) b--;
        return [word.slice(0, a), word.slice(a, b), word.slice(b)];
    }

    // The text as lines of words. Each word is { lead, core, trail }, with the punctuation in lead and
    // trail, and each character is { ch, at, end }: what to write, and where it is in the text.
    function readText(text) {
        const lines = [[]];
        let word = null;
        for (let at = 0, end; at < text.length; at = end) {
            const raw = String.fromCodePoint(text.codePointAt(at));
            end = at + raw.length;
            if (raw === "\r" && text[end] === "\n") continue;
            for (const ch of plainText(raw)) {
                if (/\s/.test(ch)) {
                    word = null;
                    if (ch === "\n") lines.push([]);
                } else {
                    if (!word) lines[lines.length - 1].push(word = []);
                    word.push({ ch, at, end });
                }
            }
        }
        return lines.map(words => words.map(chars => {
            const [lead, core, trail] = splitPunct(chars, c => c.ch);
            return { lead, core, trail };
        }));
    }

    const spell = chars => chars.map(c => c.ch).join("");
    const samples = (map, key) => Object.hasOwn(map, key) ? map[key] : [];

    // How much each natural touch varies: turn (radians, each way), slant (lean per word),
    // tilt (line rises or falls, per x-height of width), wave (baseline wander, in x-heights).
    const TOUCH = { turn: 3 * Math.PI / 180, slant: 0.06, tilt: 0.006, wave: 0.05 };
    const WORD = 1, SPELLED = 2, LINE = 3;
    const LETTERS = "letters";      // chosen for a word: build it from single letters

    // text: string; lib: the library
    // opts: { seed, lineWidth, lineHeight, fallback(ch) -> {w, s} | null, picks }
    // picks: copies chosen by hand, { place in the text: sample id }. A word's goes on its first letter.
    // Returns { glyphs: [{ at, end, id, strokes }, ...], skipped: Set }.
    function layoutText(text, lib, opts) {
        const { seed, lineWidth, lineHeight, fallback, picks = {} } = opts;
        const sp = lib.spacing || { letter: 0.15, word: 1.0 };
        const last = {};
        const skipped = new Set();

        // Every word and line has random numbers of its own, so changing one leaves the rest alone.
        const stream = (kind, n) => mulberry32(seed + Math.imul(n + 1, 0x9E3779B1) + Math.imul(kind, 0x85EBCA6B));
        const jitter = (rng, amount) => (rng() * 2 - 1) * amount;
        const chosen = (list, at) => at in picks ? list.find(s => s.id === picks[at]) : undefined;

        // One printable piece: a whole-word sample, a letter sample or a font glyph,
        // a touch bigger or smaller, higher or lower, and turned a little.
        const piece = (rng, smp, at, end) => ({
            at, end, id: smp.id, w: smp.w, s: smp.s,
            scale: 1 + jitter(rng, 0.03), dy: jitter(rng, 0.02), turn: jitter(rng, TOUCH.turn)
        });

        // Each line wanders a little: a slight tilt plus a gentle wave, like writing without a ruler.
        const lineDrift = n => {
            const rng = stream(LINE, n);
            const tilt = jitter(rng, TOUCH.tilt), amp = TOUCH.wave * (0.5 + rng()), freq = 0.25 + rng() * 0.2, phase = rng() * 6.283;
            return x => x * tilt + amp * Math.sin(x * freq + phase);
        };

        const letterPieces = (chars, rng, last) => {
            const out = [];
            for (const { ch, at, end } of chars) {
                const list = samples(lib.letters, ch);
                const smp = list.length ? pick(list, "l" + ch, rng, last) : fallback(ch);
                if (!smp) { skipped.add(ch); continue; }
                out.push(piece(rng, chosen(list, at) || smp, at, end));
            }
            return out;
        };

        const corePieces = (core, n, rng) => {
            const word = spell(core), list = samples(lib.words, word);
            if (!list.length) return letterPieces(core, rng, last);
            // Pick a copy even if it isn't used, so that the words after this one stay the same.
            const smp = pick(list, "w" + word, rng, last), asked = chosen(list, core[0].at);
            const whole = piece(rng, asked || smp, core[0].at, core[core.length - 1].end);
            const spelledOut = !asked && core.some(c => picks[c.at] === LETTERS || chosen(samples(lib.letters, c.ch), c.at));
            return spelledOut ? letterPieces(core, stream(SPELLED, n), {}) : [whole];
        };

        const glyphs = [];
        let line = 0, n = 0;
        for (const words of readText(text)) {
            let x = 0, drift = lineDrift(line);
            for (const { lead, core, trail } of words) {
                const rng = stream(WORD, n);
                const slant = jitter(rng, TOUCH.slant);         // each word leans its own way, slightly
                const gap = sp.word * (1 + jitter(rng, 0.15));
                const pieces = [...letterPieces(lead, rng, last), ...corePieces(core, n, rng), ...letterPieces(trail, rng, last)];
                n++;
                if (!pieces.length) continue;
                const gaps = pieces.map((_, i) => i ? sp.letter * (1 + jitter(rng, 0.15)) : 0);
                const w = pieces.reduce((s, p, i) => s + p.w * p.scale + gaps[i], 0);
                const space = x > 0 ? gap : 0;
                if (x > 0 && x + space + w > lineWidth) { x = 0; drift = lineDrift(++line); }
                else x += space;
                const base = line * lineHeight;
                pieces.forEach((p, i) => {
                    x += gaps[i];
                    const cx = p.w * p.scale / 2, c = Math.cos(p.turn), s = Math.sin(p.turn);
                    const lift = p.dy + drift(x + cx), left = x;
                    const strokes = p.s.map(st => st.map(([px, py]) => {
                        const dx = px * p.scale - cx, y0 = py * p.scale;
                        const rx = cx + dx * c - y0 * s, ry = dx * s + y0 * c;   // turned about its baseline middle
                        return [left + rx + ry * slant, base - (ry + lift)];
                    }));
                    glyphs.push({ at: p.at, end: p.end, id: p.id, strokes });
                    x += p.w * p.scale;
                });
            }
            line++;
        }
        return { glyphs, skipped };
    }

    const api = { LETTERS, layoutText, mulberry32, pick, plainText, readText, samples, spell, splitPunct };
    root.HandLayout = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);

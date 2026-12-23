// Choosing copies by hand: what the highlighted part of the text could be swapped for, and going
// through it one copy at a time. A choice is kept in a box's `picks`, as { place in the text: sample id }.
(function (root) {
    const { LETTERS, readText, samples, spell } = root.HandLayout || require("./layout.js");

    // The pieces between two places in the text that can be swapped: a whole word if all of it is
    // highlighted and there are whole copies of it, otherwise each letter.
    // options: the sample ids to go through; none for characters that come from the font.
    function units(text, lib, from, to) {
        const out = [];
        for (const { lead, core, trail } of readText(text).flat()) {
            const inside = c => c.at < to && c.end > from;
            const copies = samples(lib.words, spell(core)).map(s => s.id);
            const letter = c => ({
                at: c.at, end: c.end, text: c.ch,
                options: samples(lib.letters, c.ch).map(s => s.id),
                word: core.includes(c) && copies.length ? { at: core[0].at, copies } : null
            });
            out.push(...lead.filter(inside).map(letter));
            if (copies.length && core.every(inside))
                out.push({ at: core[0].at, end: core[core.length - 1].end, text: spell(core), options: [...copies, LETTERS], whole: true });
            else out.push(...core.filter(inside).map(letter));
            out.push(...trail.filter(inside).map(letter));
        }
        return out;
    }

    // Which option is on the sheet now. -1 for a letter that is part of a whole-word copy.
    function current(unit, glyphs) {
        const g = glyphs.find(g => g.at === unit.at && g.end === unit.end);
        const i = g ? unit.options.indexOf(g.id) : -1;
        return i < 0 && unit.whole ? unit.options.indexOf(LETTERS) : i;
    }

    // Is there another copy to go to?
    const canStep = (unit, glyphs) => unit.options.length > (current(unit, glyphs) < 0 ? 0 : 1);

    // Move every unit on to its next copy (dir 1) or back to the one before (dir -1).
    function step(picks, units, glyphs, dir) {
        const next = { ...picks };
        for (const u of units) {
            if (!canStep(u, glyphs)) continue;
            const n = u.options.length, i = current(u, glyphs);
            // A letter can't change while its word is a whole copy chosen by hand.
            if (u.word && u.word.copies.includes(next[u.word.at])) delete next[u.word.at];
            next[u.at] = u.options[i < 0 ? (dir > 0 ? 0 : n - 1) : (i + dir + n) % n];
        }
        return next;
    }

    // Let go of the choices between two places in the text, so they're random again.
    const forget = (picks, from, to) =>
        Object.fromEntries(Object.entries(picks).filter(([at]) => at < from || at >= to));

    // Keep each choice on its own letter when the text around it is edited.
    function follow(picks, before, after) {
        const most = Math.min(before.length, after.length);
        let a = 0, z = 0;
        while (a < most && before[a] === after[a]) a++;
        while (z < most - a && before[before.length - 1 - z] === after[after.length - 1 - z]) z++;
        const out = {};
        for (const [key, id] of Object.entries(picks)) {
            const at = +key;
            if (at < a) out[at] = id;
            else if (at >= before.length - z) out[at + after.length - before.length] = id;
        }
        return out;
    }

    const api = { LETTERS, units, current, canStep, step, forget, follow };
    root.Choose = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);

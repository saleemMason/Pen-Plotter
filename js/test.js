// node js/test.js
const assert = require("assert");
const { layoutText, mulberry32, pick, plainText, splitPunct } = require("./layout.js");
const Choose = require("./choose.js");
const Plot = require("./gcode.js");
const Plotter = require("./plotter.js");
const http = require("http");

const bar = w => ({ w, s: [[[0, 0], [w, 0]]] });
const lib = {
    spacing: { letter: 0.2, word: 1.0 },
    letters: { t: [bar(0.5)], r: [bar(0.5)], a: [bar(0.8), bar(0.9)], d: [bar(0.8)], e: [bar(0.8)], ",": [bar(0.2)] },
    words: { trade: [bar(3.5)] }
};
const opts = seed => ({ seed, lineWidth: 40, lineHeight: 3, fallback: () => null });

// trade, -> whole-word sample + comma letter
let r = layoutText("trade,", lib, opts(1));
assert.strictEqual(r.glyphs.length, 2, "word sample plus comma");
assert.deepStrictEqual(splitPunct("(trade,"), ["(", "trade", ","]);

// same seed -> identical; different seed -> may differ but same structure
assert.deepStrictEqual(layoutText("a dear trade", lib, opts(7)), layoutText("a dear trade", lib, opts(7)));

// unknown character reported, not drawn
r = layoutText("tz", lib, opts(1));
assert.ok(r.skipped.has("z"));
assert.strictEqual(r.glyphs.length, 1);

// font fallback used when the library lacks a character
r = layoutText("z", lib, { ...opts(1), fallback: ch => ch === "z" ? bar(0.6) : null });
assert.strictEqual(r.glyphs.length, 1);
assert.strictEqual(r.skipped.size, 0);

// wraps to a new line when the box is too narrow
r = layoutText("trade trade", lib, { ...opts(1), lineWidth: 5 });
const ys = r.glyphs.map(g => g.strokes[0][0][1]);
assert.ok(Math.max(...ys) > 2, "second word on the next line");

// the same sample is never used twice in a row when there is a choice
const rng = mulberry32(5), last = {};
let prev = null;
for (let i = 0; i < 50; i++) {
    const p = pick(["x", "y", "z"], "k", rng, last);
    assert.notStrictEqual(p, prev);
    prev = p;
}
// letters are turned a little, never more than 3 degrees
let maxTurn = 0;
for (let seed = 1; seed <= 30; seed++) {
    const g = layoutText("a", lib, opts(seed)).glyphs[0].strokes[0];
    const ang = Math.abs(Math.atan2(g[1][1] - g[0][1], g[1][0] - g[0][0])) * 180 / Math.PI;
    maxTurn = Math.max(maxTurn, ang);
}
assert.ok(maxTurn > 1 && maxTurn <= 3.01, `turn ${maxTurn}`);

// curly quotes, long dashes and tabs become what a pencil would write
assert.strictEqual(plainText("\u201cdon\u2019t\u201d \u2014 ok\u2026\r\n"), "\"don't\" - ok...\n");
assert.strictEqual(layoutText("trade\ttrade", lib, opts(1)).glyphs.length, 2);

// words that are also built into JavaScript are just words
assert.strictEqual(layoutText("constructor", lib, opts(1)).glyphs.length, 4);      // t, r, t, r

// ---- choosing copies by hand ----
const many = (name, n) => Array.from({ length: n }, (_, i) => ({ id: name + i, ...bar(0.5 + i / 10) }));
const hand = {
    spacing: lib.spacing,
    letters: { t: many("t", 5), h: many("h", 5), e: many("e", 5), a: many("a", 5), k: many("k", 1) },
    words: { the: many("the", 3) }
};
const lay = (text, picks, seed = 3) => layoutText(text, hand, { ...opts(seed), lineWidth: 8, picks });
const ids = r => r.glyphs.map(g => g.id);
const same = (a, b, from, to) => assert.deepStrictEqual(ids(a).slice(from, to), ids(b).slice(from, to));

// every glyph knows which characters it came from, also after "\u2026" turns into three dots
assert.deepStrictEqual(layoutText("\u2026 a", lib, { ...opts(1), fallback: () => bar(0.1) }).glyphs.map(g => [g.at, g.end]),
    [[0, 1], [0, 1], [0, 1], [2, 3]]);

// a chosen letter is used, and nothing else changes, even when the lines break somewhere else
const text = "hat the heath, teeth the hat";
const plain = lay(text, {});
for (const id of hand.letters.a.map(s => s.id)) {
    const r = lay(text, { 1: id });
    assert.strictEqual(r.glyphs[1].id, id);
    same(r, plain, 0, 1);
    same(r, plain, 2);
}
assert.deepStrictEqual(lay(text, { 1: "gone", 99: "a1" }), plain, "copies that no longer exist are ignored");

// a chosen whole word; choosing one of its letters spells it out
assert.deepStrictEqual(ids(lay("the", { 0: "the2" })), ["the2"]);
let spelled = lay(text, { 5: "h4" });
assert.strictEqual(spelled.glyphs[4].id, "h4");
assert.strictEqual(spelled.glyphs.length, plain.glyphs.length + 2);
same(spelled, plain, 0, 3);
assert.deepStrictEqual(ids(spelled).slice(6), ids(plain).slice(4));
assert.strictEqual(lay("the", { 0: Choose.LETTERS }).glyphs.length, 3);

// what can be swapped: the whole word if all of it is highlighted, else its letters
const units = (from, to, t = text) => Choose.units(t, hand, from, to);
assert.deepStrictEqual(units(4, 7).map(u => [u.text, u.options]), [["the", ["the0", "the1", "the2", Choose.LETTERS]]]);
assert.deepStrictEqual(units(5, 7).map(u => u.text), ["h", "e"]);
assert.deepStrictEqual(units(3, 4), [], "a space");
assert.deepStrictEqual(units(0, 2, "k?").map(u => u.options), [["k0"], []]);

// stepping goes through every copy once and comes back round, in both directions
function walk(t, from, to, dir, n) {
    let picks = {}, seen = [];
    for (let i = 0; i < n; i++) {
        picks = Choose.step(picks, units(from, to, t), lay(t, picks).glyphs, dir);
        const part = lay(t, picks).glyphs.filter(g => g.at < to && g.end > from);
        seen.push(part.map(g => g.id).join(" "));
    }
    return seen;
}
for (const dir of [1, -1]) {
    const letters = walk("hat", 1, 2, dir, 6);
    assert.strictEqual(new Set(letters).size, 5);
    assert.strictEqual(letters[5], letters[0]);
    const words = walk("the", 0, 3, dir, 5);
    assert.strictEqual(new Set(words).size, 4);
    assert.strictEqual(words[4], words[0]);
    assert.strictEqual(new Set(walk("the", 1, 2, dir, 5)).size, 5, "a letter inside a whole word");
}
// one letter of a word whose whole copy was chosen by hand
const inside = Choose.step({ 0: "the1" }, units(1, 2, "the"), lay("the", { 0: "the1" }).glyphs, 1);
assert.strictEqual(lay("the", inside).glyphs[1].id, "h0");

// choices stay on their letters while the text around them changes
const move = (a, b) => Choose.follow({ 0: "x", 4: "y", 6: "z" }, a, b);
assert.deepStrictEqual(move("hat the", "hat, the"), { 0: "x", 5: "y", 7: "z" });
assert.deepStrictEqual(move("hat the", "hat t"), { 0: "x", 4: "y" });
assert.deepStrictEqual(move("hat the", "a hat the"), { 2: "x", 6: "y", 8: "z" });
assert.deepStrictEqual(move("hat the", ""), {});
assert.deepStrictEqual(Choose.forget({ 0: "x", 4: "y", 6: "z" }, 4, 7), { 0: "x" });

// ---- G-code ----
const set = { paperX: 0, paperY: 0, bedX: 310, bedY: 310, penUp: "PEN_UP", penDown: "PEN_DOWN" };
const job = Plot.buildGcode([[[10, 20], [30, 20.5]], [[5, 5], [5, 5]]], set);
assert.strictEqual(job.warning, "");
assert.deepStrictEqual(job.text.split("\n"), [
    "G21 ; mm", "G90 ; absolute", "G28 ; set origin: pen must be on the paper's top-left corner", "PEN_UP",
    "G0 X10.00 Y277.00 F6000", "PEN_DOWN", "G1 X30.00 Y276.50 F2000", "PEN_UP",
    "G0 X5.00 Y292.00 F6000", "PEN_DOWN", "G1 X5.00 Y292.00 F2000", "PEN_UP",
    "G0 X0.00 Y297.00 F6000", "M84 ; motors off", ""]);

// warns when the pen would leave the paper, and when it would leave the machine
assert.match(Plot.buildGcode([[[-3, 5], [5, 5]]], set).warning, /range[^]*edge of the paper/);
assert.match(Plot.buildGcode([[[205, 5], [215, 5]]], set).warning, /^Some of the writing goes off the edge of the paper/);
assert.match(Plot.buildGcode([[[5, 5], [200, 5]]], { ...set, bedX: 150 }).warning, /outside your machine's range \(X 0-150/);

// a box turned a quarter turn clockwise about its middle
const [turned] = Plot.placeOnSheet([[[0, 0], [40, 0]]], { x: 100, y: 100, w: 40, h: 20, rot: 90 });
assert.deepStrictEqual(turned.map(p => p.map(v => +v.toFixed(6))), [[130, 90], [130, 130]]);

// nearest stroke first, drawn from its nearer end
const { out } = Plot.orderStrokes([[[50, 0], [60, 0]], [[20, 0], [10, 0]]], [0, 0]);
assert.deepStrictEqual(out, [[[10, 0], [20, 0]], [[50, 0], [60, 0]]]);

// ---- sending to the plotter ----
assert.strictEqual(Plotter.apiUrl("192.168.1.5"), "http://192.168.1.5:7125");
assert.strictEqual(Plotter.apiUrl(" http://192.168.1.5/ "), "http://192.168.1.5:7125");
assert.strictEqual(Plotter.apiUrl("plotter.local:7130"), "http://plotter.local:7130");
assert.strictEqual(Plotter.mainsailUrl("http://192.168.1.5:7125/x"), "http://192.168.1.5/");

async function sending() {
    // a stand-in for the plotter that only writes down what it is sent
    const got = [];
    const server = http.createServer((req, res) => {
        let body = "";
        req.on("data", d => body += d).on("end", () => {
            got.push({ call: `${req.method} ${req.url}`, body });
            res.end("{}");
        });
    });
    await new Promise(r => server.listen(0, "127.0.0.1", r));
    const address = `127.0.0.1:${server.address().port}`;

    // checks the plotter is there, then sends the job once, marked to start
    assert.strictEqual(await Plotter.start(address, "G28\nM84\n"), "sent");
    assert.deepStrictEqual(got.map(g => g.call), ["GET /server/info", "POST /server/files/upload"]);
    assert.match(got[1].body, /name="root"\r\n\r\ngcodes\r\n/);
    assert.match(got[1].body, /name="print"\r\n\r\ntrue\r\n/);
    assert.match(got[1].body, /name="file"; filename="handwriting.gcode"[^]*G28\nM84\n/);

    // cancels first, and only then lifts the pen and lets the motors go
    got.length = 0;
    assert.strictEqual(await Plotter.stop(address, "PEN_UP"), true);
    assert.deepStrictEqual(got.map(g => g.call),
        ["POST /printer/print/cancel", "POST /printer/gcode/script?script=PEN_UP%0AM84"]);

    // switched off: says so, and never claims the job was sent
    server.closeAllConnections();
    await new Promise(r => server.close(r));
    assert.strictEqual(await Plotter.start(address, "G28\n"), "off");
    assert.strictEqual(await Plotter.stop(address, "PEN_UP"), false);
}

sending().then(() => console.log("page tests passed"));

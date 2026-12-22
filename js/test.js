// node js/test.js
const assert = require("assert");
const { layoutText, mulberry32, pick, plainText, splitPunct } = require("./layout.js");
const Plot = require("./gcode.js");
const Plotter = require("./plotter.js");
const http = require("http");

const bar = w => ({ w, s: [[[0, 0], [w, 0]]] });
const lib = {
    spacing: { letter: 0.2, word: 1.0 },
    letters: { t: [bar(0.5)], r: [bar(0.5)], a: [bar(0.8), bar(0.9)], d: [bar(0.8)], e: [bar(0.8)], ",": [bar(0.2)] },
    words: { trade: [bar(3.5)] }
};
const opts = seed => ({ rng: mulberry32(seed), lineWidth: 40, lineHeight: 3, fallback: () => null });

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
const ys = r.glyphs.map(g => g[0][0][1]);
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
    const g = layoutText("a", lib, opts(seed)).glyphs[0][0];
    const ang = Math.abs(Math.atan2(g[1][1] - g[0][1], g[1][0] - g[0][0])) * 180 / Math.PI;
    maxTurn = Math.max(maxTurn, ang);
}
assert.ok(maxTurn > 1 && maxTurn <= 3.01, `turn ${maxTurn}`);

// curly quotes, long dashes and tabs become what a pencil would write
assert.strictEqual(plainText("\u201cdon\u2019t\u201d \u2014 ok\u2026\r\n"), "\"don't\" - ok...\n");
assert.strictEqual(layoutText("trade\ttrade", lib, opts(1)).glyphs.length, 2);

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

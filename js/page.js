// The page: text boxes on an A4 sheet, drawn live as pen strokes and sent to the plotter.
const $ = id => document.getElementById(id);
const { PAPER_W, PAPER_H } = Plot;
const sheet = $("sheet"), overlay = $("overlay"), textInput = $("textInput"), sizeInput = $("sizeInput");
const INSET = 1;                // mm between a box's outline and its writing
const LINE_HEIGHT = 1.6;        // times the letter size
const boxes = [];
let selected = null;

const setStatus = t => { $("status").textContent = t; };
const newSeed = () => Math.floor(Math.random() * 2147483647);
const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), Math.max(lo, hi));

// ---- writing ----

const handwriting = window.HAND_LIBRARY;
const FONT_ONLY = { letters: {}, words: {}, spacing: handwriting && handwriting.spacing };
const library = () => $("handMode").value === "library" && handwriting || FONT_ONLY;

// Lay a box's text out as pen strokes, in mm from the box's top-left corner.
function write(b) {
    const xh = Font.xHeight(b.fs), lineHeight = b.fs * LINE_HEIGHT;
    const first = INSET + Font.firstLine(b.fs, lineHeight);
    const res = HandLayout.layoutText(b.text, library(), {
        seed: b.seed,
        picks: b.picks,
        lineWidth: (b.w - 2 * INSET) / xh,
        lineHeight: lineHeight / xh,
        fallback: ch => Font.piece(ch, b.fs)
    });
    let pos = [0, 0];
    const glyphs = res.glyphs.map(g => {
        const o = Plot.orderStrokes(g.strokes.map(s => s.map(([x, y]) => [INSET + x * xh, first + y * xh])), pos);
        pos = o.pos;
        return { ...g, strokes: o.out };
    });
    return { glyphs, strokes: glyphs.flatMap(g => g.strokes), skipped: res.skipped };
}

// ---- drawing ----

const svgPath = strokes =>
    `<path d="${strokes.map(s => "M" + s.map(p => p[0].toFixed(2) + " " + p[1].toFixed(2)).join("L")).join("")}"/>`;

// Put a box and its writing on screen. The writing is only laid out again when something in it
// changed, so dragging and turning stay quick.
function draw(b) {
    // Keep every box on the sheet, so nothing gets lost off the edge (or plotted on the bed).
    b.w = clamp(b.w, 10, PAPER_W);
    b.h = clamp(b.h, 10, PAPER_H);
    b.x = clamp(b.x, 0, PAPER_W - b.w);
    b.y = clamp(b.y, 0, PAPER_H - b.h);
    Object.assign(b.el.style, {
        left: `${b.x / PAPER_W * 100}%`, top: `${b.y / PAPER_H * 100}%`,
        width: `${b.w / PAPER_W * 100}%`, height: `${b.h / PAPER_H * 100}%`,
        transform: `rotate(${b.rot}deg)`
    });
    const key = JSON.stringify([b.text, b.fs, b.w, b.seed, b.picks]);
    if (b.key !== key) {
        b.key = key;
        b.ink = write(b);
        b.g.innerHTML = b.ink.glyphs.map(g => svgPath(g.strokes)).join("");      // one path per glyph
    }
    b.g.setAttribute("transform", `translate(${b.x} ${b.y}) rotate(${b.rot} ${b.w / 2} ${b.h / 2})`);
}

function changed(b) {
    draw(b);
    save();
    showNotes();
    showPicker();
}

// After a change that affects all the writing: the font, or which handwriting is used.
function redrawAll() {
    for (const b of boxes) { b.key = null; draw(b); }
    showNotes();
    showPicker();
}

const sheetStrokes = () => boxes.flatMap(b => Plot.placeOnSheet(b.ink.strokes, b));

// Anything about the writing that needs attention. Empty when all is well.
function notes() {
    const out = [];
    if (!handwriting) out.push("The handwriting didn't load (handwriting/library.js), so this is only the font.");
    if (Font.state === "failed") out.push("Myfont-Regular.ttf didn't load. Keep it in the same folder as this page.");
    const skipped = new Set(boxes.flatMap(b => [...b.ink.skipped]));
    if (skipped.size && Font.state !== "loading") out.push(`Left out, because there's no way to write them: ${[...skipped].join(" ")}`);
    if (boxes.some(b => Plot.runsOutside(b.ink.strokes, b.w, b.h, 2)))
        out.push("Some writing runs outside its box. Make the box bigger or the letters smaller.");
    if (Plot.runsOutside(sheetStrokes(), PAPER_W, PAPER_H)) out.push("Some writing goes off the paper.");
    return out;
}
const showNotes = () => setStatus(notes().join("\n"));

// ---- choosing between copies of the highlighted letters ----

// What is highlighted in the text: { from, to, units }, or null if there's nothing to choose.
function highlighted() {
    const from = textInput.selectionStart, to = textInput.selectionEnd;
    if (!selected || from === to) return null;
    const units = Choose.units(selected.text, library(), from, to);
    return units.length ? { from, to, units } : null;
}

function copyNote(units, glyphs) {
    const free = units.filter(u => Choose.canStep(u, glyphs)).length;
    if (units.length > 1)
        return free ? `Each click changes ${free === units.length ? `all ${free}` : `${free} of the ${units.length}`} highlighted ${units.some(u => u.whole) ? "pieces" : "letters"}.`
            : "There's only one copy of each of these so far.";
    const [u] = units, i = Choose.current(u, glyphs), n = u.options.length;
    if (!n) return `"${u.text}" comes from the font, so there's only one.`;
    if (i < 0) return `This "${u.text}" is part of a whole word. Click an arrow to change just this letter.`;
    if (n < 2) return `There's only one "${u.text}" so far.`;
    return `"${u.text}" ${i + 1} of ${n}` + (u.options[i] === Choose.LETTERS ? ", built from single letters" : "");
}

function showPicker() {
    const hi = highlighted();
    $("picker").hidden = !hi;
    $("pickerHint").hidden = !!hi;
    const isPicked = (b, g) => !!hi && b === selected && g.at < hi.to && g.end > hi.from;
    for (const b of boxes) b.ink.glyphs.forEach((g, i) => b.g.children[i].classList.toggle("picked", isPicked(b, g)));
    if (!hi) return;

    const { glyphs } = selected.ink;
    $("copyNote").textContent = copyNote(hi.units, glyphs);
    $("prevCopy").disabled = $("nextCopy").disabled = !hi.units.some(u => Choose.canStep(u, glyphs));
    $("randomCopy").disabled = !Object.keys(selected.picks).some(at => at >= hi.from && at < hi.to);

    // Always the same zoom for a letter, so its size can be compared from copy to copy.
    const strokes = glyphs.filter(g => isPicked(selected, g)).flatMap(g => g.strokes), pts = strokes.flat();
    const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]), xh = Font.xHeight(selected.fs);
    const [x0, x1, y0, y1] = pts.length ? [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)] : [0, 0, 0, 0];
    const w = x1 - x0 + xh, h = Math.max(y1 - y0 + 0.6 * xh, 2.8 * xh);
    $("copyView").setAttribute("viewBox", [(x0 + x1 - w) / 2, (y0 + y1 - h) / 2, w, h].join(" "));
    $("copyView").innerHTML = svgPath(strokes);
}

// ---- keeping the layout in this browser between visits ----

const STORE_KEY = "penPlotterLayout";
const SETTING_IDS = ["paperX", "paperY", "bedX", "bedY", "penUpCmd", "penDownCmd", "handMode", "plotterAddress"];
let restoring = false;

function save() {
    if (restoring) return;
    const data = {
        boxes: boxes.map(({ x, y, w, h, rot, fs, text, seed, picks }) => ({ x, y, w, h, rot, fs, text, seed, picks })),
        settings: Object.fromEntries(SETTING_IDS.map(id => [id, $(id).value])),
        hideFrames: $("hideFrames").checked
    };
    try { localStorage.setItem(STORE_KEY, JSON.stringify(data)); } catch (err) {}
}

function restore() {
    let data;
    try { data = JSON.parse(localStorage.getItem(STORE_KEY)); } catch (err) {}
    restoring = true;
    for (const id of SETTING_IDS)
        if (data && data.settings && typeof data.settings[id] === "string") $(id).value = data.settings[id];
    $("hideFrames").checked = !!(data && data.hideFrames);
    showFrames();
    showLink();
    for (const saved of data && data.boxes || []) addBox(saved);
    if (!boxes.length) addBox();        // start with an empty box, ready to type in
    restoring = false;
    select(boxes[boxes.length - 1]);
}

// ---- boxes ----

function select(b) {
    selected = b;
    for (const o of boxes) o.el.classList.toggle("selected", o === b);
    textInput.disabled = sizeInput.disabled = $("delBtn").disabled = !b;
    textInput.value = b ? b.text : "";
    textInput.placeholder = b ? "Type here..." : "Click a box on the sheet to change it, or add a new one.";
    if (b) sizeInput.value = b.fs;
    showPicker();
}

// Follow the pointer from a press until it lifts. onMove gets the distance moved, in mm.
function drag(el, onStart, onMove) {
    el.addEventListener("pointerdown", e => {
        if (e.target !== el) return;
        const x0 = e.clientX, y0 = e.clientY, start = onStart(e);
        const move = ev => {
            const k = sheet.clientWidth / PAPER_W;
            onMove((ev.clientX - x0) / k, (ev.clientY - y0) / k, start, ev);
        };
        const up = () => {
            el.removeEventListener("pointermove", move);
            el.removeEventListener("pointerup", up);
            el.removeEventListener("pointercancel", up);
        };
        el.setPointerCapture(e.pointerId);
        el.addEventListener("pointermove", move);
        el.addEventListener("pointerup", up);
        el.addEventListener("pointercancel", up);
    });
}

// Give a box a new size. Its own top-left corner stays where it is, also when the box is turned.
function resize(b, from, w, h) {
    const th = b.rot * Math.PI / 180, cos = Math.cos(th), sin = Math.sin(th);
    b.w = clamp(w, 10, b.rot ? PAPER_W : PAPER_W - from.x);
    b.h = clamp(h, 10, b.rot ? PAPER_H : PAPER_H - from.y);
    const rw = (b.w - from.w) / 2, rh = (b.h - from.h) / 2;
    b.x = from.x + rw * cos - rh * sin - rw;
    b.y = from.y + rw * sin + rh * cos - rh;
}

// After typing or a new letter size: make the box taller if the writing no longer fits.
function rewritten(b) {
    draw(b);
    const bottom = Math.max(0, ...b.ink.strokes.flat().map(p => p[1])) + INSET;
    if (bottom > b.h) resize(b, { ...b }, b.w, bottom);
    changed(b);
}

function addBox(saved) {
    const below = Math.max(20, ...boxes.map(o => o.y + o.h + 5));       // under the boxes already there
    const b = { x: 20, y: below, w: 170, h: 45, rot: 0, fs: 10, text: "", seed: newSeed(), picks: {}, ...saved };
    const part = name => Object.assign(document.createElement("div"), { className: name });
    b.el = part("tb");
    const turner = part("handle rotate"), sizer = part("handle resize");
    b.el.append(turner, sizer);
    b.g = document.createElementNS("http://www.w3.org/2000/svg", "g");
    sheet.appendChild(b.el);
    overlay.appendChild(b.g);
    boxes.push(b);

    drag(b.el, () => { select(b); return { x: b.x, y: b.y }; }, (dx, dy, from) => {
        b.x = from.x + dx;
        b.y = from.y + dy;
        changed(b);
    });
    b.el.addEventListener("click", () => textInput.focus({ preventScroll: true }));

    drag(turner, () => {
        select(b);
        const r = b.el.getBoundingClientRect();
        return { cx: r.left + r.width / 2, cy: r.top + r.height / 2 };
    }, (dx, dy, mid, ev) => {
        let deg = Math.atan2(ev.clientY - mid.cy, ev.clientX - mid.cx) * 180 / Math.PI + 90;
        if (ev.shiftKey) deg = Math.round(deg / 15) * 15;
        b.rot = Math.round(deg * 10) / 10;
        changed(b);
    });

    drag(sizer, () => { select(b); return { x: b.x, y: b.y, w: b.w, h: b.h }; }, (dx, dy, from) => {
        const th = b.rot * Math.PI / 180, cos = Math.cos(th), sin = Math.sin(th);
        resize(b, from, from.w + dx * cos + dy * sin, from.h - dx * sin + dy * cos);
        changed(b);
    });

    changed(b);
    return b;
}

// ---- controls ----

$("addBtn").addEventListener("click", () => {
    select(addBox());
    textInput.focus();
});

$("delBtn").addEventListener("click", () => {
    selected.el.remove();
    selected.g.remove();
    boxes.splice(boxes.indexOf(selected), 1);
    select(null);
    save();
    showNotes();
});

textInput.addEventListener("input", () => {
    selected.picks = Choose.follow(selected.picks, selected.text, textInput.value);
    selected.text = textInput.value;
    rewritten(selected);
});

sizeInput.addEventListener("input", () => {
    const v = parseFloat(sizeInput.value);
    if (v >= 2 && v <= 60) { selected.fs = v; rewritten(selected); }
});

document.addEventListener("selectionchange", showPicker);
$("picker").addEventListener("mousedown", e => e.preventDefault());     // keep the letters highlighted

function choose(picksFor) {
    const hi = highlighted();
    if (!hi) return;
    selected.picks = picksFor(hi);
    rewritten(selected);
}
const step = dir => choose(hi => Choose.step(selected.picks, hi.units, selected.ink.glyphs, dir));
$("prevCopy").addEventListener("click", () => step(-1));
$("nextCopy").addEventListener("click", () => step(1));
$("randomCopy").addEventListener("click", () => choose(hi => Choose.forget(selected.picks, hi.from, hi.to)));

// New random copies for the selected box, or every box if none is selected. Chosen ones stay.
$("shuffleBtn").addEventListener("click", () => {
    for (const b of selected ? [selected] : boxes) { b.seed = newSeed(); changed(b); }
});

document.addEventListener("pointerdown", e => {
    if (!e.target.closest(".tb, .controls")) select(null);
});

// Clicks on the PDF land inside its own frame, so all this page sees is losing the focus.
window.addEventListener("blur", () => {
    if (document.activeElement === $("pdfview")) select(null);
});

const showFrames = () => document.body.classList.toggle("hide-frames", $("hideFrames").checked);
$("hideFrames").addEventListener("change", () => { showFrames(); save(); });
for (const id of SETTING_IDS) $(id).addEventListener("change", save);
$("handMode").addEventListener("change", redrawAll);
const showLink = () => { $("mainsailLink").href = Plotter.mainsailUrl($("plotterAddress").value); };
$("plotterAddress").addEventListener("change", showLink);

$("pdfInput").addEventListener("change", e => {
    const file = e.target.files[0];
    if (file) $("pdfview").src = URL.createObjectURL(file) + "#toolbar=0&view=FitH";
});

$("fontInput").addEventListener("change", async e => {
    const file = e.target.files[0];
    if (!file) return;
    const name = "Font" + Date.now();
    try {
        document.fonts.add(await new FontFace(name, `url(${URL.createObjectURL(file)})`).load());
        await Font.use(name);
        redrawAll();
    } catch (err) {
        setStatus(`"${file.name}" didn't load. It needs to be a .ttf or .otf font.`);
    }
});

// The sheet as G-code. Null if there's nothing on it.
async function makeJob() {
    await fontLoaded;
    const strokes = sheetStrokes();
    if (!strokes.length) {
        setStatus("Nothing to plot yet. Type something first.");
        return null;
    }
    const num = (id, otherwise) => { const v = parseFloat($(id).value); return isNaN(v) ? otherwise : v; };
    return Plot.buildGcode(strokes, {
        paperX: num("paperX", 0), paperY: num("paperY", 0), bedX: num("bedX", 310), bedY: num("bedY", 310),
        penUp: $("penUpCmd").value, penDown: $("penDownCmd").value
    });
}

$("printBtn").addEventListener("click", async () => {
    const job = await makeJob();
    if (!job) return;
    // Wherever the pen is when the job starts counts as the paper's corner, so always ask.
    const ask = "Put the pen on the paper's top-left corner, then press OK to start.";
    if (!confirm(job.warning ? `${job.warning}\n\nPrint anyway? ${ask}` : ask)) return;
    $("printBtn").disabled = true;
    setStatus("Sending to the plotter...");
    const result = await Plotter.start($("plotterAddress").value, job.text);
    $("printBtn").disabled = false;
    setStatus([{
        sent: "Sent to the plotter. It should start in a few seconds. If it doesn't, open Mainsail to see why.",
        off: "The plotter didn't answer, so nothing was sent. Check that it's switched on and that its address is right in Plotter settings." +
            (location.protocol === "https:" ? " The online copy of this page may not be allowed to reach it: use index.html on your computer." : ""),
        unsure: "The plotter went quiet while the job was being sent, so it may still start. Open Mainsail to check before you print again."
    }[result], ...notes()].join("\n"));
});

$("stopBtn").addEventListener("click", async () => {
    setStatus("Stopping...");
    setStatus(await Plotter.stop($("plotterAddress").value, $("penUpCmd").value)
        ? "Told the plotter to stop and lift the pen. Before you print again, put the pen back on the paper's top-left corner."
        : "The plotter didn't answer. If it's still moving, switch it off at the power.");
});

$("exportBtn").addEventListener("click", async () => {
    const job = await makeJob();
    if (!job || job.warning && !confirm(job.warning + "\n\nSave it anyway?")) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([job.text], { type: "text/plain" }));
    a.download = "handwriting.gcode";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    setStatus(["Saved handwriting.gcode to your Downloads.", ...notes()].join("\n"));
});

restore();
const fontLoaded = Font.use("MyHand").then(redrawAll);

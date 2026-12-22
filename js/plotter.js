// Sends a job straight to the plotter over the home network. It talks to Moonraker, the part of
// Mainsail that takes jobs.
//
// A page opened from a folder may send things to the plotter, but the browser won't let it read
// the answers ("no-cors"). So this can tell whether the plotter is there, not whether it's happy.
(function (root) {
    const PORT = 7125;

    // "192.168.1.5", "http://192.168.1.5/" and "192.168.1.5:7125" are all fine.
    const host = address => address.trim().replace(/^\w+:\/\//, "").replace(/\/.*$/, "");
    const apiUrl = address => `http://${host(address)}${/:\d+$/.test(host(address)) ? "" : `:${PORT}`}`;
    const mainsailUrl = address => `http://${host(address).replace(/:\d+$/, "")}/`;

    const send = (address, path, seconds, options) =>
        fetch(apiUrl(address) + path, { mode: "no-cors", signal: AbortSignal.timeout(seconds * 1000), ...options });

    // "sent", "off" (nothing was sent), or "unsure" (it went quiet halfway, so it may still start).
    async function start(address, gcode) {
        try { await send(address, "/server/info", 6); } catch (err) { return "off"; }
        const form = new FormData();
        form.append("root", "gcodes");
        form.append("print", "true");
        form.append("file", new Blob([gcode], { type: "text/plain" }), "handwriting.gcode");
        try { await send(address, "/server/files/upload", 60, { method: "POST", body: form }); } catch (err) { return "unsure"; }
        return "sent";
    }

    // Cancel the job, lift the pen and let the motors go. False if the plotter didn't answer.
    async function stop(address, penUp) {
        try {
            await send(address, "/printer/print/cancel", 15, { method: "POST" });
            await send(address, "/printer/gcode/script?script=" + encodeURIComponent(penUp + "\nM84"), 15, { method: "POST" });
        } catch (err) { return false; }
        return true;
    }

    const api = { apiUrl, mainsailUrl, start, stop };
    root.Plotter = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);

// Run in KWin by shell.py: give the fullscreen ArmadaLive window the whole screen.
for (const w of workspace.windowList()) {
    if (w.resourceClass == "armadalive" && w.fullScreen) {
        const o = w.output.geometry;
        w.frameGeometry = { x: o.x, y: o.y, width: o.width, height: o.height };
    }
}

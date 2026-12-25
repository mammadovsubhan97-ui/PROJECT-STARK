export function contentSize(viewport = {}) {
    const width = Math.max(320, Math.round(Number(viewport.width) || 0));
    const height = Math.max(240, Math.round(Number(viewport.height) || 0));
    return { width, height };
}

export function dashboardBands(height) {
    const safeHeight = Math.max(240, Math.round(Number(height) || 0));
    const header = 72;
    const status = 52;
    const tools = 76;
    const chat = Math.max(132, Math.min(220, Math.round(safeHeight * 0.26)));
    const core = Math.max(120, safeHeight - header - status - tools - chat);
    return { header, status, tools, chat, core, total: header + status + tools + chat + core };
}

export function fitsViewport(height) {
    const bands = dashboardBands(height);
    return bands.total <= Math.max(240, Math.round(Number(height) || 0)) && bands.core >= 120 && bands.chat >= 132 && bands.tools >= 76;
}

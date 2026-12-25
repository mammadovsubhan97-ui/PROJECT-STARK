/**
 * Shared Content Security Policy.
 * frame-ancestors is valid only on an HTTP response header, so the document
 * meta policy omits it and Electron adds it.
 */
function sharedDirectives({ packaged = false } = {}) {
    const connect = packaged
        ? "connect-src 'self' http://localhost:8000 http://127.0.0.1:8000 ws://localhost:8000 ws://127.0.0.1:8000"
        : "connect-src 'self' http://localhost:8000 http://127.0.0.1:8000 ws://localhost:8000 ws://127.0.0.1:8000 ws://localhost:5173 http://localhost:5173 ws://127.0.0.1:5173 http://127.0.0.1:5173";
    return [
        "default-src 'self'",
        "script-src 'self' 'wasm-unsafe-eval'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "media-src 'self' blob:",
        connect,
        "worker-src 'self' blob:",
        "font-src 'self' data:",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-src http://localhost:8000 http://127.0.0.1:8000",
    ];
}

function buildContentSecurityPolicy({ frameAncestors = false, packaged = false } = {}) {
    const directives = frameAncestors
        ? [...sharedDirectives({ packaged }), "frame-ancestors 'none'"]
        : sharedDirectives({ packaged });
    return directives.join('; ');
}

module.exports = { buildContentSecurityPolicy };

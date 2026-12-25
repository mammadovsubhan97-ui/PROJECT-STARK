import { createRequire } from 'node:module'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const { buildContentSecurityPolicy } = createRequire(import.meta.url)('./cspPolicy.js')
const documentPolicy = buildContentSecurityPolicy({ packaged: process.env.NODE_ENV === 'production' })

function syncDocumentCsp() {
    return {
        name: 'sync-document-csp',
        transformIndexHtml(html) {
            return html.replace(
                /<meta http-equiv="Content-Security-Policy" content="[^"]*"\s*\/?>/,
                `<meta http-equiv="Content-Security-Policy" content="${documentPolicy}" />`,
            )
        },
    }
}

// The React plugin injects its dev preamble as an inline module. CSP allows
// only same-origin scripts, so the entry imports @vitejs/plugin-react/preamble
// and this removes the inline copy.
function externalReactPreamble() {
    return {
        name: 'external-react-preamble',
        transformIndexHtml: {
            order: 'post',
            handler(html) {
                return html.replace(
                    /<script type="module">[^<]*injectIntoGlobalHook[\s\S]*?<\/script>\s*/g,
                    '',
                )
            },
        },
    }
}

export default defineConfig({
    plugins: [react(), syncDocumentCsp(), externalReactPreamble()],
    base: './',
    server: {
        port: 5173,
    },
    build: {
        rollupOptions: {
            input: {
                main: 'index.html',
                lab: 'lab.html',
            },
        },
    },
})

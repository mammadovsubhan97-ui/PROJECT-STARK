const test = require('node:test');
const assert = require('node:assert/strict');
const {
    canonicalLaunch,
    chooseApplication,
    confinedDocument,
    confinedExportFile,
    confinedFolder,
    confinedPythonFile,
    documentAllowed,
    exportModelsFolder,
    launchChoice,
    personalRootAllowed,
    signLaunch,
    validateMediaUrl,
    validateWebsite,
    verifyLaunch,
} = require('./launch_policy');

const token = 'ab'.repeat(32);
const payload = {
    kind: 'website',
    name: '',
    request: 1,
    url: 'https://www.youtube.com/',
};

test('the launch signature matches the backend canonical payload', () => {
    assert.equal(canonicalLaunch(payload), '{"kind":"website","name":"","request":1,"url":"https://www.youtube.com/"}');
    assert.equal(signLaunch(payload, token), 'c4cc022a3b02cf37b6585f7974ef71097a88c3f7dc4211a56c9491dc3c79300d');
    assert.equal(verifyLaunch(payload, signLaunch(payload, token), token), true);
    assert.equal(verifyLaunch({ ...payload, url: 'https://evil.example/' }, signLaunch(payload, token), token), false);
    assert.equal(verifyLaunch(payload, signLaunch(payload, token), 'nope'), false);
});

test('website addresses stay on public http and https', () => {
    assert.equal(validateWebsite('https://www.youtube.com/'), 'https://www.youtube.com/');
    assert.equal(validateWebsite('https://canvas.instructure.com/'), 'https://canvas.instructure.com/');
    assert.equal(validateWebsite('https://example.com/news?id=1'), 'https://example.com/news?id=1');
    assert.equal(validateWebsite('javascript:alert(1)'), null);
    assert.equal(validateWebsite('file:///etc/passwd'), null);
    assert.equal(validateWebsite('http://127.0.0.1/'), null);
    assert.equal(validateWebsite('http://localhost/'), null);
    assert.equal(validateWebsite('https://user:pass@example.com/'), null);
    assert.equal(validateWebsite('https://192.168.1.20/'), null);
    assert.equal(validateWebsite('https://10.1.1.1/'), null);
});

test('a signed control request includes the epoch and rejects a changed path', () => {
    const full = {
        epoch: 0,
        kind: 'website',
        level: 0,
        muted: '',
        name: '',
        path: '',
        request: 1,
        root: '',
        url: 'https://www.youtube.com/',
    };
    assert.equal(canonicalLaunch(full), '{"epoch":0,"kind":"website","level":0,"muted":"","name":"","path":"","request":1,"root":"","url":"https://www.youtube.com/"}');
    assert.equal(signLaunch(full, token), '8c1d6b7ea81ae87db3dc509592e8144933835e180a2ad566141d924982238b08');
    assert.equal(verifyLaunch({ ...full, epoch: 1 }, signLaunch(full, token), token), false);
});

test('documents stay on the allowlist and cannot escape through a link', () => {
    const fs = require('fs');
    const os = require('os');
    const path = require('path');
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'jarvis-folders-'));
    const home = path.join(root, 'home');
    const desktop = path.join(home, 'Desktop');
    const outside = path.join(root, 'outside');
    fs.mkdirSync(desktop, { recursive: true });
    fs.mkdirSync(outside, { recursive: true });
    fs.writeFileSync(path.join(desktop, 'notes.pdf'), 'pdf');
    fs.writeFileSync(path.join(desktop, 'run.sh'), 'echo');
    fs.writeFileSync(path.join(outside, 'secret.pdf'), 'no');
    fs.symlinkSync(path.join(outside, 'secret.pdf'), path.join(desktop, 'leak.pdf'));
    fs.chmodSync(path.join(desktop, 'run.sh'), 0o755);
    assert.equal(documentAllowed('notes.pdf'), true);
    assert.equal(documentAllowed('run.sh'), false);
    assert.equal(documentAllowed('Installer.dmg'), false);
    assert.equal(personalRootAllowed(desktop, home), true);
    assert.equal(personalRootAllowed(home, home), false);
    assert.equal(confinedDocument(desktop, path.join(desktop, 'notes.pdf'), home), fs.realpathSync(path.join(desktop, 'notes.pdf')));
    assert.equal(confinedDocument(desktop, path.join(desktop, 'run.sh'), home), null);
    assert.equal(confinedDocument(desktop, path.join(desktop, 'leak.pdf'), home), null);
    assert.equal(confinedFolder(path.join(desktop, '..'), home), null);
});

test('a Python file stays inside the coding workspace and is not executable', () => {
    const fs = require('fs');
    const os = require('os');
    const path = require('path');
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'jarvis-python-'));
    const workspace = path.join(root, 'python');
    const outside = path.join(root, 'outside.py');
    fs.mkdirSync(workspace);
    fs.writeFileSync(path.join(workspace, 'circle_area.py'), 'print(1)\n');
    fs.writeFileSync(outside, 'print(2)\n');
    fs.symlinkSync(outside, path.join(workspace, 'leak.py'));
    fs.writeFileSync(path.join(workspace, 'run.py'), 'print(3)\n');
    fs.chmodSync(path.join(workspace, 'run.py'), 0o755);
    assert.equal(
        confinedPythonFile(workspace, path.join(workspace, 'circle_area.py')),
        fs.realpathSync(path.join(workspace, 'circle_area.py')),
    );
    assert.equal(confinedPythonFile(workspace, outside), null);
    assert.equal(confinedPythonFile(workspace, path.join(workspace, 'leak.py')), null);
    assert.equal(confinedPythonFile(workspace, path.join(workspace, 'run.py')), null);
    assert.equal(confinedPythonFile(workspace, path.join(workspace, 'notes.txt')), null);
});

test('search and video addresses stay on the exact public pages', () => {
    assert.equal(validateMediaUrl('google-search', 'https://www.google.com/search?q=piano+tutorials'), 'https://www.google.com/search?q=piano+tutorials');
    assert.equal(validateMediaUrl('google-search', 'https://www.google.com/search?q=%E6%9D%B1%E4%BA%AC+%E3%82%B8%E3%83%A3%E3%82%BA'), 'https://www.google.com/search?q=%E6%9D%B1%E4%BA%AC+%E3%82%B8%E3%83%A3%E3%82%BA');
    assert.equal(validateMediaUrl('youtube-search', 'https://www.youtube.com/results?search_query=piano+tutorials'), 'https://www.youtube.com/results?search_query=piano+tutorials');
    assert.equal(validateMediaUrl('youtube-video', 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'), 'https://www.youtube.com/watch?v=dQw4w9WgXcQ');
    assert.equal(validateMediaUrl('google-search', 'https://www.google.com/search?q=piano&btnI=1'), null);
    assert.equal(validateMediaUrl('youtube-video', 'https://www.youtube.com/watch?v=not-an-id'), null);
    assert.equal(validateMediaUrl('youtube-video', 'https://evil.example/watch?v=dQw4w9WgXcQ'), null);
    assert.equal(validateMediaUrl('youtube-search', 'http://www.youtube.com/results?search_query=piano'), null);
});

test('an application is one exact bundle and is not opened twice', () => {
    const installed = [
        { name: 'Blender', path: '/Applications/Blender.app' },
        { name: 'Blender', path: '/Users/me/Applications/Blender.app' },
        { name: 'Calculator', path: '/System/Applications/Calculator.app' },
    ];
    assert.equal(chooseApplication('Calculator', installed).app.path, '/System/Applications/Calculator.app');
    assert.equal(chooseApplication('Blender', installed).code, 'ambiguous');
    assert.equal(chooseApplication('Missing', installed).code, 'missing');
    assert.equal(chooseApplication('../Calculator', installed).code, 'rejected');
    assert.equal(chooseApplication('-a', installed).code, 'rejected');
    const running = new Set(['/Applications/Spotify.app']);
    const inflight = new Set(['/Applications/Cursor.app']);
    assert.equal(launchChoice('/Applications/Spotify.app', running, inflight), 'already-open');
    assert.equal(launchChoice('/Applications/Cursor.app', running, inflight), 'duplicate');
    assert.equal(launchChoice('/Applications/Blender.app', running, inflight), 'open');
});

test('JARVIS Models stays inside Downloads and exported files cannot escape', () => {
    const fs = require('fs');
    const os = require('os');
    const path = require('path');
    const home = fs.mkdtempSync(path.join(os.tmpdir(), 'jarvis-export-'));
    const downloads = path.join(home, 'Downloads');
    fs.mkdirSync(downloads);
    const missing = exportModelsFolder(home);
    assert.equal(missing, path.join(downloads, 'JARVIS Models'));
    fs.mkdirSync(missing);
    const stl = path.join(missing, 'plate-v001.stl');
    fs.writeFileSync(stl, 'solid');
    assert.equal(confinedExportFile(missing, stl, home), fs.realpathSync(stl));
    fs.writeFileSync(path.join(downloads, 'outside.stl'), 'no');
    assert.equal(confinedExportFile(missing, path.join(downloads, 'outside.stl'), home), null);
    fs.symlinkSync(path.join(downloads, 'outside.stl'), path.join(missing, 'linked.stl'));
    assert.equal(confinedExportFile(missing, path.join(missing, 'linked.stl'), home), null);
    assert.equal(confinedExportFile(downloads, stl, home), null);
});

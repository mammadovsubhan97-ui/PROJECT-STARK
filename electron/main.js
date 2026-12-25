const { app, BrowserWindow, desktopCapturer, ipcMain, screen, session, dialog, systemPreferences, shell, safeStorage } = require('electron');
const { isPackaged, backendRoot, frontendIndex, frontendPage, bundledPython, nativeRoot, dataRoot, APP_NAME, electronProfileDir, cacheRoot } = require('./runtime_paths');
const {
    listDisplays,
    findDisplay,
    windowBoundsForDisplay,
    recoverWindowPlacement,
    normalizeWorkstationSettings,
    mayOpenLab,
    hardwareControlEvent,
} = require('./workstation');
const { writeSecretFile } = require('./app_data');
const { saveGeminiKey, loadGeminiKey } = require('./keychain_store');
const { checkPort, waitForBackend, startBackend, stopBackend } = require('./backend_lifecycle');
const { openTargetPreview } = require('./target_preview_host');
const { chooseSource, fitLongEdge, matchWindowSource, settleFailure } = require('./screen_choice');
const { placeWindow, placementRect } = require('./screen_place');
const path = require('path');
const { buildContentSecurityPolicy } = require('../cspPolicy');
const fs = require('fs');
const crypto = require('crypto');
const http = require('http');
const { execFile, execFileSync, spawn } = require('child_process');
const os = require('os');
const {
    chooseApplication,
    confinedDocument,
    confinedFolder,
    confinedExportFile,
    confinedPythonFile,
    exportModelsFolder,
    launchChoice,
    validateMediaUrl,
    validateWebsite,
    verifyLaunch,
} = require('./launch_policy');
const {
    actionCurrent,
    actionError,
    blockedApplication,
    elementMatches,
    helperLaunchArgs,
    inputPayload,
    sensitiveLabel,
    shownText,
    textProvenance,
    verifyInput,
} = require('./input_policy');
const {
    chromeOpenArgs,
    findChrome,
    isSafariTarget,
} = require('./chrome_browser');
const {
    CONNECT_APP,
    approvedImportUrl,
    connectInstalled,
} = require('./bambu_connect_policy');
const {
    allowVisual,
    aspectOk,
    boundsFresh,
    mapTarget,
    sameWindow,
    pointInside,
    fileOpenPanel,
    openPanelClickAllowed,
    unexpectedDialog,
    verifyVisual,
    visualPayload,
} = require('./visual_target');
const {
    calculatorDisplay,
    calculatorKeys,
    displayMatches,
    expectedResult,
} = require('./calculator_input');
const {
    bundleIdFromInfo,
    focusConfirmed,
    launchFocusCode,
    needsReactivate,
    sameBundle,
} = require('./app_focus');

// DirectX ANGLE and Vulkan are Windows graphics paths. Apple Silicon uses the
// default Metal ANGLE backend so WebGL and the 3D viewer keep working.
if (process.platform === 'win32') {
    app.commandLine.appendSwitch('use-angle', 'd3d11');
    app.commandLine.appendSwitch('enable-features', 'Vulkan');
    app.commandLine.appendSwitch('ignore-gpu-blocklist');
}

const DEV_ORIGINS = ['http://localhost:5173', 'http://127.0.0.1:5173'];
const MEDIA_PERMISSIONS = new Set(['media', 'microphone', 'camera', 'audioCapture', 'videoCapture']);
// Not 8000, so the beta and another J.A.R.V.I.S. build never compete for a port.
const BACKEND_PORT = 8642;
const AUTH_COOKIE = 'jarvis_auth';
const AUTH_TOKEN = crypto.randomBytes(32).toString('hex');
let authFilePath = null;

// Printer web UIs open only when the hostname is added here on purpose.
const APPROVED_PRINTER_HOSTS = new Set();

let mainWindow;
let labWindow;
let pythonProcess;
let workstationState = normalizeWorkstationSettings({});
let windowWasShown = false;
const grantedMedia = new Set();
let screenGranted = false;
let screenTargetId = 'built-in';
let computerControlGranted = false;
let blenderControlGranted = false;
let blenderPromptOpen = false;
let codeControlGranted = false;
let codePromptOpen = false;
let codePickerOpen = false;
let codeWriteGranted = false;
let codeWritePromptOpen = false;
let codeRunGranted = false;
let codeRunPromptOpen = false;
let printControlGranted = false;
let printPromptOpen = false;
let printerConnectGranted = false;
let printerConnectPromptOpen = false;
let printStartPromptOpen = false;
let controlEpoch = 0;
let controlPromptOpen = false;
const launchInflight = new Set();
let inputGranted = false;
let inputEpoch = 0;
let inputBundle = '';
let inputPromptOpen = false;
let inputChild = null;
let inputCancelled = false;
let inputGeneration = 0;
let inputAskedAccessibility = false;
let visualUploadGranted = false;
const visualCaptures = new Map();

function isDev() {
    return !isPackaged(app);
}

function packagedDataDir() {
    return dataRoot(app);
}

function diagnosticLog(level, message) {
    const text = String(message || '').replace(/(GEMINI_API_KEY|api[_-]?key|access[_-]?code|Bearer)\s*[:=]\s*\S+/gi, '$1=[redacted]');
    const line = `${new Date().toISOString()} ${level} ${text}`.trim();
    if (level === 'error') {
        console.error(line);
    } else {
        console.log(line);
    }
    try {
        const directory = path.join(isPackaged(app) ? packagedDataDir() : app.getPath('userData'), 'logs');
        fs.mkdirSync(directory, { recursive: true });
        fs.appendFileSync(path.join(directory, 'jarvis.log'), `${line}\n`);
    } catch (err) {
        // Logging must never block startup.
    }
}

function isTrustedNavigation(targetUrl) {
    let parsed;
    try {
        parsed = new URL(targetUrl);
    } catch (err) {
        return false;
    }

    if (isDev()) {
        const origin = `${parsed.protocol}//${parsed.host}`;
        return DEV_ORIGINS.includes(origin);
    }

    if (parsed.protocol !== 'file:') {
        return false;
    }
    const resolved = path.resolve(decodeURIComponent(parsed.pathname));
    return resolved === frontendIndex(app, __dirname)
        || resolved === frontendPage(app, __dirname, 'lab.html');
}

function isTrustedLabSender(event) {
    if (!labWindow || event.sender !== labWindow.webContents) {
        return false;
    }
    const frameUrl = event.senderFrame && event.senderFrame.url;
    if (!frameUrl) {
        return false;
    }
    return isTrustedNavigation(frameUrl);
}

function labIsOpen() {
    return Boolean(labWindow && !labWindow.isDestroyed());
}

function publishWorkstationState(extra = {}) {
    const payload = { ...workstationState, labOpen: labIsOpen(), ...extra };
    if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send('workstation-state', payload);
    }
    if (labWindow && !labWindow.isDestroyed()) {
        labWindow.webContents.send('workstation-state', payload);
        labWindow.webContents.send('lab-presentation', { enabled: Boolean(workstationState.presentation) });
    }
}

function placeBrowserWindow(win, displayId, fullscreen) {
    if (!win || win.isDestroyed()) {
        return { ok: false };
    }
    const displays = screen.getAllDisplays();
    const target = findDisplay(displays, displayId) || findDisplay(displays);
    const bounds = windowBoundsForDisplay(target, { fullscreen: false });
    if (!bounds) {
        return { ok: false };
    }
    if (win.isFullScreen()) {
        win.setFullScreen(false);
    }
    win.setBounds(bounds);
    if (fullscreen) {
        win.setFullScreen(true);
    }
    return { ok: true, displayId: target.id };
}

function recoverWorkstationWindows(reason) {
    const displays = screen.getAllDisplays();
    const recoverOne = (win, preferredDisplayId, fullscreen) => {
        if (!win || win.isDestroyed()) {
            return null;
        }
        return recoverWindowPlacement({
            displays,
            preferredDisplayId,
            windowBounds: win.getBounds(),
            fullscreen: fullscreen || win.isFullScreen(),
        });
    };
    const dashboard = recoverOne(mainWindow, workstationState.dashboardDisplayId, mainWindow && mainWindow.isFullScreen());
    if (dashboard && dashboard.ok && dashboard.recovered) {
        placeBrowserWindow(mainWindow, dashboard.displayId, false);
    }
    const lab = recoverOne(labWindow, workstationState.labDisplayId, workstationState.labFullscreen);
    if (lab && lab.ok && (lab.recovered || reason === 'display-added')) {
        placeBrowserWindow(labWindow, workstationState.labDisplayId || lab.displayId, workstationState.labFullscreen && !lab.recovered);
    }
    publishWorkstationState({
        recovered: Boolean((dashboard && dashboard.recovered) || (lab && lab.recovered)),
        reason: (lab && lab.reason) || (dashboard && dashboard.reason) || reason || 'stable',
        displays: listDisplays(displays),
    });
}

function closeLabWindow() {
    if (labWindow && !labWindow.isDestroyed()) {
        labWindow.close();
    }
    labWindow = null;
}

function createLabWindow() {
    if (labWindow && !labWindow.isDestroyed()) {
        placeBrowserWindow(labWindow, workstationState.labDisplayId, workstationState.labFullscreen);
        labWindow.show();
        return labWindow;
    }
    const displays = screen.getAllDisplays();
    const target = findDisplay(displays, workstationState.labDisplayId) || findDisplay(displays);
    const bounds = windowBoundsForDisplay(target, { fullscreen: false }) || { x: 80, y: 80, width: 1100, height: 720 };
    labWindow = new BrowserWindow({
        ...bounds,
        minWidth: 720,
        minHeight: 480,
        webPreferences: {
            preload: path.join(__dirname, 'lab_preload.js'),
            nodeIntegration: false,
            nodeIntegrationInWorker: false,
            nodeIntegrationInSubFrames: false,
            contextIsolation: true,
            sandbox: true,
            webSecurity: true,
            allowRunningInsecureContent: false,
        },
        backgroundColor: '#000000',
        frame: false,
        titleBarStyle: 'hidden',
        show: false,
        title: 'J.A.R.V.I.S. Engineering Display',
        icon: path.join(isPackaged(app) ? process.resourcesPath : path.join(__dirname, '..'), isPackaged(app) ? 'icon.png' : 'build/icon.png'),
    });
    attachNavigationGuards(labWindow);
    const loadPromise = isDev()
        ? labWindow.loadURL('http://localhost:5173/lab.html')
        : labWindow.loadFile(frontendPage(app, __dirname, 'lab.html'));
    loadPromise
        .then(() => {
            if (!labWindow || labWindow.isDestroyed()) {
                return;
            }
            labWindow.show();
            placeBrowserWindow(labWindow, workstationState.labDisplayId, workstationState.labFullscreen);
            publishWorkstationState();
        })
        .catch((err) => {
            diagnosticLog('error', `Engineering display failed to load: ${err.message}`);
        });
    labWindow.on('closed', () => {
        labWindow = null;
        publishWorkstationState({ labOpen: false });
    });
    return labWindow;
}

function applyWorkstationSettings(next) {
    workstationState = normalizeWorkstationSettings({ ...workstationState, ...next });
    if (!workstationState.enabled) {
        closeLabWindow();
        publishWorkstationState({ labOpen: false });
        return workstationState;
    }
    if (workstationState.dashboardDisplayId) {
        placeBrowserWindow(mainWindow, workstationState.dashboardDisplayId, mainWindow && mainWindow.isFullScreen());
    }
    const dedicated = Boolean(
        workstationState.labDisplayId
        && workstationState.dashboardDisplayId
        && workstationState.labDisplayId !== workstationState.dashboardDisplayId
    );
    if (dedicated) {
        workstationState.labFullscreen = true;
    }
    // Saved settings are replayed at every launch. They must not open the lab by themselves.
    if (labIsOpen() || mayOpenLab(workstationState, next)) {
        createLabWindow();
    }
    publishWorkstationState();
    return workstationState;
}

async function describeScreens() {
    const displays = screen.getAllDisplays();
    const sources = await desktopCapturer.getSources({
        types: ['screen', 'window'],
        thumbnailSize: { width: 1, height: 1 },
        fetchWindowIcons: false,
    });
    return sources.map((source) => {
        const display = displays.find((item) => String(item.id) === String(source.display_id));
        const kind = String(source.id).startsWith('window:') ? 'window' : 'screen';
        return {
            id: source.id,
            name: source.name || (kind === 'screen' ? 'Display' : 'Window'),
            kind,
            internal: Boolean(display && display.internal),
            label: (display && display.label) || '',
        };
    });
}

function isTrustedSender(event) {
    if (!mainWindow || event.sender !== mainWindow.webContents) {
        return false;
    }
    const frameUrl = event.senderFrame && event.senderFrame.url;
    if (!frameUrl) {
        return false;
    }
    return isTrustedNavigation(frameUrl);
}

function approvedPrinterUrl(rawUrl) {
    let parsed;
    try {
        parsed = new URL(rawUrl);
    } catch (err) {
        return null;
    }
    if (parsed.username || parsed.password || parsed.search || parsed.hash) {
        return null;
    }
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
        return null;
    }
    if (parsed.pathname !== '/' && parsed.pathname !== '') {
        return null;
    }
    if (parsed.port && parsed.port !== '80' && parsed.port !== '443') {
        return null;
    }
    const host = parsed.hostname.toLowerCase();
    if (!APPROVED_PRINTER_HOSTS.has(host)) {
        return null;
    }
    return parsed.toString();
}

function applicationRoots() {
    const home = app.getPath('home');
    return [
        '/Applications',
        '/System/Applications',
        '/System/Applications/Utilities',
        path.join(home, 'Applications'),
    ];
}

function scanApplications(roots) {
    const found = [];
    const seen = new Set();
    for (const root of roots) {
        let entries;
        let rootReal;
        try {
            entries = fs.readdirSync(root);
            rootReal = fs.realpathSync(root);
        } catch (err) {
            continue;
        }
        for (const entry of entries) {
            if (!entry.toLowerCase().endsWith('.app')) {
                continue;
            }
            const full = path.join(root, entry);
            let real;
            try {
                if (!fs.statSync(full).isDirectory()) {
                    continue;
                }
                real = fs.realpathSync(full);
            } catch (err) {
                continue;
            }
            if (real !== rootReal && !real.startsWith(rootReal + path.sep)) {
                continue;
            }
            if (!real.toLowerCase().endsWith('.app') || seen.has(real)) {
                continue;
            }
            seen.add(real);
            found.push({ name: entry.slice(0, -4), path: real });
        }
    }
    return found;
}

function runningApplicationPaths() {
    return new Promise((resolve) => {
        execFile('/usr/bin/lsappinfo', ['list'], { timeout: 2000, maxBuffer: 4 * 1024 * 1024 }, (err, stdout) => {
            if (err || !stdout) {
                resolve([]);
                return;
            }
            const found = [];
            const pattern = /bundle path="([^"]+\.app)"/gi;
            let match;
            while ((match = pattern.exec(stdout))) {
                try {
                    found.push(fs.realpathSync(match[1]));
                } catch (pathErr) {
                    found.push(match[1]);
                }
            }
            resolve(found);
        });
    });
}

function pythonWorkspace() {
    return path.join(__dirname, '..', 'projects', 'python');
}

function openPythonInThonny(appPath, filePath) {
    return new Promise((resolve, reject) => {
        execFile('/usr/bin/open', ['-a', appPath, filePath], { timeout: 10000 }, (err) => {
            if (err) {
                reject(err);
            } else {
                resolve();
            }
        });
    });
}

function openApplication(appPath) {
    return new Promise((resolve, reject) => {
        execFile('/usr/bin/open', [appPath], { timeout: 10000 }, (err) => {
            if (err) {
                reject(err);
            } else {
                resolve();
            }
        });
    });
}

function openInChrome(url) {
    const chrome = findChrome(scanApplications(applicationRoots()));
    const args = chrome ? chromeOpenArgs(chrome.path, url) : null;
    if (!args) {
        return Promise.resolve('chrome-missing');
    }
    return new Promise((resolve) => {
        execFile('/usr/bin/open', args, { timeout: 10000 }, (err) => {
            resolve(err ? 'failed' : 'opened');
        });
    });
}

function reportControlResult(result) {
    const body = JSON.stringify(result);
    return new Promise((resolve) => {
        const req = http.request({
            hostname: '127.0.0.1',
            port: BACKEND_PORT,
            path: '/control-result',
            method: 'POST',
            headers: {
                Authorization: `Bearer ${AUTH_TOKEN}`,
                'Content-Type': 'application/json',
                'Content-Length': Buffer.byteLength(body),
            },
        }, (res) => {
            res.resume();
            resolve(res.statusCode === 200);
        });
        req.on('error', () => resolve(false));
        req.write(body);
        req.end();
    });
}

function controlPayload(source) {
    const kind = ['website', 'application', 'folder', 'file', 'volume', 'mute', 'approve-folder', 'reveal-file', 'google-search', 'youtube-search', 'youtube-video', 'python-approve', 'python-open'].includes(source.kind)
        ? source.kind
        : '';
    const epoch = Number(source.epoch);
    const level = Number(source.level);
    const requestId = Number(source.request);
    return {
        epoch: Number.isInteger(epoch) ? epoch : -1,
        kind,
        level: Number.isInteger(level) ? level : -1,
        muted: source.muted === 'true' || source.muted === 'false' ? source.muted : '',
        name: typeof source.name === 'string' ? source.name : '',
        path: typeof source.path === 'string' ? source.path : '',
        request: Number.isInteger(requestId) ? requestId : -1,
        root: typeof source.root === 'string' ? source.root : '',
        text: typeof source.text === 'string' ? source.text : '',
        url: typeof source.url === 'string' ? source.url : '',
    };
}

function runOsascript(args) {
    return new Promise((resolve, reject) => {
        execFile('/usr/bin/osascript', args, { timeout: 8000 }, (err, stdout) => {
            if (err) {
                reject(err);
            } else {
                resolve(String(stdout || '').trim());
            }
        });
    });
}

async function readOutputVolume() {
    const text = await runOsascript([
        '-e', 'set o to output volume of (get volume settings)',
        '-e', 'set m to output muted of (get volume settings)',
        '-e', 'o & "," & m',
    ]);
    const match = text.match(/^(-?\d+),(true|false)$/i);
    if (!match) {
        return null;
    }
    const level = Number(match[1]);
    if (!Number.isInteger(level) || level < 0 || level > 100) {
        return null;
    }
    return { level, muted: match[2].toLowerCase() === 'true' };
}

function reportInputResult(result) {
    const body = JSON.stringify(result);
    return new Promise((resolve) => {
        const req = http.request({
            hostname: '127.0.0.1',
            port: BACKEND_PORT,
            path: '/input-result',
            method: 'POST',
            headers: {
                Authorization: `Bearer ${AUTH_TOKEN}`,
                'Content-Type': 'application/json',
                'Content-Length': Buffer.byteLength(body),
            },
        }, (res) => {
            res.resume();
            resolve(res.statusCode === 200);
        });
        req.on('error', () => resolve(false));
        req.write(body);
        req.end();
    });
}

function bundleIdentifier(appPath) {
    return new Promise((resolve) => {
        execFile('/usr/bin/defaults', ['read', path.join(appPath, 'Contents', 'Info.plist'), 'CFBundleIdentifier'], { timeout: 3000 }, (err, stdout) => {
            resolve(err ? '' : String(stdout || '').trim());
        });
    });
}

function inputHelperApp() {
    return path.join(nativeRoot(app, __dirname), 'JARVIS Beta Input.app');
}

function stopJarvisInputProcesses() {
    const helper = path.join(inputHelperApp(), 'Contents', 'MacOS', 'jarvis-input');
    execFile('/usr/bin/pkill', ['-f', helper], () => {});
}

function runInputHelper(body) {
    const appPath = inputHelperApp();
    const helper = path.join(appPath, 'Contents', 'MacOS', 'jarvis-input');
    return new Promise((resolve) => {
        if (!fs.existsSync(helper)) {
            console.error('[POINTER] JARVIS Beta Input helper is missing.');
            resolve({ ok: false, code: 'failed', detail: 'helper-missing' });
            return;
        }
        const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'jarvis-input-'));
        const files = {
            request: path.join(dir, 'request.json'),
            output: path.join(dir, 'output.json'),
            error: path.join(dir, 'error.txt'),
        };
        fs.writeFileSync(files.request, JSON.stringify(body), { mode: 0o600 });
        const ask = !inputAskedAccessibility;
        inputAskedAccessibility = true;
        // Launch Services must start the app. A direct spawn is a child of Electron,
        // and macOS then reports Accessibility as denied for the helper the user granted.
        const child = spawn('/usr/bin/open', helperLaunchArgs(appPath, files, ask), { stdio: 'ignore' });
        inputChild = child;
        let settled = false;
        const finish = (exitCode) => {
            if (settled) {
                return;
            }
            settled = true;
            if (inputChild === child) {
                inputChild = null;
            }
            let out = '';
            let err = '';
            try {
                out = fs.readFileSync(files.output, 'utf8');
            } catch (readErr) {
                out = '';
            }
            try {
                err = fs.readFileSync(files.error, 'utf8');
            } catch (readErr) {
                err = '';
            }
            fs.rmSync(dir, { recursive: true, force: true });
            const detail = err.trim().split('\n').slice(-4).join(' ').slice(0, 240);
            if (detail) {
                console.log(`[POINTER] helper ${detail}`);
            }
            if (inputCancelled) {
                resolve({ ok: false, code: 'cancelled', detail });
                return;
            }
            try {
                const parsed = JSON.parse(out);
                if (detail && !parsed.detail) {
                    parsed.detail = detail;
                }
                resolve(parsed);
            } catch (parseErr) {
                console.error(`[POINTER] helper output was not JSON. exit=${exitCode}`);
                resolve({ ok: false, code: 'failed', detail: detail || 'invalid-helper-output' });
            }
        };
        const timer = setTimeout(() => {
            child.kill('SIGKILL');
            stopJarvisInputProcesses();
            finish('timeout');
        }, 20000);
        child.on('close', (exitCode) => {
            clearTimeout(timer);
            finish(exitCode);
        });
    });
}

function activateApplication(appPath) {
    return new Promise((resolve) => {
        execFile('/usr/bin/open', ['-a', appPath], { timeout: 5000 }, () => resolve());
    });
}

function frontmostBundle() {
    return new Promise((resolve) => {
        execFile('/usr/bin/lsappinfo', ['front'], { timeout: 2000 }, (frontErr, frontOut) => {
            const asn = String(frontOut || '').trim();
            if (frontErr || !asn) {
                resolve('');
                return;
            }
            execFile('/usr/bin/lsappinfo', ['info', '-only', 'bundleid', asn], { timeout: 2000 }, (infoErr, infoOut) => {
                resolve(infoErr ? '' : bundleIdFromInfo(infoOut));
            });
        });
    });
}

async function waitForFrontmost(bundle, timeoutMs) {
    if (!bundle) {
        return false;
    }
    const deadline = Date.now() + (timeoutMs || 1200);
    while (Date.now() < deadline) {
        if (sameBundle(await frontmostBundle(), bundle)) {
            return true;
        }
        await delay(100);
    }
    return sameBundle(await frontmostBundle(), bundle);
}

async function bringApplicationForward(appPath, bundle) {
    for (let attempt = 1; attempt <= 5; attempt += 1) {
        await activateApplication(appPath);
        if (await waitForFrontmost(bundle, attempt === 1 ? 800 : 1200)) {
            console.log(`[FOCUS] front ${bundle} attempt=${attempt}`);
            return true;
        }
        console.log(`[FOCUS] waiting ${bundle || appPath} attempt=${attempt}`);
    }
    return false;
}

function inputSnapshot(generation) {
    return actionCurrent({
        granted: inputGranted,
        cancelled: inputCancelled,
        generation: inputGeneration,
    }, generation);
}

function abortInputActions() {
    inputGeneration += 1;
    visualUploadGranted = false;
    visualCaptures.clear();
    if (inputChild) {
        inputChild.kill('SIGKILL');
        inputChild = null;
    }
    stopJarvisInputProcesses();
}

function stopInputHelper() {
    inputCancelled = true;
    abortInputActions();
}

async function confirmInput(payload, liveTitle) {
    if (!mainWindow) {
        return false;
    }
    let message = '';
    let detail = '';
    if (payload.kind === 'type' && payload.preview === 'true') {
        message = `Enter this text in ${payload.name}?`;
        detail = shownText(payload.text);
    } else if (payload.kind === 'click' && (payload.confirm === 'true' || sensitiveLabel(liveTitle || payload.label))) {
        message = `Click “${liveTitle || payload.label}” in ${payload.name}?`;
        detail = 'This can change or leave the application. Deny leaves it untouched.';
    } else if (payload.kind === 'shortcut' && payload.shortcut === 'cmd+s') {
        message = `Save in ${payload.name}?`;
        detail = 'Saving can replace the current file.';
    }
    if (!message) {
        return true;
    }
    const choice = await dialog.showMessageBox(mainWindow, {
        type: 'question',
        buttons: ['Deny', 'Allow'],
        defaultId: 0,
        cancelId: 0,
        noLink: true,
        title: 'Advanced computer control',
        message,
        detail,
    });
    return choice.response === 1 && inputGranted && !inputCancelled;
}

function geometryRecord(parsed) {
    return {
        window: String(parsed.window || ''),
        title: String(parsed.title || ''),
        role: String(parsed.role || ''),
        x: Number(parsed.x),
        y: Number(parsed.y),
        w: Number(parsed.w),
        h: Number(parsed.h),
    };
}

async function ensurePointerBundle(name, bundle) {
    if (inputBundle && inputBundle !== bundle) {
        const choice = await dialog.showMessageBox(mainWindow, {
            type: 'question',
            buttons: ['Deny', 'Allow'],
            defaultId: 0,
            cancelId: 0,
            noLink: true,
            title: 'Advanced computer control',
            message: `Allow the pointer in ${name} instead?`,
            detail: 'The previous application stays untouched if you deny this.',
        });
        if (choice.response !== 1 || !inputGranted || inputCancelled) {
            return 'denied';
        }
    }
    if (!inputBundle || inputBundle !== bundle) {
        if (!inputBundle) {
            const choice = await dialog.showMessageBox(mainWindow, {
                type: 'question',
                buttons: ['Deny', 'Allow'],
                defaultId: 0,
                cancelId: 0,
                noLink: true,
                title: 'Advanced computer control',
                message: `Allow the pointer in ${name}?`,
                detail: 'Only that application’s front window can be used. Password fields, terminals, and running code stay off.',
            });
            if (choice.response !== 1 || !inputGranted || inputCancelled) {
                return 'denied';
            }
        }
        inputBundle = bundle;
    }
    return '';
}

async function askVisualUpload() {
    if (visualUploadGranted) {
        return true;
    }
    if (!mainWindow || inputCancelled) {
        return false;
    }
    const choice = await dialog.showMessageBox(mainWindow, {
        type: 'question',
        buttons: ['Deny', 'Allow'],
        defaultId: 0,
        cancelId: 0,
        noLink: true,
        title: 'Window screenshot',
        message: 'J.A.R.V.I.S. is asking to send one window screenshot to Gemini.',
        detail: 'This finds a control Accessibility did not expose. The image is not saved. Deny leaves the window untouched.',
    });
    visualUploadGranted = choice.response === 1 && inputGranted && !inputCancelled;
    return visualUploadGranted;
}

function previewTarget(image, box, message, generation) {
    return openTargetPreview({
        image,
        box,
        message,
        parent: mainWindow,
        stillAllowed: () => inputSnapshot(generation),
    });
}

async function captureWindowImage(record, appName) {
    const status = systemPreferences.getMediaAccessStatus('screen');
    let sources;
    try {
        sources = await desktopCapturer.getSources({
            types: ['screen', 'window'],
            thumbnailSize: { width: 2048, height: 2048 },
            fetchWindowIcons: false,
        });
    } catch (err) {
        console.log(`[POINTER] visual stage=sources status=${status} error=${err.message} exec=${process.execPath}`);
        return { ok: false, code: 'screen-recording', detail: status || 'sources-failed' };
    }
    const windows = sources.filter((item) => String(item.id || '').startsWith('window:'));
    const empty = windows.filter((item) => item.thumbnail.isEmpty()).length;
    const source = matchWindowSource(windows, record, appName, ownedWindows());
    console.log(
        `[POINTER] visual stage=sources status=${status} windows=${windows.length} empty=${empty} `
        + `wanted=${record.window || ''} matched=${source ? source.id : 'none'}`,
    );
    if (status !== 'granted' || (windows.length > 0 && empty === windows.length)) {
        return { ok: false, code: 'screen-recording', detail: status || 'empty' };
    }
    if (!source) {
        return { ok: false, code: 'failed', detail: 'window-not-listed' };
    }
    if (source.thumbnail.isEmpty()) {
        return { ok: false, code: 'failed', detail: 'empty-thumbnail' };
    }
    const size = source.thumbnail.getSize();
    const fitted = fitLongEdge(size.width, size.height, 1280);
    const image = (fitted.width === size.width && fitted.height === size.height)
        ? source.thumbnail
        : source.thumbnail.resize({ width: fitted.width, height: fitted.height, quality: 'best' });
    if (!aspectOk({ w: fitted.width, h: fitted.height }, record)) {
        console.log(
            `[POINTER] visual stage=aspect image=${fitted.width}x${fitted.height} `
            + `window=${record.w}x${record.h}`,
        );
        return { ok: false, code: 'rejected', detail: 'aspect' };
    }
    const display = screen.getDisplayMatching({
        x: record.x,
        y: record.y,
        width: Math.max(1, record.w),
        height: Math.max(1, record.h),
    });
    const screenSource = sources.find((item) => {
        return String(item.id || '').startsWith('screen:') && String(item.display_id || '') === String(display.id);
    });
    if (!screenSource) {
        console.log(`[POINTER] visual stage=place failed display=${display.id}`);
        return { ok: false, code: 'rejected', detail: 'display-not-listed' };
    }
    const placedPx = placeWindow(source.thumbnail, screenSource.thumbnail, {
        windowW: record.w,
        windowH: record.h,
        displayW: display.bounds.width,
        displayH: display.bounds.height,
        originX: record.x - display.bounds.x,
    });
    let place = null;
    if (placedPx) {
        const screenSize = screenSource.thumbnail.getSize();
        place = placementRect(placedPx, size, screenSize, display.bounds, record);
        console.log(
            `[POINTER] visual stage=place dx=${Math.round(place.dx)} dy=${Math.round(place.dy)} `
            + `sx=${placedPx.scaleX} sy=${placedPx.scaleY} score=${placedPx.score} retina=${display.scaleFactor}`,
        );
    } else {
        console.log('[POINTER] visual stage=place failed');
    }
    return {
        ok: true,
        image: image.toJPEG(80).toString('base64'),
        scale: display ? display.scaleFactor : 0,
        internal: display ? Boolean(display.internal) : false,
        place,
    };
}

function targetRect(live, place) {
    return {
        x: live.x + place.dx,
        y: live.y + place.dy,
        w: place.w,
        h: place.h,
    };
}

function delay(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

function isCalculator(name) {
    return String(name || '').toLowerCase() === 'calculator';
}

function readTextObservations(jpegBase64) {
    const source = path.join(__dirname, 'read_text.swift');
    const bin = path.join(os.tmpdir(), 'jarvis-beta-read-text');
    const stale = !fs.existsSync(bin) || fs.statSync(source).mtimeMs > fs.statSync(bin).mtimeMs;
    if (stale) {
        execFileSync('swiftc', ['-O', '-o', bin, source], { timeout: 60000 });
    }
    const file = path.join(os.tmpdir(), `jarvis-calc-${crypto.randomBytes(4).toString('hex')}.jpg`);
    fs.writeFileSync(file, Buffer.from(jpegBase64, 'base64'));
    try {
        const out = execFileSync(bin, [file], { timeout: 8000 });
        const parsed = JSON.parse(out.toString('utf8'));
        return Array.isArray(parsed) ? parsed : [];
    } finally {
        fs.rmSync(file, { force: true });
    }
}

async function readCalculatorDisplay(bundle, appPath, name) {
    const settled = await settleTarget(bundle, name, appPath);
    if (settled.code !== 'geometry') {
        return '';
    }
    const shot = await captureWindowImage(geometryRecord(settled), name);
    if (!shot.ok || !shot.image) {
        return '';
    }
    try {
        return calculatorDisplay(readTextObservations(shot.image));
    } catch (err) {
        console.log(`[POINTER] calculator display unread error=${err.message}`);
        return '';
    }
}

async function enterCalculator(bundle, appPath, payload) {
    const keys = calculatorKeys(payload.text);
    if (!keys.length) {
        return { code: 'rejected', detail: 'calculator-keys' };
    }
    if (!await bringApplicationForward(appPath, bundle)) {
        return { code: 'not-front', detail: 'focus-unconfirmed' };
    }
    let listed = await runInputHelper({ op: 'inspect', bundle });
    let elements = Array.isArray(listed.elements) ? listed.elements : [];
    if (listed.code !== 'listed') {
        return { code: listed.code || 'failed', detail: listed.detail || '' };
    }
    const clear = elements.find((item) => item && (item.title === 'All Clear' || item.title === 'Delete') && item.kind === 'button');
    if (clear) {
        if (!await bringApplicationForward(appPath, bundle)) {
            return { code: 'not-front', detail: 'focus-unconfirmed' };
        }
        listed = await runInputHelper({ op: 'inspect', bundle });
        elements = Array.isArray(listed.elements) ? listed.elements : [];
        if (listed.code !== 'listed') {
            return { code: listed.code || 'not-front', detail: listed.detail || '' };
        }
        const ready = elements.find((item) => item && (item.title === 'All Clear' || item.title === 'Delete') && item.kind === 'button');
        await delay(150);
        if (ready && ready.title === 'All Clear') {
            await runInputHelper({ op: 'click', bundle, element: ready.id });
        } else {
            for (let step = 0; step < 16; step += 1) {
                listed = await runInputHelper({ op: 'inspect', bundle });
                elements = Array.isArray(listed.elements) ? listed.elements : [];
                const again = elements.find((item) => item && (item.title === 'All Clear' || item.title === 'Delete') && item.kind === 'button');
                if (!again || again.title === 'All Clear') {
                    if (again && again.title === 'All Clear') {
                        await runInputHelper({ op: 'click', bundle, element: again.id });
                    }
                    break;
                }
                await runInputHelper({ op: 'click', bundle, element: again.id });
                await delay(80);
            }
        }
        await delay(120);
        listed = await runInputHelper({ op: 'inspect', bundle });
        elements = Array.isArray(listed.elements) ? listed.elements : [];
    }
    for (const title of keys) {
        if (!await bringApplicationForward(appPath, bundle)) {
            return { code: 'not-front', detail: 'focus-unconfirmed' };
        }
        listed = await runInputHelper({ op: 'inspect', bundle });
        elements = Array.isArray(listed.elements) ? listed.elements : [];
        if (listed.code !== 'listed') {
            return { code: listed.code || 'not-front', detail: listed.detail || '' };
        }
        const live = elements.find((item) => item && item.title === title && item.kind === 'button');
        if (!live) {
            return { code: 'rejected', detail: 'calculator-key-missing' };
        }
        await delay(150);
        const acted = await runInputHelper({
            op: 'click',
            bundle,
            element: live.id,
        });
        if (acted.code !== 'clicked') {
            return { code: acted.code || 'failed', detail: acted.detail || '' };
        }
        await delay(120);
    }
    const display = await readCalculatorDisplay(bundle, appPath, payload.name);
    const expected = expectedResult(payload.text);
    if (!display) {
        return { code: 'unverified', detail: 'display-unread' };
    }
    if (expected !== null && !displayMatches(display, expected)) {
        return { code: 'calculator-mismatch', detail: display };
    }
    return { code: 'entered', detail: display };
}

let windowListBin = '';

function ownedWindows() {
    const source = path.join(__dirname, 'list_windows.swift');
    const bin = path.join(os.tmpdir(), 'jarvis-beta-window-list');
    const stale = !fs.existsSync(bin)
        || fs.statSync(source).mtimeMs > fs.statSync(bin).mtimeMs;
    if (stale) {
        try {
            execFileSync('swiftc', ['-O', '-o', bin, source], { timeout: 60000 });
        } catch (err) {
            console.log(`[POINTER] visual stage=windows error=${err.message}`);
            return [];
        }
    }
    windowListBin = bin;
    try {
        const out = execFileSync(windowListBin, { timeout: 3000 });
        const parsed = JSON.parse(out.toString('utf8'));
        return Array.isArray(parsed) ? parsed : [];
    } catch (err) {
        console.log(`[POINTER] visual stage=windows error=${err.message}`);
        return [];
    }
}

async function settleTarget(bundle, label, appPath) {
    let last = { code: 'not-front' };
    for (let attempt = 1; attempt <= 6; attempt += 1) {
        if (!await bringApplicationForward(appPath, bundle)) {
            last = { code: 'not-front', detail: 'focus-unconfirmed' };
            console.log(`[POINTER] visual stage=front attempt=${attempt} code=not-front`);
            continue;
        }
        await delay(attempt === 1 ? 150 : 250);
        const first = await runInputHelper({ op: 'geometry', bundle, label });
        if (first.code === 'not-running') {
            console.log(`[POINTER] visual stage=launch attempt=${attempt}`);
            continue;
        }
        if (first.code === 'dialog') {
            console.log(`[POINTER] visual stage=dialog attempt=${attempt}`);
            return first;
        }
        if (first.code !== 'geometry') {
            last = first;
            console.log(`[POINTER] visual stage=front attempt=${attempt} code=${first.code || 'none'}`);
            continue;
        }
        const second = await runInputHelper({ op: 'geometry', bundle, label });
        if (second.code === 'dialog') {
            console.log(`[POINTER] visual stage=dialog attempt=${attempt}`);
            return second;
        }
        if (second.code !== 'geometry') {
            last = second;
            continue;
        }
        if (boundsFresh(geometryRecord(first), geometryRecord(second))) {
            console.log(`[POINTER] visual stage=settled attempt=${attempt} window=${second.window}`);
            return second;
        }
        last = second;
        console.log(`[POINTER] visual stage=moving attempt=${attempt} window=${second.window}`);
    }
    console.log(`[POINTER] visual stage=settle-failed code=${last.code || 'none'}`);
    return settleFailure(last);
}

function sizeChanged(before, after) {
    return ['w', 'h'].some((key) => Math.abs(Number(before[key]) - Number(after[key])) > 8);
}

async function performVisual(request) {
    const source = request || {};
    const payload = visualPayload(source);
    const generation = inputGeneration;
    const base = { request: payload.request, elements: [] };
    if (!inputGranted || payload.epoch !== inputEpoch || payload.request < 0 || !payload.kind) {
        return { ...base, code: 'unauthorized' };
    }
    if (!verifyVisual(payload, source.signature, AUTH_TOKEN)) {
        return { ...base, code: 'unauthorized' };
    }
    if (!inputSnapshot(generation) || blockedApplication(payload.name)) {
        return { ...base, code: inputSnapshot(generation) ? 'blocked' : 'cancelled' };
    }
    if (isSafariTarget(payload.name, '')) {
        return { ...base, code: 'use-chrome' };
    }
    const chosen = chooseApplication(payload.name, scanApplications(applicationRoots()));
    if (chosen.code !== 'ready') {
        return { ...base, code: chosen.code };
    }
    const bundle = await bundleIdentifier(chosen.app.path);
    if (!bundle) {
        return { ...base, code: 'blocked' };
    }
    const bundleChoice = await ensurePointerBundle(payload.name, bundle);
    if (bundleChoice) {
        return { ...base, code: bundleChoice };
    }
    if (payload.kind === 'see') {
        const parsed = await settleTarget(bundle, payload.label, chosen.app.path);
        if (parsed.code !== 'geometry') {
            return { ...base, code: parsed.code || 'failed', detail: parsed.detail || '' };
        }
        const record = geometryRecord(parsed);
        if (unexpectedDialog(record.title, record.role, payload.label)) {
            return { ...base, code: 'dialog' };
        }
        const shot = await captureWindowImage(record, payload.name);
        if (!shot.ok) {
            return { ...base, code: shot.code || 'failed', detail: shot.detail || '' };
        }
        console.log(`[POINTER] visual stage=upload-ask ${payload.name}`);
        const allowed = await askVisualUpload();
        if (!inputSnapshot(generation)) {
            return { ...base, code: 'cancelled' };
        }
        if (!allowed || !inputGranted) {
            return { ...base, code: 'upload-denied' };
        }
        const capture = crypto.randomBytes(8).toString('hex');
        visualCaptures.set(capture, { record, image: shot.image, name: payload.name, at: Date.now(), place: shot.place });
        console.log(`[POINTER] visual see ${payload.name} scale=${shot.scale} internal=${shot.internal} window=${record.window}`);
        return { ...base, code: 'captured', capture, image: shot.image };
    }
    const stored = visualCaptures.get(payload.capture);
    visualCaptures.delete(payload.capture);
    if (!stored || stored.name !== payload.name || Date.now() - stored.at > 20000) {
        return { ...base, code: 'stale' };
    }
    const box = { x: payload.x, y: payload.y, w: payload.w, h: payload.h };
    const action = payload.text ? 'type' : 'click';
    if (payload.text && textProvenance(payload.source, payload.text, payload.preview)) {
        return { ...base, code: 'rejected', detail: 'provenance' };
    }
    if (!allowVisual(payload.name, action, payload.region, payload.cues, box, payload.label)) {
        return { ...base, code: 'ambiguous', detail: 'target' };
    }
    let current = await settleTarget(bundle, payload.label, chosen.app.path);
    if (current.code !== 'geometry') {
        return { ...base, code: current.code || 'stale', detail: current.detail || '' };
    }
    let live = geometryRecord(current);
    if (!inputSnapshot(generation)) {
        return { ...base, code: 'cancelled' };
    }
    if (unexpectedDialog(live.title, live.role, payload.label)) {
        return { ...base, code: 'dialog' };
    }
    if (!sameWindow(stored.record, live)) {
        return { ...base, code: 'stale' };
    }
    if (sizeChanged(stored.record, live)) {
        return { ...base, code: 'resized' };
    }
    if (!stored.place) {
        return { ...base, code: 'rejected', detail: 'unplaced' };
    }
    let point = mapTarget(box, targetRect(live, stored.place));
    if (!pointInside(point, live)) {
        return { ...base, code: 'rejected', detail: 'outside-window' };
    }
    console.log(`[POINTER] visual stage=preview ${payload.name}`);
    const previewOk = await previewTarget(
        stored.image,
        box,
        `Allow this target in ${payload.name}? Box x=${box.x} y=${box.y} w=${box.w} h=${box.h}. Nothing is clicked until you allow it.`,
        generation,
    );
    if (!inputSnapshot(generation)) {
        return { ...base, code: 'cancelled' };
    }
    if (!previewOk) {
        return { ...base, code: 'denied' };
    }
    if (payload.preview === 'true') {
        const textOk = await confirmInput({ ...payload, kind: 'type' }, '');
        if (!inputSnapshot(generation)) {
            return { ...base, code: 'cancelled' };
        }
        if (!textOk) {
            return { ...base, code: 'denied' };
        }
    }
    console.log(`[POINTER] visual stage=restore ${payload.name}`);
    current = await settleTarget(bundle, payload.label, chosen.app.path);
    if (current.code === 'dialog') {
        return { ...base, code: 'dialog' };
    }
    if (current.code !== 'geometry') {
        return { ...base, code: 'stale' };
    }
    live = geometryRecord(current);
    if (!inputSnapshot(generation)) {
        return { ...base, code: 'cancelled' };
    }
    if (unexpectedDialog(live.title, live.role, payload.label)) {
        return { ...base, code: 'dialog' };
    }
    if (!sameWindow(stored.record, live)) {
        return { ...base, code: 'stale' };
    }
    if (sizeChanged(stored.record, live)) {
        return { ...base, code: 'resized' };
    }
    const fresh = await runInputHelper({ op: 'geometry', bundle, label: payload.label });
    if (!inputSnapshot(generation)) {
        return { ...base, code: 'cancelled' };
    }
    if (fresh.code === 'dialog') {
        return { ...base, code: 'dialog' };
    }
    if (fresh.code !== 'geometry') {
        return { ...base, code: 'stale', detail: fresh.code || '' };
    }
    live = geometryRecord(fresh);
    if (fileOpenPanel(live.title, live.role) && payload.text) {
        return { ...base, code: 'open-panel' };
    }
    if (unexpectedDialog(live.title, live.role, payload.label)) {
        return { ...base, code: 'dialog' };
    }
    if (!sameWindow(stored.record, live) || sizeChanged(stored.record, live)) {
        return { ...base, code: sizeChanged(stored.record, live) ? 'resized' : 'stale' };
    }
    point = mapTarget(box, targetRect(live, stored.place));
    if (!pointInside(point, live) || !inputSnapshot(generation)) {
        return { ...base, code: inputSnapshot(generation) ? 'rejected' : 'cancelled', detail: 'outside-window' };
    }
    if (isCalculator(payload.name) && payload.text) {
        const typed = await enterCalculator(bundle, chosen.app.path, payload);
        return { ...base, code: typed.code || 'failed', detail: typed.detail || '' };
    }
    const acted = await runInputHelper({
        op: 'point',
        bundle,
        x: point.x,
        y: point.y,
        text: payload.text,
        label: payload.label,
    });
    console.log(`[POINTER] visual aim ${payload.name} -> ${acted.code || 'failed'}`);
    if (acted.code !== 'sent') {
        return { ...base, code: acted.code || 'failed', detail: acted.detail || '' };
    }
    const after = await settleTarget(bundle, payload.label, chosen.app.path);
    if (after.code === 'dialog') {
        return { ...base, code: 'dialog' };
    }
    if (after.code !== 'geometry') {
        return { ...base, code: 'unverified', detail: after.code || '' };
    }
    const check = geometryRecord(after);
    const stayed = check.window === live.window
        && ['x', 'y', 'w', 'h'].every((key) => Math.abs(check[key] - live[key]) <= 40);
    if (!stayed) {
        return { ...base, code: 'unverified', detail: 'moved' };
    }
    const verified = await captureWindowImage(check, payload.name);
    if (!verified.ok || !visualUploadGranted) {
        return { ...base, code: 'unverified' };
    }
    return { ...base, code: 'sent', image: verified.image };
}

async function performInput(request) {
    const source = request || {};
    const payload = inputPayload(source);
    const generation = inputGeneration;
    const base = { request: payload.request, elements: [] };
    if (!inputGranted || payload.epoch !== inputEpoch || payload.request < 0) {
        return { ...base, code: 'unauthorized' };
    }
    if (!verifyInput(payload, source.signature, AUTH_TOKEN) || payload.epoch !== inputEpoch) {
        return { ...base, code: 'unauthorized' };
    }
    if (!inputSnapshot(generation)) {
        return { ...base, code: 'cancelled' };
    }
    const problem = actionError(payload);
    if (problem) {
        return { ...base, code: problem };
    }
    if (isSafariTarget(payload.name, '')) {
        return { ...base, code: 'use-chrome' };
    }
    const chosen = chooseApplication(payload.name, scanApplications(applicationRoots()));
    if (chosen.code !== 'ready') {
        return { ...base, code: chosen.code, choices: chosen.choices || '' };
    }
    const bundle = await bundleIdentifier(chosen.app.path);
    if (!bundle || blockedApplication(payload.name)) {
        return { ...base, code: 'blocked' };
    }
    if (inputBundle && inputBundle !== bundle) {
        const choice = await dialog.showMessageBox(mainWindow, {
            type: 'question',
            buttons: ['Deny', 'Allow'],
            defaultId: 0,
            cancelId: 0,
            noLink: true,
            title: 'Advanced computer control',
            message: `Allow the pointer in ${payload.name} instead?`,
            detail: 'The previous application stays untouched if you deny this.',
        });
        if (choice.response !== 1 || !inputGranted || inputCancelled) {
            return { ...base, code: 'denied' };
        }
        inputBundle = bundle;
    }
    if (!inputBundle) {
        const choice = await dialog.showMessageBox(mainWindow, {
            type: 'question',
            buttons: ['Deny', 'Allow'],
            defaultId: 0,
            cancelId: 0,
            noLink: true,
            title: 'Advanced computer control',
            message: `Allow the pointer in ${payload.name}?`,
            detail: 'Only that application’s front window can be used. Password fields, terminals, and running code stay off.',
        });
        if (choice.response !== 1 || !inputGranted || inputCancelled) {
            return { ...base, code: 'denied' };
        }
        inputBundle = bundle;
    }
    let listed = { code: 'not-front' };
    for (let attempt = 1; attempt <= 4; attempt += 1) {
        if (attempt > 1 || needsReactivate(listed.code)) {
            if (!await bringApplicationForward(chosen.app.path, bundle)) {
                listed = { code: 'not-front', detail: 'focus-unconfirmed' };
                console.log(`[POINTER] stage=front attempt=${attempt} code=not-front`);
                continue;
            }
        }
        listed = await runInputHelper({ op: 'inspect', bundle });
        if (focusConfirmed(listed.code) || listed.code === 'blocked' || (listed.code === 'not-running' && attempt === 4)) {
            break;
        }
        console.log(`[POINTER] stage=front attempt=${attempt} code=${listed.code || 'none'}`);
    }
    const elements = Array.isArray(listed.elements) ? listed.elements : [];
    console.log(`[POINTER] ${payload.kind} ${payload.name} -> ${listed.code || 'failed'} controls=${elements.length}`);
    if (listed.code !== 'listed') {
        return { ...base, code: listed.code || 'failed', detail: listed.detail || '', elements };
    }
    const listedWindow = await runInputHelper({ op: 'geometry', bundle, label: payload.label || payload.name });
    const listedPanel = fileOpenPanel(listedWindow.title, listedWindow.role);
    if (!listedPanel && (listedWindow.code === 'dialog' || unexpectedDialog(listedWindow.title, listedWindow.role, payload.label || ''))) {
        return { ...base, code: 'dialog', elements };
    }
    if (listedPanel && payload.kind === 'type') {
        return { ...base, code: 'open-panel', elements };
    }
    if (payload.kind === 'inspect') {
        return { ...base, code: 'listed', elements };
    }
    if (isCalculator(payload.name) && payload.kind === 'type') {
        const allowed = await confirmInput({ ...payload, confirm: source.confirm === true || source.confirm === 'true' ? 'true' : 'false' }, '');
        if (!allowed || !inputGranted || inputCancelled || payload.epoch !== inputEpoch) {
            return { ...base, code: inputCancelled ? 'cancelled' : 'denied' };
        }
        const typed = await enterCalculator(bundle, chosen.app.path, payload);
        return { ...base, code: typed.code || 'failed', detail: typed.detail || '' };
    }
    const live = elements.find((item) => item && item.id === payload.element);
    if ((payload.kind === 'click' || payload.kind === 'type' || payload.kind === 'move') && !live) {
        return { ...base, code: 'rejected', detail: 'element-not-in-window', elements };
    }
    if (payload.kind === 'click' && !elementMatches(payload.label, live)) {
        return { ...base, code: 'rejected', detail: 'label-did-not-match', elements };
    }
    if (listedPanel && payload.kind === 'click' && !openPanelClickAllowed(live.title || payload.label)) {
        return { ...base, code: 'dialog', elements };
    }
    if (live && (live.kind === 'secure' || live.kind === 'shell') && payload.kind !== 'move') {
        return { ...base, code: live.kind, elements };
    }
    const allowed = await confirmInput({ ...payload, confirm: source.confirm === true || source.confirm === 'true' ? 'true' : 'false' }, live ? live.title : '');
    if (!allowed || !inputGranted || inputCancelled || payload.epoch !== inputEpoch) {
        return { ...base, code: inputCancelled ? 'cancelled' : 'denied' };
    }
    let front = { code: 'not-front' };
    for (let attempt = 1; attempt <= 4; attempt += 1) {
        if (!await bringApplicationForward(chosen.app.path, bundle)) {
            front = { code: 'not-front', detail: 'focus-unconfirmed' };
            console.log(`[POINTER] stage=restore attempt=${attempt} code=not-front`);
            continue;
        }
        front = await runInputHelper({ op: 'inspect', bundle });
        if (focusConfirmed(front.code)) {
            break;
        }
        console.log(`[POINTER] stage=restore attempt=${attempt} code=${front.code || 'none'}`);
    }
    if (front.code !== 'listed') {
        return { ...base, code: front.code || 'failed', detail: front.detail || '' };
    }
    const frontWindow = await runInputHelper({ op: 'geometry', bundle, label: payload.label || payload.name });
    const frontPanel = fileOpenPanel(frontWindow.title, frontWindow.role);
    if (!frontPanel && (frontWindow.code === 'dialog' || unexpectedDialog(frontWindow.title, frontWindow.role, payload.label || ''))) {
        return { ...base, code: 'dialog' };
    }
    if (frontPanel && payload.kind === 'type') {
        return { ...base, code: 'open-panel' };
    }
    if (frontPanel && payload.kind === 'click' && !openPanelClickAllowed((live && live.title) || payload.label)) {
        return { ...base, code: 'dialog' };
    }
    if (live) {
        const still = (Array.isArray(front.elements) ? front.elements : []).find((item) => item && item.id === payload.element);
        if (!still) {
            return { ...base, code: 'rejected', detail: 'element-not-in-window' };
        }
    }
    if (!inputSnapshot(generation) || payload.epoch !== inputEpoch) {
        return { ...base, code: inputSnapshot(generation) ? 'unauthorized' : 'cancelled' };
    }
    const acted = await runInputHelper({
        op: payload.kind === 'type' ? 'type' : payload.kind,
        bundle,
        element: payload.element,
        text: payload.kind === 'type' ? payload.text : '',
        shortcut: payload.shortcut,
        direction: payload.direction,
    });
    console.log(`[POINTER] ${payload.kind} ${payload.name} action -> ${acted.code || 'failed'}`);
    if (isCalculator(payload.name) && acted.code === 'clicked') {
        await delay(120);
        const display = await readCalculatorDisplay(bundle, chosen.app.path, payload.name);
        const expected = expectedResult(payload.label || '');
        if (!display) {
            return { ...base, code: 'unverified', detail: 'display-unread' };
        }
        if (expected !== null && !displayMatches(display, expected)) {
            return { ...base, code: 'calculator-mismatch', detail: display };
        }
        return { ...base, code: 'clicked', detail: display };
    }
    return {
        ...base,
        code: acted.code || 'failed',
        detail: acted.detail || '',
        elements: payload.kind === 'inspect' ? elements : [],
    };
}

function stillAuthorized(epoch) {
    return computerControlGranted && epoch === controlEpoch;
}

async function performComputerLaunch(request) {
    const source = request || {};
    const payload = controlPayload(source);
    const base = { request: payload.request };
    if (!Number.isInteger(payload.request) || payload.request < 0 || !stillAuthorized(payload.epoch)) {
        return { ...base, code: 'unauthorized' };
    }
    if (!verifyLaunch(payload, source.signature, AUTH_TOKEN) || !stillAuthorized(payload.epoch)) {
        return { ...base, code: 'unauthorized' };
    }
    if (payload.kind === 'volume' || payload.kind === 'mute') {
        if (!stillAuthorized(payload.epoch)) {
            return { ...base, code: 'unauthorized' };
        }
        if (payload.kind === 'mute' && payload.muted !== 'true' && payload.muted !== 'false') {
            return { ...base, code: 'rejected' };
        }
        try {
            if (payload.kind === 'volume') {
                if (payload.level < 0 || payload.level > 100) {
                    return { ...base, code: 'rejected' };
                }
                await runOsascript([
                    '-e', 'on run argv',
                    '-e', 'set volume output volume (item 1 of argv as integer)',
                    '-e', 'end run',
                    String(payload.level),
                ]);
            } else {
                await runOsascript([
                    '-e', 'on run argv',
                    '-e', 'set volume output muted (item 1 of argv is "true")',
                    '-e', 'end run',
                    payload.muted,
                ]);
            }
            if (!stillAuthorized(payload.epoch)) {
                return { ...base, code: 'unauthorized' };
            }
            const heard = await readOutputVolume();
            if (!heard) {
                return { ...base, code: 'unconfirmed' };
            }
            return { ...base, code: 'volume', level: heard.level, muted: heard.muted ? 'true' : 'false' };
        } catch (err) {
            console.error('Volume was not changed:', err.message);
            return { ...base, code: 'failed' };
        }
    }
    if (payload.kind === 'approve-folder') {
        const home = app.getPath('home');
        const exportFolder = exportModelsFolder(home);
        let approved = confinedFolder(payload.path, home);
        if (!approved && exportFolder) {
            try {
                const payloadReal = fs.existsSync(payload.path) ? fs.realpathSync(payload.path) : path.resolve(payload.path);
                const exportReal = fs.existsSync(exportFolder) ? fs.realpathSync(exportFolder) : path.resolve(exportFolder);
                if (payloadReal === exportReal) {
                    approved = exportFolder;
                }
            } catch (err) {
                approved = null;
            }
        }
        if (!approved || !stillAuthorized(payload.epoch)) {
            return { ...base, code: 'rejected' };
        }
        if (!mainWindow) {
            return { ...base, code: 'failed' };
        }
        const choice = await dialog.showMessageBox(mainWindow, {
            type: 'question',
            buttons: ['Deny', 'Allow'],
            defaultId: 0,
            cancelId: 0,
            noLink: true,
            title: 'Folder access',
            message: `J.A.R.V.I.S. is asking to use “${payload.name}”.`,
            detail: payload.path,
        });
        if (choice.response !== 1 || !stillAuthorized(payload.epoch)) {
            return { ...base, code: 'denied' };
        }
        return { ...base, code: 'approved' };
    }
    if (payload.kind === 'folder') {
        const folder = confinedFolder(payload.path, app.getPath('home'));
        if (!folder || !stillAuthorized(payload.epoch)) {
            return { ...base, code: 'rejected' };
        }
        try {
            await openApplication(folder);
            return { ...base, code: 'opened' };
        } catch (err) {
            console.error('Folder did not open:', err.message);
            return { ...base, code: 'failed' };
        }
    }
    if (payload.kind === 'python-approve') {
        const code = typeof payload.text === 'string' ? payload.text : '';
        if (!payload.name || !code || code.length > 12000 || code.includes('\0') || !stillAuthorized(payload.epoch)) {
            return { ...base, code: 'rejected' };
        }
        if (!mainWindow) {
            return { ...base, code: 'failed' };
        }
        const choice = await dialog.showMessageBox(mainWindow, {
            type: 'question',
            buttons: ['Deny', 'Allow'],
            defaultId: 0,
            cancelId: 0,
            noLink: true,
            title: 'Python file',
            message: `Save ${payload.name} and open it in Thonny?`,
            detail: code,
        });
        if (choice.response !== 1 || !stillAuthorized(payload.epoch)) {
            return { ...base, code: 'denied' };
        }
        return { ...base, code: 'approved' };
    }
    if (payload.kind === 'python-open') {
        let workspace = '';
        try {
            workspace = fs.realpathSync(pythonWorkspace());
        } catch (err) {
            return { ...base, code: 'rejected' };
        }
        const file = confinedPythonFile(workspace, payload.path);
        if (!file || file !== payload.path || payload.root !== workspace || !stillAuthorized(payload.epoch)) {
            return { ...base, code: 'rejected' };
        }
        const chosen = chooseApplication('Thonny', scanApplications(applicationRoots()));
        if (chosen.code !== 'ready') {
            return { ...base, code: chosen.code, choices: chosen.choices || '' };
        }
        try {
            await openPythonInThonny(chosen.app.path, file);
            return { ...base, code: 'opened' };
        } catch (err) {
            console.error('Python file did not open:', err.message);
            return { ...base, code: 'failed' };
        }
    }
    if (payload.kind === 'reveal-file') {
        const file = confinedExportFile(payload.root, payload.path, app.getPath('home'));
        let requested = '';
        try {
            requested = fs.realpathSync(payload.path);
        } catch (err) {
            requested = '';
        }
        if (!file || file !== requested || !stillAuthorized(payload.epoch)) {
            return { ...base, code: 'rejected' };
        }
        try {
            shell.showItemInFolder(file);
            return { ...base, code: 'opened' };
        } catch (err) {
            console.error('Exported file was not shown:', err.message);
            return { ...base, code: 'failed' };
        }
    }
    if (payload.kind === 'file') {
        const file = confinedDocument(payload.root, payload.path, app.getPath('home'));
        if (!file || file !== payload.path || !stillAuthorized(payload.epoch)) {
            return { ...base, code: 'rejected' };
        }
        try {
            await openApplication(file);
            return { ...base, code: 'opened' };
        } catch (err) {
            console.error('File did not open:', err.message);
            return { ...base, code: 'failed' };
        }
    }
    if (payload.kind === 'google-search' || payload.kind === 'youtube-search' || payload.kind === 'youtube-video') {
        const url = validateMediaUrl(payload.kind, payload.url);
        if (!url || url !== payload.url || !stillAuthorized(payload.epoch)) {
            return { ...base, code: 'rejected' };
        }
        try {
            const code = await openInChrome(url);
            return { ...base, code };
        } catch (err) {
            console.error('Search did not open:', err.message);
            return { ...base, code: 'failed' };
        }
    }
    if (payload.kind === 'website') {
        const url = validateWebsite(payload.url);
        if (!url || url !== payload.url) {
            return { ...base, code: 'rejected' };
        }
        try {
            const code = await openInChrome(url);
            return { ...base, code };
        } catch (err) {
            console.error('Website did not open:', err.message);
            return { ...base, code: 'failed' };
        }
    }
    const chosen = chooseApplication(payload.name, scanApplications(applicationRoots()));
    if (chosen.code !== 'ready') {
        return { ...base, code: chosen.code, choices: chosen.choices || '' };
    }
    const appPath = chosen.app.path;
    const running = new Set(await runningApplicationPaths());
    const choice = launchChoice(appPath, running, launchInflight);
    if (choice === 'duplicate') {
        return { ...base, code: 'duplicate' };
    }
    if (!stillAuthorized(payload.epoch)) {
        return { ...base, code: 'unauthorized' };
    }
    launchInflight.add(appPath);
    try {
        if (!stillAuthorized(payload.epoch)) {
            return { ...base, code: 'unauthorized' };
        }
        await openApplication(appPath);
        const bundle = await bundleIdentifier(appPath);
        const focused = bundle
            ? (sameBundle(await frontmostBundle(), bundle) || await bringApplicationForward(appPath, bundle))
            : false;
        const code = launchFocusCode(choice === 'already-open', focused);
        console.log(`[CONTROL] ${payload.name} ${code} front=${focused ? bundle : 'unconfirmed'}`);
        return { ...base, code };
    } catch (err) {
        console.error('Application did not open:', err.message);
        return { ...base, code: 'failed' };
    } finally {
        launchInflight.delete(appPath);
    }
}

function resolveJarvisPython() {
    const bundled = bundledPython(app, __dirname);
    if (bundled) {
        return bundled;
    }
    if (isPackaged(app)) {
        return null;
    }
    const explicit = process.env.JARVIS_PYTHON;
    if (explicit && fs.existsSync(explicit)) {
        return explicit;
    }

    if (process.env.CONDA_DEFAULT_ENV === 'jarvis' && process.env.CONDA_PREFIX) {
        const active = path.join(process.env.CONDA_PREFIX, 'bin', 'python');
        if (fs.existsSync(active)) {
            return active;
        }
    }

    const candidates = [];
    if (process.env.CONDA_EXE) {
        candidates.push(path.resolve(path.dirname(process.env.CONDA_EXE), '../envs/jarvis/bin/python'));
    }

    const home = process.env.HOME || '';
    candidates.push(
        path.join(home, 'miniconda3/envs/jarvis/bin/python'),
        path.join(home, 'anaconda3/envs/jarvis/bin/python'),
        path.join(home, 'miniforge3/envs/jarvis/bin/python'),
        path.join(home, 'mambaforge/envs/jarvis/bin/python'),
        path.join(home, 'opt/anaconda3/envs/jarvis/bin/python'),
        '/opt/homebrew/Caskroom/miniconda/base/envs/jarvis/bin/python',
        '/opt/homebrew/anaconda3/envs/jarvis/bin/python',
        '/usr/local/anaconda3/envs/jarvis/bin/python',
    );

    return candidates.find((candidate) => fs.existsSync(candidate)) || null;
}

function installSessionGuards() {
    const ses = session.defaultSession;
    const backendFilter = { urls: [`http://127.0.0.1:${BACKEND_PORT}/*`, `http://localhost:${BACKEND_PORT}/*`] };
    const contentSecurityPolicy = buildContentSecurityPolicy({ frameAncestors: true, packaged: isPackaged(app) });

    ses.webRequest.onHeadersReceived((details, callback) => {
        const previewDocument = /^http:\/\/(localhost|127\.0\.0\.1):8642\/code-preview\//.test(details.url || '');
        const responseHeaders = {
            ...details.responseHeaders,
            'Content-Security-Policy': [previewDocument
                ? `default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; frame-ancestors ${isPackaged(app) ? 'file:' : 'http://localhost:5173 http://127.0.0.1:5173'}`
                : contentSecurityPolicy],
        };
        callback({ responseHeaders });
    });

    // Attach the launch secret in the main process so page scripts never see it.
    ses.webRequest.onBeforeSendHeaders(backendFilter, (details, callback) => {
        const requestHeaders = { ...details.requestHeaders, Authorization: `Bearer ${AUTH_TOKEN}` };
        callback({ requestHeaders });
    });

    ses.setPermissionCheckHandler((webContents, permission) => {
        if (!mainWindow || webContents !== mainWindow.webContents) {
            return false;
        }
        if (!isTrustedNavigation(webContents.getURL())) {
            return false;
        }
        return MEDIA_PERMISSIONS.has(permission) && grantedMedia.has(permission);
    });

    ses.setPermissionRequestHandler(async (webContents, permission, callback) => {
        try {
            const trusted = mainWindow
                && webContents === mainWindow.webContents
                && isTrustedNavigation(webContents.getURL());
            if (!trusted || !MEDIA_PERMISSIONS.has(permission)) {
                callback(false);
                return;
            }
            const choice = await dialog.showMessageBox(mainWindow, {
                type: 'question',
                buttons: ['Deny', 'Allow'],
                defaultId: 0,
                cancelId: 0,
                noLink: true,
                title: 'Camera and microphone',
                message: `J.A.R.V.I.S. is asking to use ${permission}.`,
                detail: 'Choose Allow only if you want voice or camera vision. macOS may ask again before the device turns on.',
            });
            const allowed = choice.response === 1;
            if (allowed) {
                grantedMedia.add(permission);
            }
            callback(allowed);
        } catch (err) {
            console.error('Permission prompt failed:', err.message);
            callback(false);
        }
    });
}

async function installAuthCookie() {
    const base = {
        name: AUTH_COOKIE,
        value: AUTH_TOKEN,
        httpOnly: true,
        secure: false,
        sameSite: 'lax',
        path: '/',
    };
    await session.defaultSession.cookies.set({ ...base, url: `http://localhost:${BACKEND_PORT}/` });
    await session.defaultSession.cookies.set({ ...base, url: `http://127.0.0.1:${BACKEND_PORT}/` });
}

function registerIpc() {
    ipcMain.on('window-minimize', (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return;
        }
        mainWindow.minimize();
    });

    ipcMain.on('window-maximize', (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return;
        }
        if (mainWindow.isMaximized()) {
            mainWindow.unmaximize();
        } else {
            mainWindow.maximize();
        }
    });

    ipcMain.on('window-close', (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return;
        }
        mainWindow.close();
    });

    ipcMain.handle('display-list', (event) => {
        if (!isTrustedSender(event)) {
            return { ok: false, displays: [] };
        }
        return {
            ok: true,
            displays: screen.getAllDisplays().map((display) => ({
                id: String(display.id),
                label: display.label || (display.internal ? 'Built-in display' : 'External display'),
                internal: Boolean(display.internal),
                bounds: display.bounds,
            })),
        };
    });

    ipcMain.handle('window-move-display', (event, displayId) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return { ok: false };
        }
        const displays = screen.getAllDisplays();
        const current = screen.getDisplayMatching(mainWindow.getBounds());
        const target = displays.find((display) => String(display.id) === String(displayId))
            || displays.find((display) => display.id !== current.id)
            || current;
        const area = target.workArea || target.bounds;
        mainWindow.setBounds({
            x: area.x,
            y: area.y,
            width: Math.max(960, area.width),
            height: Math.max(640, area.height),
        });
        return { ok: true, displayId: String(target.id) };
    });

    ipcMain.handle('window-fullscreen', (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return { ok: false };
        }
        mainWindow.setFullScreen(!mainWindow.isFullScreen());
        mainWindow.webContents.send('window-fullscreen-state', { fullscreen: mainWindow.isFullScreen() });
        return { ok: true, fullscreen: mainWindow.isFullScreen() };
    });

    ipcMain.handle('workstation-get', (event) => {
        if (!isTrustedSender(event)) {
            return { ok: false };
        }
        return {
            ok: true,
            ...workstationState,
            labOpen: Boolean(labWindow && !labWindow.isDestroyed()),
            displays: listDisplays(screen.getAllDisplays()),
        };
    });

    ipcMain.handle('workstation-set', (event, payload) => {
        if (!isTrustedSender(event)) {
            return { ok: false };
        }
        const next = applyWorkstationSettings(payload || {});
        return { ok: true, ...next, labOpen: Boolean(labWindow && !labWindow.isDestroyed()), displays: listDisplays(screen.getAllDisplays()) };
    });

    ipcMain.handle('lab-open', (event) => {
        if (!isTrustedSender(event)) {
            return { ok: false };
        }
        workstationState = normalizeWorkstationSettings({ ...workstationState, enabled: true });
        createLabWindow();
        publishWorkstationState({ labOpen: true });
        return { ok: true };
    });

    ipcMain.handle('lab-close', (event) => {
        if (!isTrustedSender(event) && !isTrustedLabSender(event)) {
            return { ok: false };
        }
        closeLabWindow();
        publishWorkstationState({ labOpen: false });
        return { ok: true };
    });

    ipcMain.handle('lab-presentation-toggle', (event) => {
        if (!isTrustedSender(event) && !isTrustedLabSender(event)) {
            return { ok: false };
        }
        workstationState = normalizeWorkstationSettings({
            ...workstationState,
            presentation: !workstationState.presentation,
        });
        publishWorkstationState();
        return { ok: true, presentation: workstationState.presentation };
    });

    ipcMain.handle('lab-fullscreen', (event) => {
        if (!isTrustedLabSender(event) || !labWindow) {
            return { ok: false };
        }
        labWindow.setFullScreen(!labWindow.isFullScreen());
        return { ok: true, fullscreen: labWindow.isFullScreen() };
    });

    ipcMain.handle('lab-control', (event, payload) => {
        if (!isTrustedSender(event)) {
            return { ok: false };
        }
        const control = hardwareControlEvent(payload && payload.action, payload && payload.source);
        if (!control.ok) {
            return control;
        }
        if (control.action === 'open_lab') {
            workstationState = normalizeWorkstationSettings({ ...workstationState, enabled: true });
            createLabWindow();
        }
        if (control.action === 'presentation_on' || control.action === 'presentation_off') {
            workstationState = normalizeWorkstationSettings({
                ...workstationState,
                presentation: control.action === 'presentation_on',
            });
            publishWorkstationState();
        }
        if (labWindow && !labWindow.isDestroyed()) {
            if (control.action === 'rotate_left') {
                labWindow.webContents.send('lab-cad-control', { type: 'rotate', radians: -0.18 });
            } else if (control.action === 'rotate_right') {
                labWindow.webContents.send('lab-cad-control', { type: 'rotate', radians: 0.18 });
            } else if (control.action === 'zoom_in') {
                labWindow.webContents.send('lab-cad-control', { type: 'zoom', scale: 1.08 });
            } else if (control.action === 'zoom_out') {
                labWindow.webContents.send('lab-cad-control', { type: 'zoom', scale: 0.92 });
            } else if (control.action === 'inspect') {
                labWindow.webContents.send('lab-cad-control', { type: 'inspect' });
            }
        }
        return control;
    });

    ipcMain.handle('screen-grant', async (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        const choice = await dialog.showMessageBox(mainWindow, {
            type: 'question',
            buttons: ['Deny', 'Allow'],
            defaultId: 0,
            cancelId: 0,
            noLink: true,
            title: 'Screen sharing',
            message: 'J.A.R.V.I.S. is asking to see your screen.',
            detail: 'Allow only if you want a screenshot of a display or window sent when you ask. macOS may also ask for Screen Recording. Nothing is saved to disk.',
        });
        if (choice.response !== 1) {
            screenGranted = false;
            return { ok: false, reason: 'denied' };
        }
        screenGranted = true;
        try {
            return { ok: true, sources: await describeScreens() };
        } catch (err) {
            screenGranted = false;
            console.error('Screen sources were not available:', err.message);
            return { ok: false, reason: 'permission' };
        }
    });

    ipcMain.handle('screen-revoke', (event) => {
        if (!isTrustedSender(event)) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        screenGranted = false;
        return { ok: true };
    });

    ipcMain.handle('screen-list', async (event) => {
        if (!isTrustedSender(event) || !screenGranted) {
            return { ok: false, reason: 'unauthorized', sources: [] };
        }
        return { ok: true, sources: await describeScreens() };
    });

    ipcMain.handle('screen-target', (event, targetId) => {
        if (!isTrustedSender(event)) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        screenTargetId = String(targetId || 'built-in');
        return { ok: true, target: screenTargetId };
    });

    ipcMain.handle('screen-capture', async (event, hint) => {
        if (!isTrustedSender(event) || !screenGranted) {
            return { ok: false, reason: 'unauthorized' };
        }
        try {
            const described = await describeScreens();
            const chosen = chooseSource(described, hint, screenTargetId);
            if (!chosen) {
                return { ok: false, reason: 'no-match' };
            }
            const sources = await desktopCapturer.getSources({
                types: ['screen', 'window'],
                thumbnailSize: { width: 2048, height: 2048 },
                fetchWindowIcons: false,
            });
            const source = sources.find((item) => item.id === chosen.id);
            if (!source || source.thumbnail.isEmpty()) {
                return { ok: false, reason: 'empty' };
            }
            const size = source.thumbnail.getSize();
            const fitted = fitLongEdge(size.width, size.height, 2048);
            const image = (fitted.width === size.width && fitted.height === size.height)
                ? source.thumbnail
                : source.thumbnail.resize({ width: fitted.width, height: fitted.height, quality: 'best' });
            const jpeg = image.toJPEG(92);
            return {
                ok: true,
                image: jpeg.toString('base64'),
                bytes: jpeg.length,
                id: chosen.id,
                name: chosen.name,
                kind: chosen.kind,
                internal: Boolean(chosen.internal),
            };
        } catch (err) {
            console.error('Screen capture failed:', err.message);
            return { ok: false, reason: 'failed' };
        }
    });

    ipcMain.handle('control-grant', async (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        if (computerControlGranted) {
            return { ok: true, epoch: controlEpoch };
        }
        if (controlPromptOpen) {
            return { ok: false, reason: 'busy' };
        }
        controlPromptOpen = true;
        try {
            const choice = await dialog.showMessageBox(mainWindow, {
                type: 'question',
                buttons: ['Deny', 'Allow'],
                defaultId: 0,
                cancelId: 0,
                noLink: true,
                title: 'Computer control',
                message: 'J.A.R.V.I.S. is asking to open applications and websites.',
                detail: 'Allow only for this session, and only for apps and sites you name. She cannot click, type, download, buy, delete files, or use the terminal. Say “stop controlling my computer” to turn this off.',
            });
            computerControlGranted = choice.response === 1;
            return {
                ok: computerControlGranted,
                epoch: controlEpoch,
                reason: computerControlGranted ? 'allowed' : 'denied',
            };
        } catch (err) {
            console.error('Computer-control prompt failed:', err.message);
            computerControlGranted = false;
            return { ok: false, reason: 'denied' };
        } finally {
            controlPromptOpen = false;
        }
    });

    ipcMain.handle('blender-grant', async (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        if (blenderControlGranted) {
            return { ok: true };
        }
        if (blenderPromptOpen) {
            return { ok: false, reason: 'busy' };
        }
        blenderPromptOpen = true;
        try {
            const choice = await dialog.showMessageBox(mainWindow, {
                type: 'question',
                buttons: ['Deny', 'Allow'],
                defaultId: 0,
                cancelId: 0,
                noLink: true,
                title: 'Blender control',
                message: 'J.A.R.V.I.S. is asking to control Blender through the trusted local bridge.',
                detail: 'Allow only for this session. The bridge stays on this Mac, uses validated operations, and does not run model-written Python. Existing scenes and unsaved work are left in place. Say “stop using Blender” to turn this off.',
            });
            blenderControlGranted = choice.response === 1;
            return {
                ok: blenderControlGranted,
                reason: blenderControlGranted ? 'allowed' : 'denied',
            };
        } catch (err) {
            console.error('Blender-control prompt failed:', err.message);
            blenderControlGranted = false;
            return { ok: false, reason: 'denied' };
        } finally {
            blenderPromptOpen = false;
        }
    });

    ipcMain.handle('blender-revoke', (event) => {
        if (!isTrustedSender(event)) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        blenderControlGranted = false;
        return { ok: true };
    });

    ipcMain.handle('code-grant', async (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        if (codeControlGranted) {
            return { ok: true };
        }
        if (codePromptOpen) {
            return { ok: false, reason: 'busy' };
        }
        codePromptOpen = true;
        try {
            const choice = await dialog.showMessageBox(mainWindow, {
                type: 'question',
                buttons: ['Deny', 'Allow'],
                defaultId: 0,
                cancelId: 0,
                noLink: true,
                title: 'Coding access',
                message: 'J.A.R.V.I.S. is asking to read one coding project.',
                detail: 'Allow only for this session. Access stays read-only. You will choose one project folder. Credentials, .env files, and private keys stay blocked. Say “stop using the coding workspace” to turn this off.',
            });
            codeControlGranted = choice.response === 1;
            return {
                ok: codeControlGranted,
                reason: codeControlGranted ? 'allowed' : 'denied',
            };
        } catch (err) {
            console.error('Coding-access prompt failed:', err.message);
            codeControlGranted = false;
            return { ok: false, reason: 'denied' };
        } finally {
            codePromptOpen = false;
        }
    });

    ipcMain.handle('code-revoke', (event) => {
        if (!isTrustedSender(event)) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        codeControlGranted = false;
        codeWriteGranted = false;
        codeRunGranted = false;
        return { ok: true };
    });

    ipcMain.handle('code-write-grant', async (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        if (!codeControlGranted) {
            return { ok: false, reason: 'denied' };
        }
        if (codeWriteGranted) {
            return { ok: true };
        }
        if (codeWritePromptOpen) {
            return { ok: false, reason: 'busy' };
        }
        codeWritePromptOpen = true;
        try {
            const choice = await dialog.showMessageBox(mainWindow, {
                type: 'question',
                buttons: ['Deny', 'Allow'],
                defaultId: 0,
                cancelId: 0,
                noLink: true,
                title: 'Code writing',
                message: 'J.A.R.V.I.S. is asking to propose source changes in the active coding project.',
                detail: 'Allow only for this session. Each change set still needs your approval of the exact preview. JARVIS will not run the code, install packages, delete files, or change Git. Say “stop writing code” to turn this off.',
            });
            codeWriteGranted = choice.response === 1;
            return {
                ok: codeWriteGranted,
                reason: codeWriteGranted ? 'allowed' : 'denied',
            };
        } catch (err) {
            console.error('Code-writing prompt failed:', err.message);
            codeWriteGranted = false;
            return { ok: false, reason: 'denied' };
        } finally {
            codeWritePromptOpen = false;
        }
    });

    ipcMain.handle('code-write-revoke', (event) => {
        if (!isTrustedSender(event)) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        codeWriteGranted = false;
        return { ok: true };
    });

    ipcMain.handle('code-run-grant', async (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        if (!codeControlGranted) {
            return { ok: false, reason: 'denied' };
        }
        if (codeRunGranted) {
            return { ok: true };
        }
        if (codeRunPromptOpen) {
            return { ok: false, reason: 'busy' };
        }
        codeRunPromptOpen = true;
        try {
            const choice = await dialog.showMessageBox(mainWindow, {
                type: 'question',
                buttons: ['Deny', 'Allow'],
                defaultId: 0,
                cancelId: 0,
                noLink: true,
                title: 'Code execution',
                message: 'J.A.R.V.I.S. is asking to run programs from the active coding project.',
                detail: 'Allow only for this session. Each run still needs your approval of the exact command and source snapshot. Programs run in an isolated sandbox with no network. JARVIS will not install packages, open a terminal, or change this application. Say “stop running code” to turn this off.',
            });
            codeRunGranted = choice.response === 1;
            return {
                ok: codeRunGranted,
                reason: codeRunGranted ? 'allowed' : 'denied',
            };
        } catch (err) {
            console.error('Code-execution prompt failed:', err.message);
            codeRunGranted = false;
            return { ok: false, reason: 'denied' };
        } finally {
            codeRunPromptOpen = false;
        }
    });

    ipcMain.handle('code-run-revoke', (event) => {
        if (!isTrustedSender(event)) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        codeRunGranted = false;
        return { ok: true };
    });

    ipcMain.handle('code-pick-folder', async (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        if (!codeControlGranted) {
            return { ok: false, reason: 'denied' };
        }
        if (codePickerOpen) {
            return { ok: false, reason: 'busy' };
        }
        codePickerOpen = true;
        try {
            const choice = await dialog.showOpenDialog(mainWindow, {
                title: 'Select a coding project',
                message: 'Choose one project folder. JARVIS can read it. It cannot change files.',
                properties: ['openDirectory'],
            });
            if (choice.canceled || !choice.filePaths || !choice.filePaths[0]) {
                return { ok: false, reason: 'cancelled' };
            }
            return { ok: true, path: choice.filePaths[0] };
        } catch (err) {
            console.error('Coding-project picker failed:', err.message);
            return { ok: false, reason: 'failed' };
        } finally {
            codePickerOpen = false;
        }
    });

    ipcMain.handle('print-grant', async (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        if (printControlGranted) {
            return { ok: true };
        }
        if (printPromptOpen) {
            return { ok: false, reason: 'busy' };
        }
        printPromptOpen = true;
        try {
            const choice = await dialog.showMessageBox(mainWindow, {
                type: 'question',
                buttons: ['Deny', 'Allow'],
                defaultId: 0,
                cancelId: 0,
                noLink: true,
                title: 'Print control',
                message: 'J.A.R.V.I.S. is asking to prepare prints and use the printer dashboard.',
                detail: 'Allow only for this session. Starting a print needs a separate final approval. Say “stop using the printer” to turn this off.',
            });
            printControlGranted = choice.response === 1;
            return {
                ok: printControlGranted,
                reason: printControlGranted ? 'allowed' : 'denied',
            };
        } catch (err) {
            console.error('Print-control prompt failed:', err.message);
            printControlGranted = false;
            return { ok: false, reason: 'denied' };
        } finally {
            printPromptOpen = false;
        }
    });

    ipcMain.handle('print-revoke', (event) => {
        if (!isTrustedSender(event)) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        printControlGranted = false;
        printerConnectGranted = false;
        return { ok: true };
    });

    ipcMain.handle('printer-connect-grant', async (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        if (!printControlGranted) {
            return { ok: false, reason: 'print-off' };
        }
        if (printerConnectGranted) {
            return { ok: true };
        }
        if (printerConnectPromptOpen) {
            return { ok: false, reason: 'busy' };
        }
        printerConnectPromptOpen = true;
        try {
            const choice = await dialog.showMessageBox(mainWindow, {
                type: 'question',
                buttons: ['Deny', 'Allow'],
                defaultId: 0,
                cancelId: 0,
                noLink: true,
                title: 'Printer connection',
                message: 'J.A.R.V.I.S. is asking to read the P2S status on your local network.',
                detail: 'Allow only for this session. This connection reads status. Starting a print needs a separate final approval.',
            });
            printerConnectGranted = choice.response === 1;
            return {
                ok: printerConnectGranted,
                reason: printerConnectGranted ? 'allowed' : 'denied',
            };
        } catch (err) {
            console.error('Printer-connect prompt failed:', err.message);
            printerConnectGranted = false;
            return { ok: false, reason: 'denied' };
        } finally {
            printerConnectPromptOpen = false;
        }
    });

    ipcMain.handle('bambu-connect-import', async (event, payload) => {
        if (!isTrustedSender(event)) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        if (!printControlGranted) {
            return { ok: false, reason: 'print-off' };
        }
        if (!connectInstalled()) {
            return { ok: false, reason: 'connect-missing' };
        }
        const url = approvedImportUrl(path.join(__dirname, '..'), payload);
        if (!url) {
            return { ok: false, reason: 'path-rejected' };
        }
        const code = await new Promise((resolve) => {
            execFile('/usr/bin/open', [url], { timeout: 10000 }, (err) => {
                resolve(err ? 'open-failed' : 'opened');
            });
        });
        return code === 'opened' ? { ok: true, started: false } : { ok: false, reason: code };
    });

    ipcMain.handle('bambu-connect-open', async (event) => {
        if (!isTrustedSender(event)) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        if (!printControlGranted) {
            return { ok: false, reason: 'print-off' };
        }
        if (!connectInstalled()) {
            return { ok: false, reason: 'connect-missing' };
        }
        const code = await new Promise((resolve) => {
            execFile('/usr/bin/open', ['-a', CONNECT_APP], { timeout: 10000 }, (err) => {
                resolve(err ? 'open-failed' : 'opened');
            });
        });
        return code === 'opened' ? { ok: true } : { ok: false, reason: code };
    });

    ipcMain.handle('print-start-grant', async (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        if (!printControlGranted) {
            return { ok: false, reason: 'print-off' };
        }
        if (printStartPromptOpen) {
            return { ok: false, reason: 'busy' };
        }
        printStartPromptOpen = true;
        try {
            const choice = await dialog.showMessageBox(mainWindow, {
                type: 'question',
                buttons: ['Deny', 'Allow'],
                defaultId: 0,
                cancelId: 0,
                noLink: true,
                title: 'Start print',
                message: 'J.A.R.V.I.S. is asking to start a print on the P2S.',
                detail: 'Allow only for this one job. Deny keeps the printer idle. The first supervised print still waits for your explicit approval.',
            });
            return {
                ok: choice.response === 1,
                reason: choice.response === 1 ? 'allowed' : 'denied',
            };
        } catch (err) {
            console.error('Print-start prompt failed:', err.message);
            return { ok: false, reason: 'denied' };
        } finally {
            printStartPromptOpen = false;
        }
    });

    ipcMain.handle('control-revoke', (event) => {
        if (!isTrustedSender(event)) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        if (computerControlGranted) {
            controlEpoch += 1;
        }
        computerControlGranted = false;
        launchInflight.clear();
        return { ok: true, epoch: controlEpoch };
    });

    ipcMain.handle('input-grant', async (event) => {
        if (!isTrustedSender(event) || !mainWindow) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        if (inputGranted) {
            return { ok: true, epoch: inputEpoch };
        }
        if (inputPromptOpen) {
            return { ok: false, reason: 'busy' };
        }
        inputPromptOpen = true;
        try {
            const choice = await dialog.showMessageBox(mainWindow, {
                type: 'question',
                buttons: ['Deny', 'Allow'],
                defaultId: 0,
                cancelId: 0,
                noLink: true,
                title: 'Advanced computer control',
                message: 'J.A.R.V.I.S. is asking to move the pointer, click, scroll, and type.',
                detail: 'Allow only for this session. Each application is confirmed separately. She cannot enter passwords, use a terminal, buy anything, or run code. Say “stop using the pointer” to turn this off. macOS must allow Accessibility for JARVIS Beta Input.app.',
            });
            inputGranted = choice.response === 1;
            if (inputGranted) {
                inputGeneration += 1;
                inputCancelled = false;
            }
            return {
                ok: inputGranted,
                epoch: inputEpoch,
                reason: inputGranted ? 'allowed' : 'denied',
            };
        } catch (err) {
            console.error('Advanced-control prompt failed:', err.message);
            inputGranted = false;
            return { ok: false, reason: 'denied' };
        } finally {
            inputPromptOpen = false;
        }
    });

    ipcMain.handle('input-revoke', (event) => {
        if (!isTrustedSender(event)) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        stopInputHelper();
        if (inputGranted) {
            inputEpoch += 1;
        }
        inputGranted = false;
        inputBundle = '';
        visualUploadGranted = false;
        visualCaptures.clear();
        return { ok: true, epoch: inputEpoch };
    });

    ipcMain.handle('input-cancel', (event) => {
        if (!isTrustedSender(event)) {
            return { ok: false, reason: 'untrusted-sender' };
        }
        abortInputActions();
        inputCancelled = false;
        return { ok: true };
    });

    ipcMain.handle('visual-act', async (event, request) => {
        if (!isTrustedSender(event)) {
            return { ok: false, code: 'unauthorized' };
        }
        const result = await performVisual(request || {});
        let reported = await reportInputResult(result);
        if (!reported) {
            reported = await reportInputResult(result);
        }
        if (!reported) {
            console.error('The visual pointer result did not reach the backend.');
        }
        return { ok: reported, code: result.code || 'failed' };
    });

    ipcMain.handle('input-act', async (event, request) => {
        if (!isTrustedSender(event)) {
            return { ok: false, code: 'unauthorized' };
        }
        const result = await performInput(request || {});
        let reported = await reportInputResult(result);
        if (!reported) {
            reported = await reportInputResult(result);
        }
        if (!reported) {
            console.error('The pointer result did not reach the backend.');
        }
        return result;
    });

    ipcMain.handle('control-launch', async (event, request) => {
        if (!isTrustedSender(event)) {
            return { ok: false, code: 'unauthorized' };
        }
        const result = await performComputerLaunch(request || {});
        let reported = await reportControlResult(result);
        if (!reported) {
            reported = await reportControlResult(result);
        }
        if (!reported) {
            console.error('The launch result did not reach the backend.');
        }
        return result;
    });

    ipcMain.handle('open-public-page', async (event, rawUrl) => {
        if (!isTrustedSender(event)) {
            return { ok: false, error: 'untrusted-sender' };
        }
        const target = validateWebsite(typeof rawUrl === 'string' ? rawUrl : '');
        if (!target) {
            return { ok: false, error: 'rejected' };
        }
        const code = await openInChrome(target);
        return code === 'opened' ? { ok: true } : { ok: false, error: code };
    });

    ipcMain.handle('open-printer', async (event, rawUrl) => {
        if (!isTrustedSender(event)) {
            return { ok: false, error: 'untrusted-sender' };
        }
        const target = approvedPrinterUrl(rawUrl);
        if (!target) {
            return { ok: false, error: 'printer-not-approved' };
        }
        const code = await openInChrome(target);
        return code === 'opened' ? { ok: true } : { ok: false, error: code };
    });
}

function attachNavigationGuards(win) {
    const block = (event, targetUrl) => {
        if (!isTrustedNavigation(targetUrl)) {
            event.preventDefault();
        }
    };
    win.webContents.on('will-navigate', block);
    win.webContents.on('will-redirect', block);
    win.webContents.on('will-attach-webview', (event) => {
        event.preventDefault();
    });
    win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
}

function createWindow() {
    const work = screen.getPrimaryDisplay().workArea;
    const width = Math.min(work.width, Math.max(1100, Math.round(work.width * 0.92)));
    const height = Math.min(work.height, Math.max(720, Math.round(work.height * 0.92)));
    mainWindow = new BrowserWindow({
        x: work.x + Math.max(0, Math.round((work.width - width) / 2)),
        y: work.y + Math.max(0, Math.round((work.height - height) / 2)),
        width,
        height,
        minWidth: 960,
        minHeight: 640,
        webPreferences: {
            preload: path.join(__dirname, 'preload.js'),
            nodeIntegration: false,
            nodeIntegrationInWorker: false,
            nodeIntegrationInSubFrames: false,
            contextIsolation: true,
            sandbox: true,
            webSecurity: true,
            allowRunningInsecureContent: false,
        },
        backgroundColor: '#000000',
        frame: false,
        titleBarStyle: 'hidden',
        show: false,
        title: 'J.A.R.V.I.S.',
        icon: path.join(isPackaged(app) ? process.resourcesPath : path.join(__dirname, '..'), isPackaged(app) ? 'icon.png' : 'build/icon.png'),
    });

    attachNavigationGuards(mainWindow);

    mainWindow.webContents.on('console-message', (_event, _level, message) => {
        const text = String(message || '');
        if (/api[_-]?key|authorization|bearer |jarvis_auth|AIza/i.test(text)) {
            return;
        }
        diagnosticLog('info', `[renderer] ${text.slice(0, 500)}`);
    });

    const publishWindowMetrics = () => {
        if (!mainWindow || mainWindow.isDestroyed()) {
            return;
        }
        const bounds = mainWindow.getContentBounds();
        const payload = {
            width: bounds.width,
            height: bounds.height,
            fullscreen: mainWindow.isFullScreen(),
            maximized: mainWindow.isMaximized(),
        };
        mainWindow.webContents.send('window-content-bounds', payload);
        mainWindow.webContents.send('window-fullscreen-state', { fullscreen: payload.fullscreen });
    };
    mainWindow.on('enter-full-screen', publishWindowMetrics);
    mainWindow.on('leave-full-screen', publishWindowMetrics);
    mainWindow.on('maximize', publishWindowMetrics);
    mainWindow.on('unmaximize', publishWindowMetrics);
    mainWindow.on('resize', publishWindowMetrics);
    mainWindow.webContents.on('did-finish-load', publishWindowMetrics);

    const loadFrontend = (retries = 3) => {
        const loadPromise = isDev()
            ? mainWindow.loadURL('http://localhost:5173')
            : mainWindow.loadFile(frontendIndex(app, __dirname));

        loadPromise
            .then(() => {
                console.log('Frontend loaded successfully!');
                windowWasShown = true;
                mainWindow.show();
                if (isDev()) {
                    mainWindow.webContents.openDevTools();
                }
            })
            .catch((err) => {
                console.error(`Failed to load frontend: ${err.message}`);
                if (retries > 0) {
                    console.log(`Retrying in 1 second... (${retries} retries left)`);
                    setTimeout(() => loadFrontend(retries - 1), 1000);
                } else {
                    console.error('Failed to load frontend after all retries. Keeping window open.');
                    windowWasShown = true;
                    mainWindow.show();
                }
            });
    };

    loadFrontend();

    mainWindow.on('closed', () => {
        closeLabWindow();
        mainWindow = null;
    });
}

function writeAuthFile() {
    const directory = isPackaged(app) ? packagedDataDir() : app.getPath('userData');
    fs.mkdirSync(directory, { recursive: true });
    authFilePath = path.join(directory, 'jarvis-launch-auth');
    fs.writeFileSync(authFilePath, AUTH_TOKEN, { encoding: 'utf8', mode: 0o600 });
    fs.chmodSync(authFilePath, 0o600);
}

function removeAuthFile() {
    if (!authFilePath) {
        return;
    }
    try {
        fs.unlinkSync(authFilePath);
    } catch (err) {
        console.error('Failed to remove the launch auth file:', err.message);
    }
}

let backendRestarts = 0;
let appQuitting = false;
let geminiKeyFile = null;
let firstRunWindow = null;

function reportExternalIntegrations() {
    const checks = [
        ['Google Chrome', '/Applications/Google Chrome.app'],
        ['Blender', '/Applications/Blender.app'],
        ['Bambu Studio', '/Applications/BambuStudio.app'],
        ['Bambu Connect', '/Applications/Bambu Connect.app'],
        ['sandbox-exec', '/usr/bin/sandbox-exec'],
        ['JARVIS Beta Input helper', inputHelperApp()],
        ['voice processing helper', path.join(nativeRoot(app, __dirname), 'jarvis-voice-processing')],
    ];
    for (const [name, target] of checks) {
        if (!fs.existsSync(target)) {
            diagnosticLog('error', `${name} was not found at ${target}. That integration is unavailable.`);
        }
    }
}

function isolatedPackagedData() {
    return Boolean(String(process.env.JARVIS_DATA_DIR || '').trim());
}

function persistGeminiKey(dataDir, key) {
    const trimmed = String(key || '').trim();
    if (!trimmed) {
        return false;
    }
    saveGeminiKey(safeStorage, dataDir, trimmed);
    geminiKeyFile = path.join(dataDir, 'jarvis-gemini-key');
    writeSecretFile(geminiKeyFile, trimmed);
    return true;
}

function isFirstRunSender(event) {
    if (!firstRunWindow || firstRunWindow.isDestroyed() || event.sender !== firstRunWindow.webContents) {
        return false;
    }
    const frameUrl = event.senderFrame && event.senderFrame.url;
    if (!frameUrl) {
        return false;
    }
    try {
        const parsed = new URL(frameUrl);
        if (parsed.protocol !== 'file:') {
            return false;
        }
        return path.resolve(decodeURIComponent(parsed.pathname)) === path.join(__dirname, 'first_run_key.html');
    } catch (err) {
        return false;
    }
}

function promptForGeminiKey() {
    return new Promise((resolve) => {
        firstRunWindow = new BrowserWindow({
            width: 520,
            height: 340,
            resizable: false,
            minimizable: false,
            maximizable: false,
            fullscreenable: false,
            title: `${APP_NAME} setup`,
            backgroundColor: '#05080d',
            webPreferences: {
                preload: path.join(__dirname, 'first_run_preload.js'),
                contextIsolation: true,
                nodeIntegration: false,
                sandbox: true,
            },
        });
        attachNavigationGuards(firstRunWindow);
        let settled = false;
        const finish = (value) => {
            if (settled) {
                return;
            }
            settled = true;
            ipcMain.removeHandler('first-run-gemini-key');
            ipcMain.removeHandler('first-run-gemini-cancel');
            if (firstRunWindow && !firstRunWindow.isDestroyed()) {
                firstRunWindow.close();
            }
            firstRunWindow = null;
            resolve(value);
        };
        ipcMain.handle('first-run-gemini-key', (event, rawKey) => {
            if (!isFirstRunSender(event)) {
                return { ok: false, error: 'untrusted-sender' };
            }
            const key = String(rawKey || '').trim();
            if (!key) {
                return { ok: false, error: 'Enter a Gemini API key to continue.' };
            }
            finish(key);
            return { ok: true };
        });
        ipcMain.handle('first-run-gemini-cancel', (event) => {
            if (!isFirstRunSender(event)) {
                return { ok: false, error: 'untrusted-sender' };
            }
            finish('');
            return { ok: true };
        });
        firstRunWindow.on('closed', () => {
            if (firstRunWindow) {
                finish('');
            }
        });
        firstRunWindow.loadFile(path.join(__dirname, 'first_run_key.html'));
    });
}

function preparePackagedData() {
    if (!isPackaged(app)) {
        return;
    }
    const dataDir = packagedDataDir();
    fs.mkdirSync(dataDir, { recursive: true, mode: 0o700 });
    let key = loadGeminiKey(safeStorage, dataDir);
    if (!key && isolatedPackagedData()) {
        key = String(process.env.JARVIS_ISOLATED_GEMINI_KEY || '').trim();
        if (key) {
            saveGeminiKey(safeStorage, dataDir, key);
        }
    }
    geminiKeyFile = path.join(dataDir, 'jarvis-gemini-key');
    if (key) {
        writeSecretFile(geminiKeyFile, key);
    }
}

async function ensurePackagedGeminiKey() {
    if (!isPackaged(app)) {
        return true;
    }
    const dataDir = packagedDataDir();
    if (geminiKeyFile && fs.existsSync(geminiKeyFile)) {
        const existing = fs.readFileSync(geminiKeyFile, 'utf8').trim();
        if (existing) {
            return true;
        }
    }
    const key = await promptForGeminiKey();
    if (!key) {
        return false;
    }
    return persistGeminiKey(dataDir, key);
}

function startPythonBackend() {
    const scriptPath = path.join(backendRoot(app, __dirname), 'server.py');
    const pythonPath = resolveJarvisPython();
    if (!pythonPath) {
        diagnosticLog('error', 'The bundled or jarvis Python runtime was not found. Refusing to start a different Python.');
        return false;
    }

    const dataDir = isPackaged(app) ? packagedDataDir() : backendRoot(app, __dirname);
    const childEnv = {
        ...process.env,
        JARVIS_AUTH_FILE: authFilePath,
        PYTHONNOUSERSITE: '1',
        PYTHONUNBUFFERED: '1',
        PYTHONPATH: backendRoot(app, __dirname),
        JARVIS_PACKAGED: isPackaged(app) ? '1' : '0',
        JARVIS_RESOURCE_DIR: isPackaged(app) ? process.resourcesPath : path.join(__dirname, '..'),
        JARVIS_MIC_STATUS: systemPreferences.getMediaAccessStatus('microphone'),
    };
    if (isPackaged(app)) {
        childEnv.JARVIS_DATA_DIR = dataDir;
        // Bytecode written into the bundle would invalidate its signature.
        childEnv.PYTHONDONTWRITEBYTECODE = '1';
        childEnv.JARVIS_CACHE_DIR = cacheRoot(app);
        if (geminiKeyFile && fs.existsSync(geminiKeyFile)) {
            childEnv.JARVIS_GEMINI_KEY_FILE = geminiKeyFile;
        }
        childEnv.PYTHONHOME = path.join(process.resourcesPath, 'runtime', 'python');
    }
    delete childEnv.JARVIS_AUTH_TOKEN;
    delete childEnv.GEMINI_API_KEY;
    delete childEnv.JARVIS_ISOLATED_GEMINI_KEY;
    diagnosticLog('info', `Starting Python backend with ${pythonPath}`);
    try {
        pythonProcess = startBackend({
            pythonPath,
            scriptPath,
            cwd: dataDir,
            env: childEnv,
            log: diagnosticLog,
        });
    } catch (err) {
        diagnosticLog('error', `Python backend failed to start: ${err.message}`);
        return false;
    }
    pythonProcess.on('exit', (code, signal) => {
        diagnosticLog('info', `Python backend exited (code=${code}, signal=${signal})`);
        pythonProcess = null;
        if (!appQuitting && backendRestarts < 2) {
            backendRestarts += 1;
            diagnosticLog('error', 'Backend stopped unexpectedly. Attempting a controlled restart.');
            if (startPythonBackend()) {
                waitForBackend({ port: BACKEND_PORT, token: AUTH_TOKEN, timeoutMs: 20000 }).catch((err) => {
                    diagnosticLog('error', `Backend recovery failed: ${err.message}`);
                });
            }
        }
    });
    return true;
}

function stopPythonBackend() {
    if (!pythonProcess) {
        return;
    }
    const child = pythonProcess;
    pythonProcess = null;
    stopBackend(child);
}

function checkBackendPort(port) {
    return checkPort(port);
}

function waitForBackendReady() {
    // The first launch after install loads the whole runtime uncached and can pass 30 seconds.
    return waitForBackend({ port: BACKEND_PORT, token: AUTH_TOKEN, timeoutMs: 120000 });
}

// This must run before the lock and before any session is created.
// Electron names its keychain item after the app: "JARVIS Beta Safe Storage".
app.setName(isolatedPackagedData() ? `${APP_NAME} Isolated Test` : APP_NAME);
const electronProfile = electronProfileDir(app);
fs.mkdirSync(electronProfile, { recursive: true, mode: 0o700 });
app.setPath('userData', electronProfile);
app.setPath('sessionData', electronProfile);

const singleInstance = app.requestSingleInstanceLock();
if (!singleInstance) {
    app.quit();
} else {
    app.on('second-instance', () => {
        if (mainWindow) {
            if (mainWindow.isMinimized()) {
                mainWindow.restore();
            }
            mainWindow.focus();
        }
    });
}

app.whenReady().then(async () => {
    if (!singleInstance) {
        return;
    }
    registerIpc();
    installSessionGuards();
    screen.on('display-added', () => recoverWorkstationWindows('display-added'));
    screen.on('display-removed', () => recoverWorkstationWindows('display-removed'));
    screen.on('display-metrics-changed', () => recoverWorkstationWindows('display-metrics-changed'));
    preparePackagedData();
    if (!(await ensurePackagedGeminiKey())) {
        dialog.showErrorBox(APP_NAME, 'A Gemini API key is required before J.A.R.V.I.S. can start.');
        app.quit();
        return;
    }
    reportExternalIntegrations();
    writeAuthFile();
    await installAuthCookie();

    const portTaken = await checkBackendPort(BACKEND_PORT);
    if (portTaken) {
        diagnosticLog('error', `Port ${BACKEND_PORT} is already in use. Refusing to attach to another process.`);
        dialog.showErrorBox(APP_NAME, `Port ${BACKEND_PORT} is already in use. Quit the process using that port, then open the app again.`);
        app.quit();
        return;
    }
    if (!startPythonBackend()) {
        dialog.showErrorBox(APP_NAME, 'The local Python backend could not be started.');
        app.quit();
        return;
    }
    try {
        await waitForBackendReady();
        createWindow();
    } catch (err) {
        diagnosticLog('error', `Backend did not become ready: ${err.message}`);
        dialog.showErrorBox(APP_NAME, 'The local backend did not become ready.');
        app.quit();
    }

    app.on('activate', () => {
        if (BrowserWindow.getAllWindows().length === 0) {
            createWindow();
        }
    });
});

app.on('window-all-closed', () => {
    if (process.platform !== 'darwin' && windowWasShown) {
        app.quit();
    } else if (!windowWasShown) {
        console.log('Window was never shown - keeping app alive to allow retries');
    }
});

app.on('will-quit', () => {
    appQuitting = true;
    diagnosticLog('info', 'App closing. Stopping Python backend.');
    stopPythonBackend();
    removeAuthFile();
    if (geminiKeyFile) {
        try {
            fs.unlinkSync(geminiKeyFile);
        } catch (err) {
            // The temporary key file may already be gone.
        }
    }
});

const { spawnSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const root = path.resolve(__dirname, '..');
const runtimeSrc = process.env.JARVIS_PYTHON_HOME
    || '/opt/homebrew/Caskroom/miniconda/base/envs/jarvis';
const runtimeDest = path.join(root, 'release', 'runtime', 'python');
const backendDest = path.join(root, 'release', 'backend');

function run(command, args, extraEnv = {}) {
    const result = spawnSync(command, args, {
        cwd: root,
        stdio: 'inherit',
        env: { ...process.env, ...extraEnv },
    });
    if (result.status !== 0) {
        process.exit(result.status || 1);
    }
}

function copyFiltered(source, destination, skip) {
    fs.mkdirSync(destination, { recursive: true });
    for (const name of fs.readdirSync(source)) {
        if (skip(name)) {
            continue;
        }
        const from = path.join(source, name);
        const to = path.join(destination, name);
        const stat = fs.statSync(from);
        if (stat.isDirectory()) {
            copyFiltered(from, to, skip);
        } else {
            fs.copyFileSync(from, to);
        }
    }
}

if (!fs.existsSync(path.join(runtimeSrc, 'bin', 'python'))) {
    console.error('The jarvis Python runtime was not found. The packaged app was not built.');
    process.exit(1);
}

run('node', ['scripts/copy-mediapipe.js']);
run('npx', ['vite', 'build']);

fs.rmSync(path.join(root, 'release', 'runtime'), { recursive: true, force: true });
fs.rmSync(backendDest, { recursive: true, force: true });
fs.mkdirSync(path.dirname(runtimeDest), { recursive: true });
run('rsync', ['-a', '--delete', `${runtimeSrc}/`, `${runtimeDest}/`]);

copyFiltered(path.join(root, 'backend'), backendDest, (name) => (
    name === '.env'
    || name === 'settings.json'
    || name === 'folder_aliases.json'
    || name === 'printer_credentials.json'
    || name === 'memory'
    || name === 'long_term_memory'
    || name === '__pycache__'
    || name.endsWith('.pyc')
));

const probe = spawnSync(path.join(runtimeDest, 'bin', 'python'), ['-c', 'import fastapi, uvicorn, google.genai, mediapipe, playwright, build123d; print("runtime-ok")'], {
    cwd: '/tmp',
    env: { ...process.env, PYTHONHOME: runtimeDest, PYTHONNOUSERSITE: '1' },
    encoding: 'utf8',
});
if (probe.status !== 0 || !String(probe.stdout || '').includes('runtime-ok')) {
    console.error(probe.stderr || 'Bundled Python runtime probe failed.');
    process.exit(1);
}

run('npx', ['electron-builder', '--mac', 'dmg', 'dir', '--arm64'], {
    CSC_IDENTITY_AUTO_DISCOVERY: 'false',
});

const appBundle = path.join(root, 'release', 'dist', 'mac-arm64', 'JARVIS.app');
const helper = path.join(appBundle, 'Contents', 'Frameworks', 'JARVIS Helper.app');
if (!fs.existsSync(helper)) {
    console.error('The Electron helper app is missing. The packaged app would crash on launch.');
    process.exit(1);
}
console.log('Local unsigned Apple Silicon build finished.');

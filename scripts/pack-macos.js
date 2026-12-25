const { spawnSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const root = path.resolve(__dirname, '..');
const runtimeSrc = process.env.JARVIS_PYTHON_HOME
    || '/opt/homebrew/Caskroom/miniconda/base/envs/jarvis';
const runtimeDest = path.join(root, 'release', 'runtime', 'python');
const backendDest = path.join(root, 'release', 'backend');
const dmgName = 'JARVIS-v1.0.0-beta.1-macOS-arm64.dmg';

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

function compileHelpers() {
    const nativeDir = path.join(root, 'native');
    const voiceSrc = path.join(nativeDir, 'VoiceProcessing.swift');
    const voiceBin = path.join(nativeDir, 'jarvis-voice-processing');
    const inputSrc = path.join(nativeDir, 'InputControl.swift');
    const inputApp = path.join(nativeDir, 'JARVIS Beta Input.app');
    const inputMacOS = path.join(inputApp, 'Contents', 'MacOS');
    const inputBin = path.join(inputMacOS, 'jarvis-input');
    fs.mkdirSync(inputMacOS, { recursive: true });
    fs.writeFileSync(path.join(inputApp, 'Contents', 'Info.plist'), `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleIdentifier</key>
    <string>com.projectstark.jarvis.beta.input</string>
    <key>CFBundleName</key>
    <string>JARVIS Beta Input</string>
    <key>CFBundleExecutable</key>
    <string>jarvis-input</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>LSUIElement</key>
    <true/>
    <key>LSBackgroundOnly</key>
    <true/>
</dict>
</plist>
`);
    run('swiftc', ['-O', '-parse-as-library', '-o', voiceBin, voiceSrc]);
    run('swiftc', ['-O', '-o', inputBin, inputSrc]);
}

function scrubPrivateNames(directory) {
    if (!fs.existsSync(directory)) {
        return;
    }
    for (const name of fs.readdirSync(directory)) {
        const target = path.join(directory, name);
        const stat = fs.lstatSync(target);
        if (stat.isDirectory()) {
            scrubPrivateNames(target);
            continue;
        }
        if (
            name === '.env'
            || name === 'settings.json'
            || name === 'folder_aliases.json'
            || name === 'printer_credentials.json'
            || name === 'reference.jpg'
            || name === 'jarvis-gemini-key'
            || name.endsWith('.sqlite')
        ) {
            fs.rmSync(target, { force: true });
        }
    }
}

function pruneUnusedRuntimePackages() {
    const unused = [
        'pytest',
        'pip-audit',
        'pip-requirements-parser',
        'pip-api',
        'cyclonedx-python-lib',
        'license-expression',
        'packageurl-python',
        'py-serializable',
        'tomli-w',
    ];
    const result = spawnSync(path.join(runtimeDest, 'bin', 'python'), ['-m', 'pip', 'uninstall', '-y', ...unused], {
        cwd: '/tmp',
        env: { ...process.env, PYTHONHOME: runtimeDest, PYTHONNOUSERSITE: '1' },
        encoding: 'utf8',
    });
    if (result.status !== 0) {
        console.error(result.stderr || 'Unable to prune unused packaged Python tools.');
        process.exit(1);
    }
}

function excludeRestrictedWakeWordModels() {
    const modelDir = path.join(runtimeDest, 'lib', 'python3.11', 'site-packages', 'openwakeword', 'resources', 'models');
    if (!fs.existsSync(modelDir)) {
        return;
    }
    for (const name of fs.readdirSync(modelDir)) {
        const target = path.join(modelDir, name);
        if (fs.statSync(target).isFile() && (name.endsWith('.onnx') || name.endsWith('.tflite'))) {
            fs.rmSync(target, { force: true });
        }
    }
    fs.writeFileSync(path.join(modelDir, 'OPTIONAL_MODELS.txt'), [
        'Restricted openWakeWord pretrained models are not included in this installer.',
        'Wake-word detection is optional. Normal voice conversation does not need these files.',
        'If you have the right to use the models, place the ONNX files in the application data folder under wakeword-models/.',
        '',
    ].join('\n'));
}

function excludeGplSmartHomeLibrary() {
    const result = spawnSync(path.join(runtimeDest, 'bin', 'python'), ['-m', 'pip', 'uninstall', '-y', 'python-kasa'], {
        cwd: '/tmp',
        env: { ...process.env, PYTHONHOME: runtimeDest, PYTHONNOUSERSITE: '1' },
        encoding: 'utf8',
    });
    const output = `${result.stdout || ''}\n${result.stderr || ''}`;
    if (result.status !== 0 && !/not installed|WARNING: Skipping/i.test(output)) {
        console.error(output || 'Unable to exclude python-kasa from the packaged runtime.');
        process.exit(1);
    }
}

// Conda's readline is GPL-3.0-only. Only Python's interactive line editor links it.
function excludeGplReadline() {
    const lib = path.join(runtimeDest, 'lib');
    const targets = [
        [lib, /^lib(readline|history)\..*dylib$/],
        [path.join(lib, 'python3.11', 'lib-dynload'), /^readline\..*\.so$/],
        [path.join(runtimeDest, 'conda-meta'), /^readline-.*\.json$/],
        [path.join(lib, 'pkgconfig'), /^(readline|history)\.pc$/],
        [path.join(runtimeDest, 'include', 'readline'), /.*/],
        [path.join(runtimeDest, 'share', 'doc', 'readline'), /.*/],
        [path.join(runtimeDest, 'share', 'info'), /^(readline|history|rluserman)\.info$/],
        [path.join(runtimeDest, 'share', 'man', 'man3'), /^(readline|history)\.3$/],
    ];
    for (const [directory, pattern] of targets) {
        if (!fs.existsSync(directory)) {
            continue;
        }
        for (const name of fs.readdirSync(directory)) {
            if (pattern.test(name)) {
                fs.rmSync(path.join(directory, name), { force: true });
            }
        }
    }
}

if (!fs.existsSync(path.join(runtimeSrc, 'bin', 'python'))) {
    console.error('The jarvis Python runtime was not found. The packaged app was not built.');
    process.exit(1);
}

compileHelpers();
run('node', ['scripts/copy-mediapipe.js']);
run('npx', ['vite', 'build']);

fs.rmSync(path.join(root, 'release', 'runtime'), { recursive: true, force: true });
fs.rmSync(backendDest, { recursive: true, force: true });
fs.mkdirSync(path.dirname(runtimeDest), { recursive: true });
run('rsync', ['-a', '--delete', `${runtimeSrc}/`, `${runtimeDest}/`]);
scrubPrivateNames(runtimeDest);
pruneUnusedRuntimePackages();
excludeGplSmartHomeLibrary();
excludeGplReadline();
excludeRestrictedWakeWordModels();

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
scrubPrivateNames(backendDest);

const probe = spawnSync(path.join(runtimeDest, 'bin', 'python'), ['-c', [
    'import importlib.util, pathlib, fastapi, uvicorn, google.genai, mediapipe, playwright, build123d, zeroconf, openwakeword, PIL, kasa_agent',
    'assert importlib.util.find_spec("kasa") is None',
    'assert importlib.util.find_spec("readline") is None',
    'assert not kasa_agent.KASA_AVAILABLE',
    'model_dir = pathlib.Path(openwakeword.__file__).resolve().parent / "resources" / "models"',
    'assert not any(model_dir.glob("*.onnx")) and not any(model_dir.glob("*.tflite"))',
    'print("runtime-ok")',
].join('; ')], {
    cwd: '/tmp',
    // Bytecode written here would embed this Mac's home path in the installer.
    env: { ...process.env, PYTHONHOME: runtimeDest, PYTHONPATH: backendDest, PYTHONNOUSERSITE: '1', PYTHONDONTWRITEBYTECODE: '1' },
    encoding: 'utf8',
});
if (probe.status !== 0 || !String(probe.stdout || '').includes('runtime-ok')) {
    console.error(probe.stderr || 'Bundled Python runtime probe failed.');
    process.exit(1);
}

run('npx', ['electron-builder', '--mac', 'dmg', 'dir', '--arm64'], {
    CSC_IDENTITY_AUTO_DISCOVERY: 'false',
});

const appBundle = path.join(root, 'release', 'dist', 'mac-arm64', 'JARVIS Beta.app');
const helper = path.join(appBundle, 'Contents', 'Frameworks', 'JARVIS Beta Helper.app');
if (!fs.existsSync(helper)) {
    console.error('The Electron helper app is missing. The packaged app would crash on launch.');
    process.exit(1);
}
const packagedInput = path.join(appBundle, 'Contents', 'Resources', 'native', 'JARVIS Beta Input.app', 'Contents', 'MacOS', 'jarvis-input');
const packagedVoice = path.join(appBundle, 'Contents', 'Resources', 'native', 'jarvis-voice-processing');
if (!fs.existsSync(packagedInput) || !fs.existsSync(packagedVoice)) {
    console.error('A required native helper is missing from the packaged application.');
    process.exit(1);
}
const packagedPython = path.join(appBundle, 'Contents', 'Resources', 'runtime', 'python', 'bin', 'python');
const packagedBackend = path.join(appBundle, 'Contents', 'Resources', 'backend');
const packagedProbe = spawnSync(packagedPython, ['-c', [
    'import importlib.util, pathlib, kasa_agent, wake_word',
    'assert importlib.util.find_spec("kasa") is None',
    'assert not kasa_agent.KASA_AVAILABLE',
    'model_dir = pathlib.Path(__import__("openwakeword").__file__).resolve().parent / "resources" / "models"',
    'assert not any(model_dir.glob("*.onnx")) and not any(model_dir.glob("*.tflite"))',
    'assert wake_word.wake_models_available() is False',
    'print("packaged-runtime-ok")',
].join('; ')], {
    cwd: '/tmp',
    env: {
        ...process.env,
        PYTHONHOME: path.join(appBundle, 'Contents', 'Resources', 'runtime', 'python'),
        PYTHONPATH: packagedBackend,
        PYTHONNOUSERSITE: '1',
        PYTHONDONTWRITEBYTECODE: '1',
        JARVIS_DATA_DIR: path.join(root, 'release', 'packaged-probe-data'),
    },
    encoding: 'utf8',
});
if (packagedProbe.status !== 0 || !String(packagedProbe.stdout || '').includes('packaged-runtime-ok')) {
    console.error(packagedProbe.stderr || packagedProbe.stdout || 'Packaged runtime content check failed.');
    process.exit(1);
}
const seal = spawnSync('/usr/bin/codesign', ['--verify', '--deep', '--strict', appBundle], { encoding: 'utf8' });
if (seal.status !== 0) {
    console.error(seal.stderr || 'The application signature is not valid. macOS would report the download as damaged.');
    process.exit(1);
}
const builtDmg = path.join(root, 'release', 'dist', dmgName);
if (!fs.existsSync(builtDmg)) {
    console.error(`The expected installer ${dmgName} was not produced.`);
    process.exit(1);
}
console.log('Local unsigned Apple Silicon build finished.');
console.log(builtDmg);

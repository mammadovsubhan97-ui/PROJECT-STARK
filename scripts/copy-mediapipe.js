const fs = require('fs');
const path = require('path');

const source = path.join(__dirname, '../node_modules/@mediapipe/tasks-vision/wasm');
const destination = path.join(__dirname, '../public/mediapipe/wasm');

if (!fs.existsSync(source)) {
    console.error('MediaPipe wasm was not found in node_modules. Install dependencies before building.');
    process.exit(1);
}

fs.mkdirSync(destination, { recursive: true });
for (const name of fs.readdirSync(source)) {
    fs.copyFileSync(path.join(source, name), path.join(destination, name));
}
console.log('Copied MediaPipe wasm to public/mediapipe/wasm');

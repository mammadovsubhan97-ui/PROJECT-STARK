const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');
const {
    approvedImportUrl,
    confinedJobArchive,
    importFileUrl,
} = require('./bambu_connect_policy');

test('import-file URL encodes the official path, name, and version', () => {
    const url = importFileUrl('/tmp/cube.gcode.3mf', 'CalibrationCube');
    assert.equal(
        url,
        'bambu-connect://import-file?path=%2Ftmp%2Fcube.gcode.3mf&name=CalibrationCube.gcode.3mf&version=1.0.0',
    );
});

test('Connect import stays inside the print jobs folder', () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'jarvis-connect-'));
    const job = path.join(root, 'projects', 'print', 'jobs', 'CalibrationCube');
    fs.mkdirSync(job, { recursive: true });
    const archive = path.join(job, 'sliced.gcode.3mf');
    fs.writeFileSync(archive, 'slice');
    const outsider = path.join(root, 'secret.gcode.3mf');
    fs.writeFileSync(outsider, 'no');
    assert.equal(confinedJobArchive(root, archive), fs.realpathSync(archive));
    assert.equal(confinedJobArchive(root, outsider), null);
    assert.equal(confinedJobArchive(root, path.join(job, '..', '..', '..', 'secret.gcode.3mf')), null);
    const url = approvedImportUrl(root, { path: archive, name: 'CalibrationCube' });
    assert.match(url, /^bambu-connect:\/\/import-file\?/);
    assert.match(url, /version=1\.0\.0$/);
    assert.equal(approvedImportUrl(root, { path: outsider, name: 'CalibrationCube' }), null);
});

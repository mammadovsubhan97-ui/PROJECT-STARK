const { execFileSync } = require('child_process');
const path = require('path');

// Without a Developer ID, the packed bundle keeps Electron's own partial signature, which is
// invalid once our resources are added. macOS reports such a download as "damaged".
// An ad-hoc seal makes the bundle valid. It is not notarization, and Gatekeeper still asks.
exports.default = async function sealBundle(context) {
    const bundle = path.join(context.appOutDir, `${context.packager.appInfo.productFilename}.app`);
    execFileSync('/usr/bin/xattr', ['-cr', bundle]);
    execFileSync('/usr/bin/codesign', ['--force', '--deep', '--sign', '-', bundle], { stdio: 'inherit' });
};

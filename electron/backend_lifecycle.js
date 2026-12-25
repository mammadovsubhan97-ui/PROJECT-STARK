const { spawn } = require('child_process');
const fs = require('fs');
const http = require('http');
const net = require('net');

function checkPort(port) {
    return new Promise((resolve) => {
        const socket = net.connect({ port, host: '127.0.0.1' }, () => {
            socket.end();
            resolve(true);
        });
        socket.on('error', () => resolve(false));
    });
}

function waitForBackend({ port, token, timeoutMs = 30000 }) {
    const started = Date.now();
    return new Promise((resolve, reject) => {
        const check = () => {
            const req = http.get({
                host: '127.0.0.1',
                port,
                path: '/status',
                headers: { Authorization: `Bearer ${token}` },
            }, (res) => {
                let body = '';
                res.on('data', (chunk) => {
                    body += chunk;
                });
                res.on('end', () => {
                    if (res.statusCode === 200) {
                        try {
                            const parsed = JSON.parse(body);
                            if (parsed.status === 'running' && parsed.service === 'J.A.R.V.I.S Backend') {
                                resolve(parsed);
                                return;
                            }
                        } catch (err) {
                            // Keep waiting until the timeout.
                        }
                    }
                    if (Date.now() - started > timeoutMs) {
                        reject(new Error(res.statusCode === 401 ? 'unauthorized-backend' : 'backend-timeout'));
                        return;
                    }
                    setTimeout(check, 400);
                });
            });
            req.on('error', () => {
                if (Date.now() - started > timeoutMs) {
                    reject(new Error('backend-timeout'));
                    return;
                }
                setTimeout(check, 400);
            });
        };
        check();
    });
}

function startBackend({ pythonPath, scriptPath, cwd, env, log }) {
    if (!pythonPath || !fs.existsSync(pythonPath)) {
        throw new Error('python-missing');
    }
    const child = spawn(pythonPath, ['-u', scriptPath], {
        cwd,
        env,
        stdio: ['ignore', 'pipe', 'pipe'],
    });
    child.stdout.on('data', (data) => log && log('info', String(data)));
    child.stderr.on('data', (data) => log && log('error', String(data)));
    return child;
}

function stopBackend(child) {
    if (!child || child.exitCode !== null || child.signalCode) {
        return Promise.resolve();
    }
    return new Promise((resolve) => {
        const timer = setTimeout(() => {
            try {
                child.kill('SIGKILL');
            } catch (err) {
                // The process already exited.
            }
        }, 1500);
        child.once('exit', () => {
            clearTimeout(timer);
            resolve();
        });
        try {
            child.kill('SIGTERM');
        } catch (err) {
            clearTimeout(timer);
            resolve();
        }
    });
}

module.exports = {
    checkPort,
    waitForBackend,
    startBackend,
    stopBackend,
};

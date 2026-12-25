import net from 'node:net';
import { spawn } from 'node:child_process';

const port = Number(process.env.ATTHA_API_PORT ?? '8001');
const host = '127.0.0.1';
const maxWaitMs = 30000;
const startedAt = Date.now();

function isPortOpen() {
  return new Promise((resolve) => {
    const socket = net.createConnection({ host, port });
    socket.setTimeout(500);
    socket.once('connect', () => {
      socket.destroy();
      resolve(true);
    });
    socket.once('timeout', () => {
      socket.destroy();
      resolve(false);
    });
    socket.once('error', () => {
      socket.destroy();
      resolve(false);
    });
  });
}

while (!(await isPortOpen())) {
  if (Date.now() - startedAt > maxWaitMs) {
    console.warn(`API did not open on ${host}:${port} within ${maxWaitMs / 1000}s; starting web server anyway.`);
    break;
  }
  await new Promise((resolve) => setTimeout(resolve, 400));
}

const child = spawn(
  process.platform === 'win32' ? 'npx.cmd' : 'npx',
  ['vite', '--host', '0.0.0.0'],
  { stdio: 'inherit', shell: process.platform === 'win32' },
);
child.on('exit', (code, signal) => {
  if (signal) process.kill(process.pid, signal);
  else process.exitCode = code ?? 0;
});

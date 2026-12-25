import { spawn } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const python = path.join(root, '.venv', process.platform === 'win32' ? 'Scripts' : 'bin', process.platform === 'win32' ? 'python.exe' : 'python');
const port = process.env.ATTHA_API_PORT ?? '8001';
const args = ['-m', 'uvicorn', 'backend.main:app', '--host', '0.0.0.0', '--port', port, ...process.argv.slice(2)];
const child = spawn(python, args, { cwd: root, stdio: 'inherit', env: process.env });
child.on('error', (error) => {
  console.error(`Could not start FastAPI. Configure the project Python environment first. ${error.message}`);
  process.exitCode = 1;
});
child.on('exit', (code, signal) => {
  if (signal) process.kill(process.pid, signal);
  else process.exitCode = code ?? 1;
});

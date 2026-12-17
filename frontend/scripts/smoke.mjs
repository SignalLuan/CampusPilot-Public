// Compile public entry routes through real HTTP without using a model or a private database.
import {spawn, spawnSync} from 'node:child_process';
import {createServer} from 'node:net';
import {fileURLToPath} from 'node:url';

const mode = process.argv[2] ?? 'dev';
if (!['dev', 'start'].includes(mode)) throw new Error('Usage: node scripts/smoke.mjs [dev|start]');
const frontend = fileURLToPath(new URL('..', import.meta.url));
const executable = fileURLToPath(new URL('../node_modules/next/dist/bin/next', import.meta.url));
const socket = createServer();
await new Promise((resolve, reject) => socket.once('error', reject).listen(0, '127.0.0.1', resolve));
const port = socket.address().port;
await new Promise(resolve => socket.close(resolve));
const env = {...process.env, NEXT_TELEMETRY_DISABLED: '1',
  CAMPUSPILOT_API_BASE_URL: 'http://127.0.0.1:1',
  CAMPUSPILOT_PERSONAL_API_BASE_URL: 'http://127.0.0.1:1'};
for (const key of Object.keys(env)) if (/DEEPSEEK|API_KEY|TOKEN|SECRET/.test(key)) delete env[key];
const child = spawn(process.execPath, [executable, mode, '--hostname', '127.0.0.1', '--port', String(port)], {
  cwd: frontend, env, detached: process.platform !== 'win32', windowsHide: true,
  stdio: ['ignore', 'pipe', 'pipe'],
});
let output = '';
child.stdout.on('data', chunk => {output = (output + chunk).slice(-16000);});
child.stderr.on('data', chunk => {output = (output + chunk).slice(-16000);});
let startupError;
child.on('error', error => {startupError = error;});
try {
  const deadline = Date.now() + 120000;
  while (!output.includes('Ready in')) {
    if (startupError) throw startupError;
    if (child.exitCode !== null) throw new Error(`Next exited ${child.exitCode}`);
    if (Date.now() > deadline) throw new Error('Next startup timed out');
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  for (const route of ['/', '/account', '/profile', '/updates', '/assistant', '/actions', '/following', '/help']) {
    const response = await fetch(`http://127.0.0.1:${port}${route}`, {signal: AbortSignal.timeout(120000)});
    const html = await response.text();
    const applicationHtml = response.headers.get('content-type')?.includes('text/html')
      && /<main\b[^>]*\bid="main"/.test(html) && html.includes('href="#main"')
      && !html.includes('id="__next_error__"');
    if (response.status !== 200 || !applicationHtml) {
      throw new Error(`${mode} ${route}: HTTP ${response.status}, expected application HTML with main content and skip link`);
    }
    console.log(`${mode} ${route}: 200`);
  }
} catch (error) {
  process.stderr.write(output);
  throw error;
} finally {
  if (child.pid) {
    if (process.platform === 'win32') {
      spawnSync('taskkill', ['/PID', String(child.pid), '/T', '/F'], {windowsHide: true, stdio: 'ignore'});
    } else {
      try { process.kill(-child.pid, 'SIGTERM'); } catch {}
    }
  }
}

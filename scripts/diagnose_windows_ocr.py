"""Synthetic OCR host diagnostics: fixed stage codes, no input text or credentials."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'backend'))
from app.importing.image_text import _powershell


def blank_png():
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 64, 64, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(b'\0' * ((64 * 3 + 1) * 64))) + chunk(b'IEND', b''))


def main():
    binary = _powershell()
    if binary is None:
        print(json.dumps({'host': 'not_windows_powershell'}))
        return
    runner = root / 'backend/app/importing/image_text_runner.ps1'
    stages = {
        'Add-Type -AssemblyName': 'runtime_init',
        '$language =': 'language', '$engine =': 'engine',
        '$file = Await': 'file', '$stream = Await': 'stream',
        '$decoder = Await': 'decoder', '$bitmap = Await': 'bitmap',
        '$recognized = Await': 'recognize', '$text =': 'text',
    }
    lines = []
    for line in runner.read_text(encoding='utf-8').splitlines():
        for prefix, stage in stages.items():
            if line.strip().startswith(prefix):
                lines.append("[Console]::Error.WriteLine('stage_" + stage + ":' + [Environment]::TickCount)")
        lines.append(line)
    with tempfile.TemporaryDirectory(prefix='cp-ocr-probe-') as directory:
        folder = Path(directory)
        script = folder / 'probe.ps1'
        script.write_text('\n'.join(lines), encoding='utf-8')
        image = folder / 'blank.png'
        image.write_bytes(blank_png())
        command = [str(binary), '-NoProfile', '-NonInteractive', '-Mta', '-ExecutionPolicy', 'Bypass',
                   '-File', str(script), '-InputPath', str(image)]
        for isolated in (True, False):
            allow = {'SYSTEMROOT', 'WINDIR', 'COMSPEC'}
            if not isolated:
                allow.update({'PATH', 'TEMP', 'TMP', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'HOME'})
            env = {k: v for k, v in os.environ.items() if k.upper() in allow}
            if isolated:
                env.update({k: directory for k in ('TEMP', 'TMP', 'USERPROFILE', 'HOME', 'APPDATA', 'LOCALAPPDATA')})
            try:
                result = subprocess.run(command, cwd=directory, env=env, stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=25,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                stdout, stderr = result.stdout, result.stderr
                outcome = 'returned'
            except subprocess.TimeoutExpired as error:
                stdout, stderr = error.stdout or b'', error.stderr or b''
                outcome = 'timeout'
            # Only fixed diagnostic codes and allowlisted result fields leave the probe.
            observed = [s for s in stderr.decode('utf-8', errors='replace').splitlines() if s.startswith('stage_')]
            try:
                payload = json.loads(stdout.decode('utf-8-sig'))
                status = payload.get('status')
                reason = payload.get('reason')
            except (ValueError, AttributeError):
                status, reason = None, None
            print(json.dumps({'isolated': isolated, 'outcome': outcome, 'stages': observed,
                              'status': status, 'reason': reason}), flush=True)


if __name__ == '__main__':
    main()

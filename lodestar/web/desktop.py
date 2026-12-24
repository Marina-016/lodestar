"""Windows desktop launcher for an isolated local Lodestar workspace."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import socket
import subprocess
import sys
import webbrowser

from lodestar.web import background


ROOT = Path(__file__).resolve().parents[2]
_SHORTCUT = r'''
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
$folders = @($shell.SpecialFolders.Item('Desktop'), $shell.SpecialFolders.Item('Programs'))
foreach ($folder in $folders) {
    $path = Join-Path $folder 'Lodestar.lnk'
    $shortcut = $shell.CreateShortcut($path)
    if ((Test-Path -LiteralPath $path) -and
        ($shortcut.TargetPath -ne $env:LODESTAR_SHORTCUT_TARGET -or
         $shortcut.WorkingDirectory -ne $env:LODESTAR_SHORTCUT_ROOT)) {
        $path = Join-Path $folder ('Lodestar (' + $env:LODESTAR_SHORTCUT_INSTALL + ').lnk')
        $shortcut = $shell.CreateShortcut($path)
    }
    $shortcut.TargetPath = $env:LODESTAR_SHORTCUT_TARGET
    $shortcut.Arguments = '-m lodestar.web.desktop --launch-only'
    $shortcut.WorkingDirectory = $env:LODESTAR_SHORTCUT_ROOT
    $shortcut.IconLocation = $env:LODESTAR_SHORTCUT_ICON + ',0'
    $shortcut.Description = 'Lodestar'
    $shortcut.Save()
}
'''


def profile_directory(root: Path, local_app_data: Path) -> Path:
    return local_app_data / 'Lodestar' / 'profiles' / installation_id(root)


def installation_id(root: Path) -> str:
    return hashlib.sha256(str(root.resolve()).casefold().encode('utf-8')).hexdigest()[:12]


def prepare_profile(profile: Path, template: Path) -> None:
    profile.mkdir(parents=True, exist_ok=True)
    defaults = template.read_bytes()
    try:
        with (profile / '.env').open('xb') as target:
            target.write(defaults)
    except FileExistsError:
        pass


def browser_executables(environment):
    for folder in ('PROGRAMFILES(X86)', 'PROGRAMFILES', 'LOCALAPPDATA'):
        base = environment.get(folder)
        if not base:
            continue
        for path in ('Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe'):
            candidate = Path(base) / path
            if candidate.is_file():
                yield candidate


def app_command(executable, url, profile):
    return [str(executable), f'--app={url}', f'--user-data-dir={profile / "browser"}',
            '--no-first-run', '--no-default-browser-check']


def install_shortcuts() -> None:
    executable = Path(sys.executable)
    pythonw = executable.with_name('pythonw.exe')
    env = {**os.environ, 'LODESTAR_SHORTCUT_TARGET': str(pythonw if pythonw.is_file() else executable),
           'LODESTAR_SHORTCUT_ROOT': str(ROOT),
           'LODESTAR_SHORTCUT_INSTALL': installation_id(ROOT),
           'LODESTAR_SHORTCUT_ICON': str(ROOT / 'lodestar/web/static/lodestar.ico')}
    subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', _SHORTCUT],
                   env=env, check=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def preferred_port(profile: Path) -> int:
    try:
        port = int((profile / 'desktop-port').read_text(encoding='ascii'))
        if 1 <= port <= 65535:
            with socket.socket() as probe:
                probe.bind(('127.0.0.1', port))
            return port
    except (OSError, ValueError):
        pass
    return 0


def launch(launch_only=False):
    profile = profile_directory(ROOT, Path(os.environ['LOCALAPPDATA']))
    prepare_profile(profile, ROOT / '.env.example')
    os.environ['LODESTAR_CONFIG_DIR'] = str(profile)
    if not launch_only:
        try:
            install_shortcuts()
            print('Lodestar shortcuts created in Desktop and Start Menu.')
        except (OSError, subprocess.SubprocessError):
            print('Windows could not create the shortcuts. Lodestar will still open.')
        print(f'Model settings: {profile / ".env"}')
    # Keep the origin across restarts so the browser can recover its drafts.
    # The background controller verifies the installation's service marker.
    state = background.start(profile / 'web', port=preferred_port(profile))
    if not state.get('running'):
        raise RuntimeError('Lodestar is still starting. Open the shortcut again to check.')
    (profile / 'desktop-port').write_text(str(state['port']), encoding='ascii')
    url = f"http://127.0.0.1:{state['port']}/"
    for executable in browser_executables(os.environ):
        try:
            subprocess.Popen(app_command(executable, url, profile), cwd=ROOT,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError:
            continue
    if not webbrowser.open(url):
        raise RuntimeError(f'Could not open a browser. Open {url} to continue.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--launch-only', action='store_true')
    actions.add_argument('--stop', action='store_true', help='Stop this installation’s local service')
    args = parser.parse_args()
    if os.name != 'nt':
        parser.exit(1, 'Use python -m lodestar ui on this platform.\n')
    try:
        if args.stop:
            profile = profile_directory(ROOT, Path(os.environ['LOCALAPPDATA']))
            print(background.stop(profile / 'web')['note'])
        else:
            launch(args.launch_only)
    except (OSError, RuntimeError, ValueError) as error:
        if args.launch_only:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, str(error), 'Lodestar', 0x10)
        else:
            print(error, file=sys.stderr)
        raise SystemExit(1)


if __name__ == '__main__':
    main()

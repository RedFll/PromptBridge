"""Optional local service launcher. Never stops a pre-existing service."""
import argparse
import json
import os
import subprocess
import sys
import time
from urllib.parse import urlsplit

import psutil
import requests
from settings import BASE, load_config, lm_headers

STATE = BASE / ".launcher-state.json"


def ready(url, headers=None):
    try:
        response = requests.get(url, headers=headers, timeout=2)
    except requests.ConnectionError:
        return False
    except requests.Timeout as error:
        raise RuntimeError(f"Server at {url} did not respond in time; refusing to start a duplicate.") from error
    if not response.ok:
        raise RuntimeError(f"Server at {url} returned HTTP {response.status_code}; check configuration/authentication.")
    return True


def wait_for(url, headers=None, timeout=180, child=None):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if ready(url, headers):
            return
        if child is not None and child.poll() is not None:
            raise RuntimeError(f"ComfyUI exited with code {child.returncode}.")
        time.sleep(1)
    raise RuntimeError(f"Server did not become ready: {url}")


def save_state(state):
    tmp = STATE.with_suffix('.tmp')
    tmp.write_text(json.dumps(state), encoding='utf-8')
    tmp.replace(STATE)


def load_state():
    return json.loads(STATE.read_text(encoding='utf-8')) if STATE.exists() else {}


def stop():
    state = load_state()
    managed = state.get('comfy')
    if managed:
        try:
            process = psutil.Process(managed['pid'])
            if abs(process.create_time() - managed['created']) < 0.01:
                children = process.children(recursive=True)
                for p in children + [process]:
                    try:
                        p.terminate()
                    except psutil.NoSuchProcess:
                        pass
                _, alive = psutil.wait_procs(children + [process], timeout=5)
                for p in alive:
                    try:
                        p.kill()
                    except psutil.NoSuchProcess:
                        pass
                print('Managed ComfyUI stopped.')
            else:
                print('ComfyUI PID was reused; not stopping it.')
        except psutil.NoSuchProcess:
            print('Managed ComfyUI already stopped.')
        state.pop('comfy', None)
        save_state(state)
    if state.get('lm_started'):
        subprocess.run(['lms', 'server', 'stop'], check=True)
        state.pop('lm_started', None)
        save_state(state)
        print('Managed LM Studio server stopped.')
    if not state:
        STATE.unlink(missing_ok=True)
    print('External/manual servers are left running.')


def start():
    config = load_config()
    launch = config.get('launch', {})
    lm_health = config['lm_url'] + '/v1/models'
    comfy_health = config['comfy_url'] + '/system_stats'
    state = load_state()
    if not ready(lm_health, lm_headers()):
        if not launch.get('start_lm'):
            raise RuntimeError('Start LM Studio server manually, or set launch.start_lm in config.json.')
        port = urlsplit(config['lm_url']).port or 80
        subprocess.run(['lms', 'server', 'start', '--port', str(port)], check=True)
        state['lm_started'] = True
        save_state(state)
        wait_for(lm_health, lm_headers())
    if not ready(comfy_health):
        command = launch.get('comfy_command', [])
        if not command:
            raise RuntimeError('Start ComfyUI manually, or set launch.comfy_command in config.json.')
        command = [os.path.expanduser(os.path.expandvars(arg)) for arg in command]
        cwd = os.path.expanduser(os.path.expandvars(launch.get('comfy_cwd') or str(BASE)))
        flags = subprocess.CREATE_NEW_CONSOLE if os.name == 'nt' else 0
        child = subprocess.Popen(command, cwd=cwd, creationflags=flags)
        state['comfy'] = {'pid': child.pid, 'created': psutil.Process(child.pid).create_time()}
        save_state(state)
        wait_for(comfy_health, child=child)
    from PromptEngineer import main
    main()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['start', 'stop'])
    args = parser.parse_args()
    try:
        (start if args.action == 'start' else stop)()
    except (OSError, ValueError, RuntimeError, psutil.Error, subprocess.SubprocessError) as error:
        print('Launcher error:', error)
        sys.exit(1)

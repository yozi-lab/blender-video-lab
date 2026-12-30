"""Local hardware profile. Hardware hints are never treated as render evidence."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
from tempfile import TemporaryDirectory

from . import render, tools
from .storage import child, read_json, write_json


def isolated_env(folder):
    """Use a clean Blender profile without touching existing preferences."""
    env = dict(os.environ)
    for name in list(env):
        if name.startswith('BLENDER_USER_'):
            del env[name]
    env['BLENDER_USER_RESOURCES'] = str(folder)
    for key in ('config','scripts','extensions','datafiles'):
        env['BLENDER_USER_' + key.upper()] = str(folder/key)
    return env


def probe():
    with TemporaryDirectory(prefix='bvl-probe-') as temp:
        folder = Path(temp).resolve()
        result = folder/'devices.json'
        cmd = [tools.blender(), '-b', '--factory-startup', '--offline-mode', '--disable-autoexec',
               '--python-exit-code', '1', '-P', str(Path(__file__).with_name('device_probe.py')),
               '--', str(result)]
        subprocess.run(cmd, cwd=folder, env=isolated_env(folder), check=True, timeout=60,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return read_json(result)['devices']


def sanitize_devices(devices):
    result = []
    for d in devices:
        if (isinstance(d, dict) and d.get('type') in render.DEVICES and
                isinstance(d.get('name'), str) and d['name'].strip()):
            result.append({'backend': d['type'], 'name': ' '.join(d['name'].split())[:128]})
    return result


def recommend(devices):
    backends = {d['backend'] for d in devices}
    return next((d for d in ('OPTIX', 'METAL', 'HIP', 'ONEAPI', 'CUDA') if d in backends), 'CPU')


def _system_info(system):
    """Request only CPU model, total RAM and display adapter names from the OS."""
    cpu, memory, gpus = None, None, []
    if system == 'Darwin':
        memory = int(tools.output('/usr/sbin/sysctl','-n','hw.memsize'))
        cpu = tools.output('/usr/sbin/sysctl','-n','machdep.cpu.brand_string')
        if platform.machine() == 'arm64':
            gpus = [cpu]
    elif system == 'Linux':
        memory = os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE')
        for row in Path('/proc/cpuinfo').read_text(errors='replace').splitlines():
            if row.startswith(('model name', 'Hardware')):
                cpu = row.partition(':')[2].strip()
                break
        if shutil.which('lspci'):
            for row in tools.output('lspci').splitlines():
                if any(kind in row for kind in ('VGA compatible controller:', '3D controller:', 'Display controller:')):
                    gpus.append(row.partition(': ')[2])
    elif system == 'Windows':
        exe = Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
        code = ('[Console]::OutputEncoding=[Text.Encoding]::UTF8;'
                '$ErrorActionPreference="Stop";'
                '@{cpu=(Get-CimInstance Win32_Processor -Property Name | Select-Object -First 1).Name;'
                'memory=(Get-CimInstance Win32_ComputerSystem -Property TotalPhysicalMemory).TotalPhysicalMemory;'
                'gpu=@(Get-CimInstance Win32_VideoController -Property Name | ForEach-Object {$_.Name})}'
                '|ConvertTo-Json -Compress')
        info = json.loads(tools.output(str(exe), '-NoProfile', '-NonInteractive', '-Command', code))
        cpu, memory, gpus = info['cpu'], int(info['memory']), info['gpu']
    return cpu, memory, gpus


def inspect(root):
    system = platform.system()
    try:
        cpu, memory, gpus = _system_info(system)
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        cpu, memory, gpus = None, None, []
    try:
        cycles = sanitize_devices(probe())
        state = 'enumerated'
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        cycles, state = [], 'unavailable'
    if not cpu:
        cpu = next((d['name'] for d in cycles if d['backend'] == 'CPU'), None)
    detected = list(dict.fromkeys(d['name'] for d in cycles if d['backend'] != 'CPU'))
    return {
        'schema': 1, 'recorded_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'system': system, 'os_release': platform.mac_ver()[0] if system == 'Darwin' else platform.release(),
        'architecture': platform.machine(), 'cpu': cpu, 'logical_cpus': os.cpu_count(),
        'memory_gib': round(memory / 2**30, 1) if memory and memory > 0 else None,
        'free_gib': round(shutil.disk_usage(root).free / 2**30, 1),
        'gpu': detected or gpus, 'cycles': cycles, 'probe': state,
        'recommended_device': recommend(cycles), 'default_device': 'CPU'
    }


def command(root, *, save=False, clear=False):
    if clear:
        path = child(root, '.local', 'hardware.json')
        path.unlink(missing_ok=True)
        return {'cleared': '.local/hardware.json'}
    report = inspect(root)
    if save:
        directory = child(root, '.local')
        directory.mkdir(mode=0o700, exist_ok=True)
        write_json(child(directory, 'hardware.json'), report)
    return report

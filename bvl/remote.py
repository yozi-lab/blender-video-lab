"""Controller-side packaging and dispatch. The SSH profile never comes from project JSON."""
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

from .render import DEVICES
from .storage import child, digest, identifier


def bundle(folder):
    source = Path(__file__).resolve().parent
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as tmp:
        archive = Path(tmp) / 'worker.pyz'
        with ZipFile(archive, 'w') as out:
            for module in ['__init__', 'scenes/__init__', 'scenes/layout', 'scenes/lens',
                           'assets', 'exchange', 'render', 'worker',
                           'project', 'state', 'storage']:
                out.writestr(ZipInfo(f'bvl/{module}.py'), (source/(module + '.py')).read_bytes())
            out.writestr(ZipInfo('__main__.py'), 'from bvl.worker import main\nmain()\n')
        sha = digest(archive)
        target = child(folder, f'bvl-{sha[:16]}.pyz')
        if not target.exists():
            archive.rename(target)
        if digest(target) != sha:
            raise ValueError('已有同名文件不匹配')
    return target


def command(config, run, sha):
    identifier(run, 80)
    if not re.fullmatch('[a-f0-9]{64}', sha):
        raise ValueError('无效的传输摘要')
    config = config.copy()
    device = config.pop('device', 'CPU')
    if device not in DEVICES:
        raise ValueError('无效的工作机设备')
    paths = {'python', 'worker', 'share', 'work', 'blender'}
    if config.keys() != paths | {'host'} or not re.fullmatch(
            '[a-zA-Z0-9][a-zA-Z0-9._-]*', str(config.get('host', ''))):
        raise ValueError('检查本机 .local/windows.json 字段和 SSH 别名')
    for key in paths:
        path = config[key]
        if (not isinstance(path, str) or not re.fullmatch(r'[a-zA-Z]:/[a-zA-Z0-9._ /-]+', path)
                or any(not s or s.endswith(('.', ' ')) for s in path[3:].split('/'))):
            raise ValueError(f'{key} 需要 Windows 绝对路径，用 / 分隔，限英文、数字、空格和 ._-')
    args = [config['python'], '-I', config['worker'], run, '--sha256', sha,
            '--share', config['share'], '--work', config['work'], '--blender', config['blender'],
            '--device', device]
    return ['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'ClearAllForwardings=yes', '-o', 'ConnectTimeout=8', config['host'],
            subprocess.list2cmdline(args)]

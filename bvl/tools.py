"""Discover local dependencies. Never infer a network share or peer."""
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

from . import portable

ROOT = Path(__file__).resolve().parents[1]
OLD_BLENDER = '请用 BLENDER_BIN 选择 Blender 5.2 LTS 或更高版本'


def configure_path():
    """Search common install locations in this process only, including GUI launches."""
    override = os.environ.get('BVL_FFMPEG_DIR')
    folders = []
    if override:
        directory = Path(override).expanduser()
        suffix = '.exe' if os.name == 'nt' else ''
        if not directory.is_absolute() or not all((directory/(name+suffix)).is_file()
                                                 for name in ('ffmpeg', 'ffprobe')):
            raise ValueError('BVL_FFMPEG_DIR 需要指向同时包含 ffmpeg 和 ffprobe 的绝对目录')
        folders.append(str(directory))
    elif sys.platform == 'win32':
        binary = portable.executable(ROOT, 'ffmpeg')
        if binary:
            folders.append(str(binary.parent))
    folders.extend(os.get_exec_path())
    extra = []
    if sys.platform == 'darwin':
        extra = ['/opt/homebrew/bin', '/usr/local/bin']
    elif sys.platform == 'win32':
        # WinGet may not have notified the terminal of a changed PATH yet.
        for key in ('LOCALAPPDATA', 'ProgramFiles'):
            if os.environ.get(key):
                parent = Path(os.environ[key])
                base = parent/'Microsoft/WinGet' if key == 'LOCALAPPDATA' else parent/'WinGet'
                extra.append(base/'Links')
                extra.extend(sorted(base.glob('Packages/Gyan.FFmpeg_*/ffmpeg-*/bin'), reverse=True))
    elif sys.platform.startswith('linux'):
        extra = ['/snap/bin']
    folders.extend(str(p) for p in extra if Path(p).is_dir())
    os.environ['PATH'] = os.pathsep.join(dict.fromkeys(folders))


def _candidates():
    override = os.environ.get('BLENDER_BIN')
    if override:
        yield Path(override).expanduser()
        return
    installed = portable.executable(ROOT,'blender')
    if installed:
        yield installed
    path = shutil.which('blender')
    if path:
        yield Path(path)
    system = platform.system()
    if system == 'Windows':
        for key in ('ProgramW6432', 'ProgramFiles', 'LOCALAPPDATA'):
            if not os.environ.get(key):
                continue
            parent = Path(os.environ[key])
            if key == 'LOCALAPPDATA':
                parent = parent/'Programs'
            paths = (parent/'Blender Foundation').glob('Blender */blender.exe')
            yield from sorted(paths, key=lambda p: tuple(map(int, re.findall(r'\d+', p.parent.name))),
                              reverse=True)
    elif system == 'Darwin':
        for parent in (Path('/Applications'), Path.home()/'Applications'):
            yield parent/'Blender.app/Contents/MacOS/Blender'
            yield from sorted(parent.glob('Blender *.app/Contents/MacOS/Blender'), reverse=True)
    elif system == 'Linux':
        yield Path('/snap/bin/blender')
        yield Path('/opt/blender/blender')


def blender():
    for path in _candidates():
        if path.is_absolute() and path.is_file() and os.access(path, os.X_OK):
            # Preserve argv[0] for launchers such as snap.
            return str(path)
    if os.environ.get('BLENDER_BIN'):
        raise FileNotFoundError('BLENDER_BIN 无效，请指定 Blender 可执行文件的绝对路径或取消设置')
    raise FileNotFoundError('请运行 python -m bvl setup，或设置 BLENDER_BIN')


def output(*cmd):
    return subprocess.check_output(cmd, encoding='utf-8', errors='replace',
                                   stderr=subprocess.PIPE, timeout=45).strip()


def version():
    found = re.search(r'^Blender (\d+\.\d+(?:\.\d+)?)\b', output(blender(), '--version'), re.M)
    if not found:
        raise ValueError('无法识别 Blender 版本')
    return found[1]


def inventory():
    """Report every missing dependency in one pass. Do not install over a broken tool."""
    info = {'python': sys.version.split()[0]}
    missing, issues = [], []
    try:
        info['blender'] = version()
        if tuple(map(int, info['blender'].split('.')[:2])) < (5, 2):
            issues.append(OLD_BLENDER)
    except FileNotFoundError:
        if os.environ.get('BLENDER_BIN'):
            issues.append('BLENDER_BIN 无效，请检查路径或取消设置')
        else:
            missing.append('blender')
    except (OSError, ValueError, subprocess.SubprocessError):
        issues.append('无法启动 Blender，请核对安装和权限')
    for name in ('ffmpeg','ffprobe'):
        if not shutil.which(name):
            missing.append(name)
            continue
        try:
            line = output(name, '-version').splitlines()[0]
            if not line.startswith(name + ' version '):
                raise ValueError(name)
            info[name] = line.split(' Copyright')[0]
            if name == 'ffmpeg':
                encoders = output('ffmpeg', '-hide_banner', '-encoders')
                info['libx264'] = bool(re.search(r'\blibx264\b', encoders))
                if not info['libx264']:
                    issues.append('FFmpeg 缺少 libx264，使用 BVL_FFMPEG_DIR 选择完整版本')
        except (IndexError, OSError, ValueError, subprocess.SubprocessError):
            issues.append('无法验证 ' + name + '，请检查安装和权限')
    return info, missing, issues


def diagnostics():
    info, missing, issues = inventory()
    if missing or issues:
        raise ValueError(' / '.join(missing + issues) + ' · 运行 python -m bvl setup 查看修复方案')
    return info


def mounted_share(path):
    if sys.platform != 'darwin':
        raise ValueError('SMB 控制端目前限 macOS，单机请使用 render 或 resume')
    volume = path.expanduser().resolve(strict=True)
    if not os.path.ismount(volume) or not volume.is_dir():
        raise ValueError('请指定访达中已连接的 SMB 卷根目录，如 /Volumes/RenderQueue')
    subprocess.run(['smbutil', 'statshares', '-m', str(volume)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return volume

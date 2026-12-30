"""Optional, pinned archives unpacked only into this checkout. No system installer."""
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile, BadZipFile

from .storage import child, digest, lock, read_json, write_json

# https://download.blender.org/release/Blender5.2/blender-5.2.6.sha256
BLENDER = 'https://download.blender.org/release/Blender5.2/'
FFMPEG = 'https://github.com/GyanD/codexffmpeg/releases/download/9.1/'
PACKAGES = {
    ('Linux', 'x64', 'blender'): (
        BLENDER + 'blender-5.2.6-linux-x64.tar.xz',
        'cb46b4a3f2cb033e4a1813d024ca5b184bd8738194e5aca8e6d313cd8a4cde4e', 'blender'),
    ('Windows', 'x64', 'blender'): (
        BLENDER + 'blender-5.2.6-windows-x64.zip',
        '005457c5228eb777adadc3587a8d8eef864cac730b92001f6cffd1918c1f033e', 'blender.exe'),
    ('Windows', 'arm64', 'blender'): (
        BLENDER + 'blender-5.2.6-windows-arm64.zip',
        '8f53dbbbbae93344e283a7e8e083cdcb25f17fead12dd4517810db0ea6de4c11', 'blender.exe'),
    ('Windows', 'x64', 'ffmpeg'): (
        FFMPEG + 'ffmpeg-9.1-essentials_build.zip',
        'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd', 'bin/ffmpeg.exe'),
}


def package(system, machine, name):
    arch = machine.lower()
    if arch in ('amd64','x86_64'):
        arch = 'x64'
    entry = PACKAGES.get((system, arch, name))
    if not entry:
        return None
    url, sha, exe = entry
    filename = url.rsplit('/',1)[1]
    folder = filename.removesuffix('.tar.xz').removesuffix('.zip')
    return dict(name=name, url=url, sha256=sha, folder=folder, executable=exe)


def _binary(folder, spec):
    return child(folder, *spec['executable'].split('/'))


def executable(root, name, *, system=None, machine=None):
    spec = package(system or platform.system(), machine or platform.machine(), name)
    if not spec:
        return None
    folder = child(root,'.local','tools',spec['folder'])
    if not folder.exists():
        return None
    return _installed(folder, spec)


def _installed(folder, spec):
    exe = _binary(folder, spec)
    record = child(folder,'.bvl-install.json')
    if not record.is_file() or read_json(record) != spec or not exe.is_file():
        raise ValueError('便携版安装不完整，请先移走冲突目录 ' + spec['folder'])
    if spec['name'] == 'ffmpeg' and not child(exe.parent,'ffprobe.exe').is_file():
        raise ValueError('便携版 FFmpeg 缺少 ffprobe')
    return exe


def download(spec, destination):
    # The caller builds the plan exclusively from PACKAGES. Never read a URL from a project.
    print('Download', spec['url'], file=sys.stderr, flush=True)
    with urlopen(spec['url'], timeout=90) as response, destination.open('xb') as stream:
        if not response.geturl().startswith('https://'):
            raise ValueError('下载没有使用 HTTPS')
        total = 0
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > 1024**3:
                raise ValueError('安装包超过 1 GiB')
            stream.write(chunk)
            if total % (64 * 1024**2) == 0:
                print('  ', total // 1024**2, 'MiB', file=sys.stderr, flush=True)


def unpack(archive, folder):
    # Only reached after matching the pinned publisher hash. Preserve Linux mode bits.
    if archive.suffix == '.zip':
        try:
            with ZipFile(archive) as data:
                data.extractall(folder)
        except BadZipFile as exc:
            raise ValueError('ZIP 文件无法解压') from exc
    else:
        subprocess.run(['tar','-xJf',str(archive),'--no-same-owner','-C',str(folder)],check=True)


def install(root, spec):
    parent = child(root, '.local', 'tools')
    parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with lock(parent):
        target = child(parent, spec['folder'])
        if target.exists():
            return _installed(target, spec)
        with TemporaryDirectory(dir=parent, prefix='unpack-') as temp:
            folder = Path(temp).resolve()
            archive = child(folder, spec['url'].rsplit('/',1)[1])
            download(spec, archive)
            if digest(archive) != spec['sha256']:
                raise ValueError('SHA-256 不匹配，停止安装 ' + spec['name'])
            unpack(archive, folder)
            ready = child(folder, spec['folder'])
            write_json(child(ready,'.bvl-install.json'), spec)
            _installed(ready, spec)
            if target.exists():
                raise FileExistsError(target)
            ready.rename(target)
        return _installed(target, spec)

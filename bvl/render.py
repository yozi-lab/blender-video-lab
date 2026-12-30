"""Cycles execution in a private shot directory, shared by controller and worker."""
from pathlib import Path
import struct
import subprocess
from tempfile import NamedTemporaryFile
import zlib

from .storage import child, digest, plain, read_json, write_json


DEVICES = ('CPU', 'OPTIX', 'CUDA', 'METAL', 'HIP', 'ONEAPI')


def resolve_device(requested, record):
    previous = record.get('mode')
    device = requested or previous or 'CPU'
    if device not in DEVICES or (previous is not None and previous != device):
        raise ValueError('本地设备不可用或与已有帧不符，请用原设备续渲或新建运行')
    return device


def _rgb_stream(src, width, height):
    """Parse only the non-interlaced, 8-bit RGB subset written by our scenes."""
    if src.read(8) != b'\x89PNG\r\n\x1a\n':
        return False
    expected_header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    stride = 1 + 3 * width
    expected = stride * height
    decoder = zlib.decompressobj()
    count = 0
    first = True
    while True:
        length, tag = struct.unpack('>I4s', src.read(8))
        if length > 16 * 1024 * 1024:
            return False
        data = src.read(length)
        if len(data) != length or src.read(4) != struct.pack('>I', zlib.crc32(tag + data)):
            return False
        if first:
            if tag != b'IHDR' or data != expected_header:
                return False
            first = False
        elif tag == b'IDAT':
            while data:
                block = decoder.decompress(data, 1024 * 1024)
                if decoder.unused_data or count + len(block) > expected:
                    return False
                if any(code > 4 for code in block[(-count) % stride::stride]):
                    return False
                count += len(block)
                data = decoder.unconsumed_tail
        elif tag == b'IEND':
            return length == 0 and count == expected and decoder.eof and not src.read(1)
        elif tag[:1].isupper() or tag == b'acTL':
            return False


def valid_png(path: Path, width: int, height: int) -> bool:
    try:
        plain(path.parent)
        plain(path)
        if path.is_file():
            with path.open('rb') as src:
                return _rgb_stream(src, width, height)
    except (OSError, ValueError, struct.error, zlib.error):
        return False
    return False


def _gaps(folder, spec, numbers):
    frames = child(folder, 'frames')
    for i in numbers:
        path = plain(frames / f'frame_{i:04d}.png')
        if path.exists() and not path.is_file():
            raise ValueError(f'帧路径不是普通文件 {path}')
        if not valid_png(path, spec['width'], spec['height']):
            yield i


def missing(folder: Path, spec: dict):
    return list(_gaps(folder, spec, range(1, spec['frames'] + 1)))


def _bind(folder, spec, device):
    """The caller holds the run lock. Never adopt frames from a different render."""
    if device not in DEVICES:
        raise ValueError('请选择支持的 Cycles 设备')
    binding = {key: spec[key] for key in ('width', 'height', 'frames', 'fps', 'samples')}
    binding.update(sha256=digest(child(folder, 'scene.blend')), device=device)
    record = child(folder, 'render.json')
    frames = child(folder, 'frames')
    frames.mkdir(exist_ok=True)
    if record.exists():
        if read_json(record) != binding:
            raise ValueError('工程、设备或规格已变化，请另建任务')
    else:
        if any(frames.glob('frame_*.png')):
            raise ValueError('已有帧缺少渲染记录，拒绝混用')
        write_json(record, binding)


def render(blender: str, folder: Path, spec: dict, device: str, progress=None, *, numbers=None):
    """Report verified progress per batch. Preserve good PNGs after a failed invocation."""
    total = spec['frames']
    if numbers is not None:
        if (not isinstance(numbers, list) or not numbers
                or any(type(i) is not int or not 1 <= i <= total for i in numbers)):
            raise ValueError(f'关键帧必须是 1 到 {total} 的整数列表')
    _bind(folder, spec, device)
    todo = missing(folder, spec)
    done = total - len(todo)
    if numbers is not None:
        todo = sorted(set(todo).intersection(numbers))
    if progress:
        progress(done, total)
    batch_size = 12
    for offset in range(0, len(todo), batch_size):
        batch = todo[offset:offset + batch_size]
        for i in batch:
            path = child(folder, 'frames', f'frame_{i:04d}.png')
            if path.exists() and path.stat().st_nlink > 1:
                raise ValueError(f'拒绝覆盖硬链接 {path}')
        args = [blender, '-b', '--factory-startup', '--disable-autoexec',
                str((folder / 'scene.blend').resolve()), '-E', 'CYCLES',
                '-o', '//frames/frame_####', '-F', 'PNG', '-x', '1',
                '-f', ','.join(map(str, batch)), '--', '--cycles-device', device,
                '--cycles-print-stats']
        with NamedTemporaryFile(dir=folder, prefix='render-', suffix='.log', delete=False) as log:
            try:
                subprocess.run(args, check=True, stdout=log, stderr=subprocess.STDOUT)
            except subprocess.CalledProcessError as err:
                raise RuntimeError(f'Blender 退出码 {err.returncode}，日志 {log.name}') from err
        bad = list(_gaps(folder, spec, batch))
        if bad:
            raise RuntimeError(f'渲染后缺帧或坏帧 {bad}，日志 {log.name}')
        done += len(batch)
        if progress:
            progress(done, total)

"""Storage primitives for private workspaces and copies crossing an SMB boundary."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import time


def identifier(value, limit=32):
    if (not isinstance(value, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', value)
            or len(value) > limit or re.fullmatch(r'con|prn|aux|nul|com\d|lpt\d', value)):
        raise ValueError(f'无效标识 {value!r}，请用小写字母、数字、短横线或下划线')
    return value


def plain(path):
    """Check each untrusted path component before traversal, including NTFS junctions."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return path
    if (not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode))
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f'拒绝链接或特殊文件 {path.name}')
    return path


def child(root, *names):
    path = plain(root)
    for name in names:
        if name in ('', '.', '..') or any(c in name for c in '/\\:\0'):
            raise ValueError('无效的子路径')
        path = plain(path / name)
    return path


def digest(path):
    h = hashlib.sha256()
    with plain(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('JSON 字段不能重复')
    return obj


def _invalid(value):
    raise ValueError(f'无效数值 {value}')


def read_json(path):
    with plain(path).open('rb') as f:
        data = f.read(4 * 1024 * 1024 + 1)
    if len(data) > 4 * 1024 * 1024:
        raise ValueError('清单超过 4 MiB')
    obj = json.loads(data.decode('utf-8-sig'), object_pairs_hook=_unique, parse_constant=_invalid)
    if not isinstance(obj, dict):
        raise ValueError('预期 JSON 对象')
    return obj


@contextmanager
def _staged(path, prefix):
    """Only clean up the file this invocation created, never a colliding name."""
    temp = path.with_name(prefix + secrets.token_hex(8))
    with temp.open('xb') as stream:
        original = temp.lstat()
        try:
            yield temp, stream
        except BaseException:
            stream.close()
            try:
                if os.path.samestat(original, temp.lstat()):
                    temp.unlink()
            except FileNotFoundError:
                pass
            raise


def write_json(path, data):
    plain(path)
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2)
    with _staged(path, '.write-') as (temp, stream):
        with stream:
            stream.write((encoded + '\n').encode('utf-8'))
        # Windows SMB readers may briefly hold status.json without delete sharing.
        for attempt in range(5):
            try:
                temp.replace(path)
                return
            except PermissionError:
                if sys.platform != 'win32' or attempt == 4:
                    raise
                time.sleep(.05 * (2 ** attempt))


def copy_checked(source, dest, expected, *, max_bytes=None):
    """Copy within a locked batch. Bound writes even if the source grows in flight."""
    if plain(dest).exists():
        if max_bytes is not None and dest.stat().st_size > max_bytes:
            raise ValueError(f'已有文件超出上限 {dest.name}')
        if digest(dest) != expected:
            raise ValueError(f'已有文件与清单不符 {dest.name}')
        return
    with _staged(dest, '.copy-') as (temp, dst):
        with dst, plain(source).open('rb') as src:
            remaining = max_bytes
            while True:
                count = 1024 * 1024
                if remaining is not None:
                    if remaining < 0:
                        raise ValueError('复制限制不能为负数')
                    count = min(count, remaining + 1)
                block = src.read(count)
                if not block:
                    break
                if remaining is not None:
                    if len(block) > remaining:
                        raise ValueError(f'传输超出上限 {dest.name}')
                    remaining -= len(block)
                dst.write(block)
        if digest(temp) != expected:
            raise ValueError(f'传输校验失败 {dest.name}')
        if plain(dest).exists():
            raise FileExistsError(dest)
        temp.rename(dest)


@contextmanager
def lock(folder):
    """Kernel releases the exclusive lock on exit, including after a crash."""
    with child(folder, '.lock').open('a+b') as f:
        try:
            if os.name == 'nt':
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('任务已被占用，检查已有进程') from exc
        yield

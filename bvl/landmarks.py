"""Measure local edges in a fixed composition. A match does not identify the object."""
from pathlib import Path
import re
from statistics import median
import struct
import subprocess

from .storage import plain


def _unit(value):
    return type(value) in (float, int) and 0 <= value <= 1


def validate(anchors):
    if not isinstance(anchors, list) or not anchors:
        raise ValueError('至少指定一个测量点')
    seen = set()
    for a in anchors:
        if not isinstance(a, dict) or a.keys() != {'id', 'axis', 'ref', 'sample', 'edge', 'tolerance'}:
            raise ValueError('测量点需包含 id、axis、ref、sample、edge、tolerance')
        name = a['id']
        if (not isinstance(name, str) or not re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_-]{0,47}', name)
                or name in seen):
            raise ValueError('测量点 ID 无效或重复')
        seen.add(name)
        if a['axis'] not in ('x', 'y') or a['edge'] not in ('rise', 'fall', 'either'):
            raise ValueError(f'{name} 测量方向或边缘类型无效')
        if not _unit(a['tolerance']):
            raise ValueError(f'{name} 容差应为 0 至 1 的比例')
        for key in ('ref', 'sample'):
            box = a[key]
            if (not isinstance(box, list) or len(box) != 4 or not all(map(_unit, box))
                    or box[0] >= box[2] or box[1] >= box[3]):
                raise ValueError(f'{name} 的 {key} 需为归一化范围 [左,上,右,下]')


def _gray(path):
    """Force PNG input on a single open stream, including for names containing %."""
    error = f'无法读取完整 PNG 文件 {path.name}'
    if not plain(path).is_file():
        raise ValueError(error)
    with path.open('rb') as stream:
        head = stream.read(24)
        if len(head) != 24 or head[:16] != b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR':
            raise ValueError(error)
        w, h = struct.unpack('>II', head[16:])
        if not (0 < w <= 8192 and 0 < h <= 8192):
            raise ValueError('PNG 长宽须在 1 到 8192 像素之间')
        stream.seek(-12, 2)
        if stream.read() != b'\0\0\0\0IEND\xaeB\x60\x82':
            raise ValueError(error)
        stream.seek(0)
        cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-f', 'png_pipe',
               '-err_detect', 'crccheck+explode', '-noautorotate', '-i', 'pipe:0',
               '-frames:v', '1', '-pix_fmt', 'gray', '-f', 'rawvideo', 'pipe:1']
        result = subprocess.run(cmd, stdin=stream, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode or result.stderr or len(result.stdout) != w*h:
        raise ValueError(error)
    return w, h, result.stdout


def _position(image, box, axis, edge):
    w, h, data = image
    left, top, right, bottom = (round(v*n) for v, n in zip(box, (w, h, w, h)))
    if left >= right or top >= bottom:
        return None
    if axis == 'x':
        start, size = left, w
        values = [median(data[top*w+x:bottom*w+x:w]) for x in range(left, right)]
    else:
        start, size = top, h
        values = [median(data[y*w+left:y*w+right]) for y in range(top, bottom)]
    if len(values) < 4:
        return None

    # Compare narrow bands either side of a boundary at full image resolution.
    span = min(max(1, round(size/400)), len(values)//4)
    scores = {}
    for i in range(span, len(values)-span+1):
        jump = (sum(values[i:i+span]) - sum(values[i-span:i])) / span
        scores[i] = abs(jump) if edge == 'either' else jump if edge == 'rise' else -jump
    best = max(scores, key=scores.get)
    # Reject weak contrast and rival peaks outside the same local transition.
    if best <= span or len(values)-best <= span:
        return None
    if scores[best] < 8 or any(abs(i-best) > span and v >= .9*scores[best]
                               for i, v in scores.items()):
        return None
    return (start+best) / size


def measure(reference: Path, actual: Path, anchors: list) -> list:
    """Return signed offsets in fractions of full image width (x) or height (y)."""
    validate(anchors)
    source, render = _gray(Path(reference)), _gray(Path(actual))
    if source[0]*render[1] != source[1]*render[0]:
        raise ValueError('参考图和试帧宽高比不一致')
    rows = []
    for a in anchors:
        axis, edge = a['axis'], a['edge']
        ref = _position(source, a['ref'], axis, edge)
        sample = _position(render, a['sample'], axis, edge)
        delta, status = None, 'uncertain'
        if ref is not None and sample is not None:
            delta = sample - ref
            status = 'ok' if abs(delta) <= a['tolerance'] + 1e-12 else 'drift'
        rows.append(dict(id=a['id'], axis=axis, reference=ref, actual=sample,
                         delta=delta, tolerance=a['tolerance'], status=status))
    return rows


def reference(path, anchors):
    """Measure the intended layout before the first blockout is available."""
    validate(anchors)
    pixels = _gray(path)
    positions = {}
    for anchor in anchors:
        name = anchor['id']
        value = _position(pixels, anchor['ref'], anchor['axis'], anchor['edge'])
        if value is None:
            raise ValueError(f'参考图中 {name} 边缘不明确，请先检查搜索框')
        positions[name] = value
    return positions

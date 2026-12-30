"""Read the relative roll of centered, same-lens A/B cameras from pixels."""
import math
from operator import mul
from pathlib import Path
import struct
import subprocess

WIDTH, HEIGHT = 320, 180
RADII = range(22, 88, 8)
TOLERANCE = 1.0


def _decode(folder, count):
    files = [folder / f'frame_{i:04d}.png' for i in range(1, count + 1)]
    if set(folder.glob('frame_*.png')) != set(files):
        raise ValueError('frame_sequence')
    size = None
    for path in files:
        with path.open('rb') as f:
            header = f.read(24)
        if len(header) != 24 or header[:16] != b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR':
            raise ValueError('invalid_png')
        w, h = struct.unpack('>II', header[16:])
        if not w or w * 9 != h * 16 or size not in (None, (w, h)):
            raise ValueError('frame_dimensions')
        size = w, h
    raw = subprocess.check_output([
        'ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-start_number', '1',
        '-i', 'frame_%04d.png', '-frames:v', str(count),
        '-vf', f'scale={WIDTH}:{HEIGHT}:flags=area', '-pix_fmt', 'gray',
        '-f', 'rawvideo', 'pipe:1'], cwd=folder, stderr=subprocess.PIPE, timeout=120)
    if len(raw) != count * WIDTH * HEIGHT:
        raise ValueError('incomplete_decode')
    return raw


def _sample(image, x, y):
    i = int(y) * WIDTH + int(x)
    dx, dy = x - int(x), y - int(y)
    return ((1 - dy) * ((1 - dx) * image[i] + dx * image[i + 1])
            + dy * ((1 - dx) * image[i + WIDTH] + dx * image[i + WIDTH + 1]))


def _signature(image):
    # Increasing angle is clockwise in image coordinates. Keep every ring
    # inside both views, and remove smooth gradients with a circular filter.
    values = []
    for deg in range(360):
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        for r in RADII:
            values.append(_sample(image, (WIDTH - 1)/2 + r*c, (HEIGHT - 1)/2 + r*s))
    step = 9 * len(RADII)
    detail = [v - (values[i - step] + values[(i + step) % len(values)]) / 2
              for i, v in enumerate(values)]
    return detail, math.sqrt(sum(v*v for v in detail))


def _estimate(a, b):
    """Full-turn normalized correlation. No access to animation or target angles."""
    left, x = _signature(a)
    right, y = _signature(b)
    if min(x, y) < 2 * math.sqrt(len(left)):
        return None, 'low_contrast'
    loop = right + right
    scores = [sum(map(mul, left, loop[i:i + len(left)])) / (x*y)
              for i in range(0, len(left), len(RADII))]
    k = scores.index(max(scores))
    peak = scores[k]
    if peak < 0.65:
        return None, 'weak_match'
    # Reject competing peaks at least four degrees away and flat plateaus.
    lo, hi = scores[k - 1], scores[(k + 1) % 360]
    curvature = 2 * peak - lo - hi
    if curvature <= 1e-9 or peak - max((scores + scores)[k + 4:k + 357]) < 0.02:
        return None, 'ambiguous'
    # Refine a one-degree sample with a parabola through its two neighbors.
    offset = (hi - lo) / (2 * curvature)
    return (k + offset + 180) % 360 - 180, None


def measure(folder, expected):
    """Check every pair. Missing evidence never counts as zero rotation or error."""
    expected = list(expected)
    report = dict(status='unverified', max_error_deg=None, tolerance_deg=TOLERANCE, frames=[])
    if not expected or any(type(v) not in (float, int) or not -25 <= v <= 25 for v in expected):
        return dict(report, reason='invalid_expected')
    n = len(expected)
    try:
        raw = _decode(Path(folder), 2*n)
    except ValueError as exc:
        return dict(report, reason=str(exc))
    except (OSError, subprocess.SubprocessError):
        return dict(report, reason='decode_failed')
    size = WIDTH * HEIGHT
    for i, target in enumerate(expected):
        angle, reason = _estimate(raw[i*size:(i+1)*size], raw[(n+i)*size:(n+i+1)*size])
        row = dict(frame=i + 1, expected_deg=target, measured_deg=None, error_deg=None,
                   status='unverified', reason=reason)
        if angle is not None:
            error = abs(angle - target)
            row.update(measured_deg=round(angle, 4), error_deg=round(error, 4),
                       status='matched' if error <= TOLERANCE else 'review')
        report['frames'].append(row)
    states = {row['status'] for row in report['frames']}
    if 'unverified' not in states:
        report.update(status='review' if 'review' in states else 'matched',
                      max_error_deg=max(row['error_deg'] for row in report['frames']))
    return report

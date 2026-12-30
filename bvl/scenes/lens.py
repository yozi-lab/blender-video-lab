"""Blender-independent camera validation and frame sampling. World units are metres."""
import math
from typing import NamedTuple, Optional


RANGES = {
    'sensor_mm': (1, 100), 'lens_mm': (5, 1000), 'end_lens_mm': (5, 1000),
    'f_stop': (.1, 64), 'orbit_deg': (-1440, 1440), 'roll_deg': (-180, 180),
    'shift_x': (-2, 2), 'shift_y': (-2, 2),
    'shutter_deg': (0, 360), 'exposure_ev': (-8, 8),
    'clip_start': (.0001, 100000), 'clip_end': (.001, 1000000)
}
DOF = {'focus', 'focus_to', 'rack', 'blades', 'f_stop'}
FIELDS = RANGES.keys() | DOF | {'position', 'end', 'aim', 'aim_offset', 'ease', 'dof'}
NEAR, FAR = .01, 1000


class Pose(NamedTuple):
    position: tuple
    aim: tuple
    lens_mm: float
    focus_distance: Optional[float]


def _number(key, x, low, high):
    if type(x) not in (float, int) or not low <= x <= high:
        raise ValueError(f'cinema.{key} 应在 {low} 到 {high} 之间')


def _point(key, value):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(f'cinema.{key} 应为三维坐标')
    for x in value:
        _number(key, x, -1000000, 1000000)


def anchors(config):
    """Names the scene builder must supply. Literal points need no lookup."""
    points = [config.get('aim', 'subject'), config.get('focus'), config.get('focus_to')]
    return {p for p in points if isinstance(p, str)}


def _ease(u, mode):
    return u if mode == 'linear' else u*u*(3 - 2*u)


def validate(config, frames):
    if not isinstance(config, dict) or config.keys() - FIELDS:
        raise ValueError('cinema 需要有效的镜头参数，请检查未知字段')
    if type(frames) is not int or not 1 <= frames <= 9999:
        raise ValueError('cinema 镜头应为 1 到 9999 帧')
    _point('position', config.get('position'))
    for key in ('end', 'aim_offset'):
        if key in config:
            _point(key, config[key])
    for key in ('aim', 'focus', 'focus_to'):
        if key not in config:
            continue
        target = config[key]
        if isinstance(target, str):
            if (not 1 <= len(target) <= 128 or target.strip() != target
                    or any(c in '/\\:' or not c.isprintable() for c in target)):
                raise ValueError(f'cinema.{key} 的锚点名称无效')
        else:
            _point(key, target)
    for key, limits in RANGES.items():
        if key in config:
            _number(key, config[key], *limits)
    if config.get('clip_start', NEAR) >= config.get('clip_end', FAR):
        raise ValueError('cinema.clip_end 必须大于 clip_start')
    if 'end' in config and 'orbit_deg' in config:
        raise ValueError('cinema.end 和 orbit_deg 不能同时设置')
    if frames == 1 and any(k in config for k in ('end', 'orbit_deg', 'end_lens_mm', 'rack')):
        raise ValueError('单帧不能指定摄影机运动、变焦或拉焦')
    ease = config.get('ease', 'smooth')
    if ease not in ('smooth', 'linear'):
        raise ValueError('cinema.ease 只支持 smooth 和 linear')
    if 'orbit_deg' in config:
        steps = frames - 1
        i = steps // 2
        max_step = _ease((i+1)/steps, ease) - _ease(i/steps, ease)
        if not config['orbit_deg'] or abs(config['orbit_deg'])*max_step >= 180:
            raise ValueError('环绕角度须非零，单帧转角须小于 180°')
    if type(config.get('dof', False)) is not bool:
        raise ValueError('cinema.dof 应为布尔值')
    if config.get('dof') is False and DOF.intersection(config):
        raise ValueError('关闭景深时不可指定对焦目标、拉焦或光圈')
    blades = config.get('blades', 0)
    if type(blades) is not int or (blades != 0 and not 3 <= blades <= 16):
        raise ValueError('cinema.blades 应为 0 或 3 到 16 的整数')
    if 'focus_to' in config or 'rack' in config:
        rack = config.get('rack')
        if ('focus_to' not in config or not isinstance(rack, list) or len(rack) != 2
                or any(type(v) is not int for v in rack) or not 1 <= rack[0] < rack[1] <= frames):
            raise ValueError('拉焦须同时给出 focus_to 和递增的镜内起止帧 rack')
    if not anchors(config):
        start = _pose(config, 0, 1, {}, None)
        if frames > 1:
            last = _pose(config, 1, frames, {}, start.aim)
            if 'end' in config:
                _check_segment(_delta(start.aim, start.position), _delta(last.aim, last.position),
                               config.get('clip_start', NEAR))


def _target(value, points):
    if not isinstance(value, str):
        return value
    if value not in points:
        raise ValueError(f'摄影机找不到锚点 {value}')
    point = list(points[value])
    _point(value, point)
    return point


def _delta(a, b):
    return tuple(x-y for x, y in zip(a, b))


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _lerp(a, b, t):
    return a + (b-a)*t


def _crosses_pole(a, b):
    # The closest approach to the vertical axis can occur between two
    # samples even when neither endpoint points steeply up or down.
    if _dot(a[:2], b[:2]) >= 0:
        return False
    delta = _delta(b[:2], a[:2])
    t = -_dot(a[:2], delta) / _dot(delta, delta)
    x, y, z = (_lerp(x, y, t) for x, y in zip(a, b))
    return math.hypot(x, y) <= abs(z) * .01


def right_axes(poses, *, orbit):
    """Choose the continuous horizontal camera-right axis before applying roll."""
    axes = []
    previous = right = None
    sign = 1
    for pose in poses:
        direction = _delta(pose.aim, pose.position)
        x, y, z = direction
        radius = math.hypot(x, y)
        if radius > abs(z) * 1e-7:
            # An orbit follows an arc even if the chord would cross a pole.
            if not orbit and previous is not None and _crosses_pole(previous, direction):
                sign *= -1
            right = (sign*y/radius, -sign*x/radius, 0)
            previous = direction
        axes.append(right)
    # Hold the previous azimuth at a pole. For an overhead start, look
    # ahead to the first defined heading, or use world X for a fixed view.
    initial = next((axis for axis in axes if axis is not None), (1, 0, 0))
    return [axis or initial for axis in axes]


def _check_segment(previous, current, near):
    """A valid endpoint on each side of the target can still hide a crossing."""
    diff = _delta(current, previous)
    length_squared = _dot(diff, diff)
    if not length_squared:
        return
    u = -_dot(previous, diff) / length_squared
    if 0 < u < 1 and math.hypot(*(x+u*y for x, y in zip(previous, diff))) <= near:
        raise ValueError('相机轨迹过于接近瞄准点')


def _pose(c, t, frame, points, first_aim):
    aim = tuple(x+y for x,y in zip(_target(c.get('aim', 'subject'), points),
                                    c.get('aim_offset', (0,0,0))))
    start = c['position']
    if 'orbit_deg' in c:
        x,y,z = _delta(start, first_aim or aim)
        if math.hypot(x,y) < .0001:
            raise ValueError('环绕半径过小')
        angle = math.radians(t * c['orbit_deg'])
        co, si = math.cos(angle), math.sin(angle)
        pos = (aim[0]+co*x-si*y, aim[1]+si*x+co*y, aim[2]+z)
    else:
        pos = tuple(_lerp(a,b,t) for a,b in zip(start, c.get('end', start)))
    direction = _delta(aim, pos)
    distance = math.hypot(*direction)
    near, far = c.get('clip_start', NEAR), c.get('clip_end', FAR)
    if not near < distance < far:
        raise ValueError('摄影机与瞄准点重合或瞄准点超出裁切范围')
    lens = c.get('lens_mm', 50)
    depth = None
    if c.get('dof', bool(DOF.intersection(c))):
        # Blender's focus plane is perpendicular to the optical axis.
        depth = _dot(_delta(_target(c.get('focus', aim), points), pos), direction) / distance
        if 'rack' in c:
            f0, f1 = c['rack']
            u = _ease(max(0, min(1, (frame-f0)/(f1-f0))), c.get('ease', 'smooth'))
            end = _dot(_delta(_target(c['focus_to'], points), pos), direction) / distance
            depth = _lerp(depth, end, u)
        if not near < depth < far:
            raise ValueError('焦平面位于摄影机后方或超出裁切范围')
    return Pose(pos, aim, _lerp(lens, c.get('end_lens_mm', lens), t), depth)


def trajectory(config, frames, positions=None):
    """Yield one pose per frame. positions(i) resolves animated world-space anchor origins."""
    validate(config, frames)
    first_aim = previous = None
    for i in range(1, frames+1):
        t = _ease((i-1)/max(1, frames-1), config.get('ease', 'smooth'))
        try:
            pose = _pose(config, t, i, positions(i) if positions else {}, first_aim)
            vector = _delta(pose.aim, pose.position)
            if previous is not None:
                _check_segment(previous, vector, config.get('clip_start', NEAR))
            previous = vector
            first_aim = first_aim or pose.aim
        except ValueError as exc:
            raise ValueError(f'cinema F{i} {exc}') from exc
        yield pose

"""Allow-listed scene options. This module also runs outside Blender."""

from . import layout

LEGACY = ('wheel', 'orrery')
TEMPLATES = LEGACY + layout.SETS
CHOICES = {
    'scene': TEMPLATES,
    'atelier': ('model', 'surface', 'light'),
    'camera': ('static', 'push', 'orbit', 'detail'),
    'lighting': ('studio', 'dusk'),
    'palette': ('brass', 'porcelain'),
}
DIMENSIONS = {'frames', 'width', 'height', 'fps', 'samples'}
FIELDS = DIMENSIONS | set(CHOICES) | layout.SET_FIELDS | {
    'id', 'description', 'subtitle', 'motion', 'cinema', 'framing', 'look_frames'}


def validate(shot):
    """Validate a flattened shot. Project-level limits are checked by project.py."""
    if not isinstance(shot, dict) or 'scene' not in shot:
        raise ValueError('镜头需要指定 scene')
    for key, value in shot.items():
        if key not in FIELDS:
            raise ValueError(f'未知镜头字段 {key}')
        if key in CHOICES and value not in CHOICES[key]:
            raise ValueError(f'{key} 可选值为 {", ".join(CHOICES[key])}')
    for key in DIMENSIONS:
        if type(shot.get(key)) is not int or shot[key] < 1:
            raise ValueError(f'{key} 必须是正整数')
    if 'atelier' in shot and shot['scene'] != 'orrery':
        raise ValueError('atelier 仅用于行星仪')
    events = shot.get('look_frames', [])
    if (not isinstance(events, list) or len(events) > 64 or
            any(type(n) is not int or not 1 <= n <= shot['frames'] for n in events)
            or len(events) != len(set(events))):
        raise ValueError('look_frames 须为镜头内不重复的帧号，最多 64 个')
    motion = shot.get('motion', 1)
    if type(motion) not in (int, float) or not -4 <= motion <= 4:
        raise ValueError('motion 须为 -4 至 4 的数值')
    layout.validate(shot)

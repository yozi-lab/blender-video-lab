"""One-based shot frames shared by the offline viewer and optional proof renders."""
from .project import integer


def keyframes(count, events):
    integer(count, '镜头帧数', 1, 9999)
    selected = {1, (count + 1) // 2, count}
    for number in events:
        selected.add(integer(number, '事件帧', 1, count))
    return sorted(selected)


def proof_frames(shots, events, only=None):
    """Resolve the complete selection before rendering even the first shot."""
    chosen = {s['id']: s['frames'] for s in shots if only is None or only == s['id']}
    if not chosen or not isinstance(events, dict) or events.keys() - chosen.keys():
        raise ValueError('事件帧只能指定本次选中的镜头')
    if any(not isinstance(numbers, list) for numbers in events.values()):
        raise ValueError('每镜事件帧必须是帧号列表')
    return {key: keyframes(count, events.get(key, ())) for key, count in chosen.items()}

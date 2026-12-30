"""Pure scene and asset contracts. Only controller-resolved revision IDs enter shots."""
from ..assets import reference
from ..storage import identifier
from . import lens

SETS = ('product', 'outdoor')
SET_FIELDS = {'instances', 'environment', 'ground', 'tiling_m', 'seed', 'scatter', 'sun',
              'grass', 'ground_radius_m'}
DETAIL = ('close', 'medium', 'wide')


def _num(x, low, high, field):
    if type(x) not in (int, float) or not low <= x <= high:
        raise ValueError(f'{field} 应在 {low} 到 {high} 之间')


def _vector(value, field):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(field + ' 需要 3 个坐标')
    for x in value:
        _num(x, -10000, 10000, field)


def _fields(obj, allowed, name):
    if not isinstance(obj, dict) or obj.keys() - allowed:
        raise ValueError(f'{name} 格式或字段无效')


def references(shot):
    refs = {}
    def add(key, kind):
        if refs.setdefault(reference(key), kind) != kind:
            raise ValueError(f'同一资产不能指定为不同类型 {key}')
    for item in shot.get('instances', []):
        add(item.get('model'), 'model')
        if 'material' in item:
            add(item['material'], 'pbr')
    if 'ground' in shot:
        add(shot['ground'], 'pbr')
    if 'environment' in shot:
        add(shot['environment'].get('hdri'), 'hdri')
    return refs


def _set(shot):
    objects = shot.get('instances')
    if not isinstance(objects, list) or not 1 <= len(objects) <= 64:
        raise ValueError('资产场景要求 1～64 个 instances')
    names = set()
    for item in objects:
        _fields(item, {'id','model','material','location','rotation_deg','height_m','scale',
                       'move_to','turn_deg','detail'}, '实例')
        key = identifier(item.get('id'))
        if key in names or key == 'subject':
            raise ValueError(f'实例名重复或为保留名 {key}')
        names.add(key)
        for field in ('location','rotation_deg','move_to'):
            if field in item:
                _vector(item[field], field)
        if 'scale' in item and 'height_m' in item:
            raise ValueError('height_m 和 scale 不能同时指定')
        for field in ('scale','height_m'):
            if field in item:
                _num(item[field], .00001, 10000, field)
        if 'turn_deg' in item:
            _num(item['turn_deg'], -3600, 3600, 'turn_deg')
        if ('move_to' in item or 'turn_deg' in item) and shot['frames'] == 1:
            raise ValueError('单帧场景不接受物体运动')
        if 'detail' in item and item['detail'] not in DETAIL:
            raise ValueError('detail 须为 close、medium 或 wide')
    if 'camera' in shot or 'palette' in shot or 'motion' in shot:
        raise ValueError('资产场景使用 cinema 和实例参数，不接受旧模板的相机、配色或转速')
    if 'environment' in shot:
        env = shot['environment']
        _fields(env, {'hdri','strength','rotation_deg'}, 'environment')
        _num(env.get('strength', 1), 0, 100, 'strength')
        _num(env.get('rotation_deg', 0), -360, 360, 'rotation_deg')
    if 'tiling_m' in shot:
        if 'ground' not in shot:
            raise ValueError('tiling_m 需要地表材质 ground')
        _num(shot['tiling_m'], .001, 10000, 'tiling_m')
    if shot['scene'] == 'outdoor':
        if 'lighting' in shot:
            raise ValueError('户外场景请使用 sun 参数')
        sun = shot.get('sun', {})
        _fields(sun, {'elevation_deg','azimuth_deg','energy','angle_deg'}, 'sun')
        for field, low, high in [('elevation_deg', 0, 90), ('azimuth_deg', -360, 360),
                                 ('energy', 0, 50), ('angle_deg', .01, 90)]:
            if field in sun:
                _num(sun[field], low, high, field)
        if 'ground_radius_m' in shot:
            _num(shot['ground_radius_m'], .1, 10000, 'ground_radius_m')
        for field, limit in [('seed', 2147483647), ('scatter', 500), ('grass', 5000)]:
            value = shot.get(field, 0)
            if type(value) is not int or not 0 <= value <= limit:
                raise ValueError(f'{field} 应为 0～{limit} 的整数')
    elif shot.keys() & {'sun','scatter','seed','grass','ground_radius_m'}:
        raise ValueError('日光和散布仅适用于 outdoor')
    references(shot)
    return names


def validate(shot):
    names = None
    if shot['scene'] in SETS:
        names = _set(shot)
    elif shot.keys() & SET_FIELDS:
        raise ValueError('该模板不支持资产场景参数')
    if 'cinema' in shot:
        if 'camera' in shot:
            raise ValueError('cinema 与旧 camera 预设互斥')
        cfg = shot['cinema']
        lens.validate(cfg, shot['frames'])
        if names and lens.anchors(cfg) - names - {'subject'}:
            raise ValueError('摄影机引用了未声明的实例')
    if 'framing' in shot:
        framing = shot['framing']
        _fields(framing, {'subjects','safe'}, 'framing')
        ids = framing.get('subjects')
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 64
                or any(not isinstance(s, str) or not s.strip() or len(s)>63 for s in ids)
                or len(set(ids)) != len(ids) or (names and set(ids)-names)):
            raise ValueError('framing.subjects 需要非重复的物体名或已声明实例 ID')
        safe = framing.get('safe', [.05,.05,.95,.95])
        if not isinstance(safe, list) or len(safe) != 4:
            raise ValueError('safe 需要左、下、右、上四条边界')
        for value in safe:
            _num(value, 0, 1, 'safe')
        if safe[0] >= safe[2] or safe[1] >= safe[3]:
            raise ValueError('safe 边界必须围成有效范围')

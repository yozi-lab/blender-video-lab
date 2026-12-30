"""Keep the exterior terrain out of the west gallery in the interior shot only."""
import numpy as np


# Candidate 7. The sixth nearby outcrop (.174) stays below the paving.
ROCKS = ('130', '131', '172', '189', '199')
CUT = ((80, False), (81, True), (132, True), (133, False))


def _lower(obj):
    if obj.data.users != 1 or obj.data.shape_keys or obj.modifiers or obj.animation_data:
        raise ValueError(f'检查场地底图变化 {obj.name}')
    points = np.empty(3*len(obj.data.vertices), dtype=np.float32)
    obj.data.vertices.foreach_get('co', points)
    points = points.reshape(-1, 3)
    pose = np.array(obj.matrix_world)
    x, y, z = (points @ pose[:3, :3].T + pose[:3, 3]).T
    # Preserve the valley and both portals. The rails and existing gravel remain intact.
    mask = (-54 <= x) & (x < 0) & (abs(y) < 3.85) & (z > -.32)
    if not mask.any():
        raise ValueError(f'未找到洞段内的地形 {obj.name}')
    obj.shape_key_add(name='Basis')
    key = obj.shape_key_add(name='Inside | below track bed', from_mix=False)
    points[mask] += (-.32-z[mask])[:, None] * np.linalg.inv(pose[:3, :3])[:, 2]
    key.data.foreach_set('co', points.ravel())
    for frame, active in CUT:
        key.value = float(active)
        key.keyframe_insert(data_path='value', frame=frame)
    return int(mask.sum())


def dress(scene):
    """Apply once to a new assembly. Only touch the two landscape meshes and five outcrops."""
    scene.objects['bvl.bore.shell']
    counts = {name: _lower(scene.objects[name]) for name in
              ('Forest floor', 'Scoured wheel paths • west')}
    for suffix in ROCKS:
        rock = scene.objects['Gneiss outcrop.'+suffix]
        if rock.animation_data or rock.hide_render or not -54 < rock.matrix_world.translation.x < 0:
            raise ValueError(f'检查西侧步道岩体 {rock.name}')
        for frame, active in CUT:
            rock.hide_render = active
            rock.keyframe_insert(data_path='hide_render', frame=frame)
    scene.frame_set(scene.frame_current)
    return dict(lowered=counts, outcrops=list(ROCKS))

"""Run in Blender only. Measure world-space geometry after dependency graph evaluation."""
import json
from pathlib import Path
import sys

import bpy
from mathutils.bvhtree import BVHTree
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bvl.clearance import schedule, validate
from bvl.scenes.audit import delivery_errors
from bvl.storage import read_json


class Geometry:
    def __init__(self, name, graph, scale):
        obj = bpy.context.scene.objects.get(name)
        if obj is None or obj.type not in ('MESH', 'CURVE'):
            raise ValueError('找不到网格或曲线 ' + name)
        obj = obj.evaluated_get(graph)
        if obj.hide_render or obj.hide_viewport or any(m.show_render != m.show_viewport for m in obj.modifiers):
            raise ValueError('对象隐藏或视口与渲染修改器开关不同 ' + name)
        self._tree = self._triangles = self._boxes = None
        # Convert an evaluated tube only in memory. Do not keep RNA pointers after release.
        if obj.type == 'CURVE':
            try:
                self._read(obj, obj.to_mesh(), scale)
                self.triangles()
            finally:
                obj.to_mesh_clear()
                self.mesh = None
        else:
            self._read(obj, obj.data, scale)

    def _read(self, obj, mesh, scale):
        self.mesh = mesh
        name = obj.name
        if mesh is None or not mesh.vertices or not mesh.polygons:
            raise ValueError('空网格 ' + name)
        points = np.empty(len(self.mesh.vertices)*3, dtype=np.float32)
        self.mesh.vertices.foreach_get('co', points)
        transform = np.array(obj.matrix_world)
        self.xyz = (points.reshape(-1, 3) @ transform[:3, :3].T + transform[:3, 3]) * scale
        if not np.isfinite(self.xyz).all():
            raise ValueError('非有限坐标 ' + name)
        self.low = self.xyz.min(axis=0)
        self.high = self.xyz.max(axis=0)

    def triangles(self):
        if self._triangles is None:
            if not self.mesh.loop_triangles:
                raise ValueError('网格没有可测三角面')
            triangles = np.empty(len(self.mesh.loop_triangles)*3, dtype=np.int32)
            self.mesh.loop_triangles.foreach_get('vertices', triangles)
            self._triangles = triangles.reshape(-1, 3)
        return self._triangles

    def tree(self):
        if self._tree is None:
            self._tree = BVHTree.FromPolygons(self.xyz.tolist(), self.triangles().tolist(), all_triangles=True)
        return self._tree

    def boxes(self):
        if self._boxes is None:
            xyz = self.xyz[self.triangles()]
            self._boxes = xyz.min(axis=1), xyz.max(axis=1)
        return self._boxes


def support_gap(actor, target, tolerance):
    """Lowest signed vertex height above the uppermost surface on each vertical ray."""
    points = actor.xyz
    inside = np.all((points[:, :2] >= target.low[:2]) & (points[:, :2] <= target.high[:2]), axis=1)
    if not inside.any():
        return None
    tree = target.tree()
    upper = float(target.high[2]) + 1
    # All omitted vertices are necessarily higher than the measured minimum.
    best = float('inf')
    near = points[:, 2] <= target.high[2] + tolerance
    for mask in (inside & near, inside & ~near):
        for x, y, z in points[mask]:
            if z - target.high[2] > best:
                continue
            hit = tree.ray_cast((x, y, upper), (0, 0, -1))[0]
            if hit is not None:
                best = min(best, float(z)-hit.z)
        if best <= tolerance:
            break
    return best if np.isfinite(best) else None


def separation(actor, target, surface):
    """Lower bound on distance. Solid mode encloses the target interior as well."""
    low, high = target.boxes() if surface else (target.low, target.high)
    delta = np.maximum(np.maximum(low-actor.high, actor.low-high), 0.)
    gap = float(np.sqrt(np.min(np.sum(delta*delta, axis=-1))))
    intersects = gap == 0 and bool(actor.tree().overlap(target.tree()))
    return gap, intersects


def sample(rule, actor, targets):
    if rule['kind'] == 'contact':
        values = ((support_gap(actor, obj, rule['tolerance_m']), name, False)
                  for name, obj in targets)
        return min((x for x in values if x[0] is not None), default=(None, None, False))
    distances = []
    for name, obj in targets:
        gap, intersects = separation(actor, obj, rule.get('surface', False))
        if intersects:
            return gap, name, True
        distances.append((gap, name, False))
    return min(distances)


def run(folder):
    plan = read_json(folder/'plan.json')
    validate(plan)
    s = bpy.context.scene
    errors = delivery_errors(bpy, s)
    if errors:
        raise ValueError('、'.join(errors))
    if plan['frames'] != [s.frame_start, s.frame_end] or s.frame_step != 1:
        raise ValueError('清单与工程帧范围不同或帧步长不是 1')
    if len(s.view_layers) != 1:
        raise ValueError('需要单图层工程')
    current = None
    with (folder/'samples.jsonl').open('x', encoding='utf-8') as out:
        for frame, rule in schedule(plan):
            if current != frame:
                current = frame
                s.frame_set(frame)
                graph = bpy.context.evaluated_depsgraph_get()
                meshes = {}
            for name in rule['moving'] + rule['against']:
                if name not in meshes:
                    meshes[name] = Geometry(name, graph, s.unit_settings.scale_length)
            targets = [(name, meshes[name]) for name in rule['against']]
            values = [sample(rule, meshes[name], targets) for name in rule['moving']]
            out.write(json.dumps([frame, rule['id'], values], allow_nan=False)+'\n')


if __name__ == '__main__':
    run(Path(sys.argv[-1]))

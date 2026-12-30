"""Blender side of assembly. Only consumes the validated, normalized job snapshot."""
from array import array
import hashlib
import json
import math
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector, Euler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bvl.parts_blender import _open, _studio, material
from bvl.storage import read_json, write_json


def _mesh(name,p):
    if p['shape']=='tube':
        data = bpy.data.curves.new(name,'CURVE')
        data.dimensions = '3D'
        data.bevel_depth = p['radius']
        data.bevel_resolution = 3
        data.use_fill_caps = True
        path = data.splines.new('POLY')
        path.points.add(len(p['points'])-1)
        for point,xyz in zip(path.points,p['points']):
            point.co = (*xyz,1)
        return data
    data = bpy.data.meshes.new(name)
    if p['shape']=='mesh':
        data.from_pydata(p['vertices'],[],p['faces'])
        if data.validate() or any(poly.area <= 0 for poly in data.polygons):
            raise ValueError(f'网格不合法或面退化 {name}')
    else:
        bm = bmesh.new()
        x,y,z = p['size']
        if p['shape']=='box':
            bmesh.ops.create_cube(bm,size=1,matrix=Matrix.Diagonal((x,y,z,1)))
        else:
            bmesh.ops.create_cone(bm,cap_ends=True,segments=96,
                                  radius1=x/2,radius2=x/2,depth=z)
        bm.to_mesh(data)
        bm.free()
    data.update()
    return data


def _visibility(scene,o,window):
    if not window:
        return
    start,end = window
    if start < scene.frame_start or end > scene.frame_end:
        raise ValueError(f'{o.name} 可见范围超出时间线')
    for f,hidden in ((start-1,True),(start,False),(end+1,True)):
        o.hide_render = hidden
        o.keyframe_insert(data_path='hide_render',frame=f)


def _make(scene,name,parent,origin,rotation):
    obj = bpy.data.objects.new(name,None)
    scene.collection.objects.link(obj)
    if obj.name != name:
        raise ValueError(f'场景对象名冲突 {name}')
    obj.parent = parent
    obj.location = origin
    obj.rotation_euler = rotation
    return obj


def _model(scene,key,module):
    parent = scene.objects[module['parent']] if module['parent'] else None
    root = _make(scene,'bvl.'+key,parent,module['origin'],module['rotation'])
    root['owner'] = module['owner']
    for pid,p in module['parts'].items():
        name = root.name+'.'+pid
        data = _mesh(name,p)
        o = bpy.data.objects.new(name,data)
        if o.name != name:
            raise ValueError(f'场景对象名冲突 {name}')
        scene.collection.objects.link(o)
        o.parent, o.location, o.rotation_euler = root,p['center'],p['rotation']
        o.data.materials.append(material(p['material']))
        if p.get('bevel'):
            mod = o.modifiers.new('Soft edges','BEVEL')
            mod.width,mod.segments = p['bevel'],3
            o.modifiers.new('Normals','WEIGHTED_NORMAL')
        _visibility(scene,o,module['visible_frames'])


def _original(scene, skip):
    # No geometry copy of the potentially very large host scene.
    names = [(o.name,o.type,o.parent.name if o.parent else None)
             for o in scene.objects if o.name not in skip]
    cuts = [(m.frame,m.camera.name if m.camera else '') for m in scene.timeline_markers]
    settings = (scene.frame_start,scene.frame_end,scene.frame_step,
                scene.render.resolution_x,scene.render.resolution_y,sorted(cuts),sorted(names))
    return dict(count=len(names),layout=hashlib.sha256(repr(settings).encode()).hexdigest())


def _build(folder,job):
    modules, make = job['model']['modules'],job['make']
    base = folder/'base.blend'
    if base.exists():
        scene = _open(base)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.frame_end = max((m['visible_frames'] or [1,1])[1] for m in modules.values())
    if job['remove']:
        name = 'bvl.'+make[0]
        for pid in job['remove']:
            bpy.data.objects.remove(scene.objects[name+'.'+pid],do_unlink=True)
        bpy.data.objects.remove(scene.objects[name],do_unlink=True)
    for key in make:
        parent = modules[key]['parent']
        if parent and parent not in scene.objects:
            raise ValueError(f'{key} 的外部父对象不存在 {parent}')
    previous = _original(scene,set())
    for key in make:
        _model(scene,key,modules[key])
    if not base.exists():
        bpy.context.view_layer.update()
        bounds = {}
        for i,o in enumerate(scene.objects):
            if o.type not in {'MESH','CURVE'}:
                continue
            points = [o.matrix_world@Vector(c) for c in o.bound_box]
            bounds[i] = dict(world=list(sum(points,Vector())/8),
                             size=[max(t)-min(t) for t in zip(*points)])
        _studio(scene,bounds)
        scene.frame_end = max((m['visible_frames'] or [1,1])[1] for m in modules.values())
    scene.frame_set(scene.frame_current)
    write_json(folder/'host.json',previous if base.exists() else {})
    if 'FINISHED' not in bpy.ops.wm.save_as_mainfile(filepath=str(folder/'scene.blend'),compress=True):
        raise RuntimeError('保存装配失败')


def _close(a,b,what):
    if len(a)!=len(b) or any(not math.isclose(x,y,abs_tol=2e-5,rel_tol=1.2e-7) for x,y in zip(a,b)):
        raise ValueError(f'{what} 复测偏差过大')


def _placement(obj,parent,center,rotation):
    if (obj.parent.name if obj.parent else None) != parent:
        raise ValueError(f'{obj.name} 父节点错误')
    target = Matrix.Translation(center) @ Euler(rotation,'XYZ').to_matrix().to_4x4()
    for a,b in zip(target,obj.matrix_local):
        _close(a,b,obj.name)


def _measure(obj,p,graph):
    if obj.active_material.get('preset') != p['material']:
        raise ValueError(f'{obj.name} 材质不符')
    if p['shape']=='tube':
        path = obj.data.splines[0]
        if len(path.points)!=len(p['points']):
            raise ValueError('管线节点数量不符')
        for v,point in zip(path.points,p['points']):
            _close(v.co[:3],point,obj.name)
        _close([obj.data.bevel_depth],[p['radius']],obj.name)
    if p['shape']=='mesh':
        if len(obj.data.vertices)!=len(p['vertices']) or len(obj.data.polygons)!=len(p['faces']):
            raise ValueError('网格数量不符')
        for v,point in zip(obj.data.vertices,p['vertices']):
            _close(v.co,point,obj.name)
        for poly,face in zip(obj.data.polygons,p['faces']):
            if list(poly.vertices)!=face:
                raise ValueError(f'{obj.name} 面索引变化')
    evaluated = obj.evaluated_get(graph)
    mesh = evaluated.to_mesh()
    try:
        if not mesh.polygons:
            raise ValueError(f'{obj.name} 缺少实体表面')
        xyz = array('f',[0.0])*(3*len(mesh.vertices))
        mesh.vertices.foreach_get('co',xyz)
        if not all(map(math.isfinite,xyz)):
            raise ValueError('顶点坐标异常')
        size = [max(xyz[i::3])-min(xyz[i::3]) for i in range(3)]
        if 'size' in p:
            _close(size,p['size'],obj.name)
        return dict(size_m=size, material=p['material'], faces=len(mesh.polygons),
                    vertices_sha=hashlib.sha256(xyz).hexdigest())
    finally:
        evaluated.to_mesh_clear()


def _inspect(folder,job):
    scene = _open(folder/'scene.blend')
    graph = bpy.context.evaluated_depsgraph_get()
    report, added, windows, distances = {}, set(), {}, []
    for key,module in job['model']['modules'].items():
        root = scene.objects['bvl.'+key]
        if root.get('owner') != module['owner']:
            raise ValueError('模块归属错误')
        _placement(root,module['parent'],module['origin'],module['rotation'])
        if key in job['make']:
            added.add(root.name)
        values = report[key] = {}
        for pid,p in module['parts'].items():
            obj = scene.objects[root.name+'.'+pid]
            if key in job['make']:
                added.add(obj.name)
            _placement(obj,root.name,p['center'],p['rotation'])
            values[pid] = _measure(obj,p,graph)
            if module['visible_frames']:
                windows[obj.name] = module['visible_frames']
            elif obj.hide_render:
                raise ValueError(f'{obj.name} 被隐藏')
    def anchor(endpoint):
        obj = scene.objects['bvl.'+endpoint[0]]
        return obj.parent.matrix_local @ (obj.matrix_local @ Vector(endpoint[1:]))
    for joint in job['model']['joints']:
        distance = (anchor(joint['a'])-anchor(joint['b'])).length
        _close([distance],[joint['distance_m']],'接口距离')
        distances.append(distance)
    host = read_json(folder/'host.json')
    if host and host != _original(scene,added):
        raise ValueError('原场景对象、所属关系或分镜变化')
    events = sorted({f for start,end in windows.values() for f in (start-1,start,end,end+1)
                     if scene.frame_start <= f <= scene.frame_end})
    for f in events:
        scene.frame_set(f)
        for name,(start,end) in windows.items():
            if scene.objects[name].hide_render == (start <= f <= end):
                raise ValueError(f'{name} 第 {f} 帧可见性错误')
    write_json(folder/'measured.json',dict(host=host,modules=report,joints=distances,
                                          visibility_frames=events))


if __name__ == '__main__':
    action,directory = sys.argv[sys.argv.index('--')+1:]
    folder = Path(directory)
    job = json.loads((folder/'job.json').read_bytes())
    {'build':_build,'inspect':_inspect}[action](folder,job)

"""Evaluate transforms and requested mesh tests in a factory Blender. No saving or rendering."""
import json
import math
from pathlib import Path
import sys


def _event(events, kind, target, i, value, limit):
    # Store the first violation and the worst value of each contiguous interval.
    for e in reversed(events):
        if e['end'] < i-1:
            continue
        if (e['kind'],e['target'],e['limit'])==(kind,target,limit):
            e['end']=i
            if value > e['value']:
                e.update(value=value, frame=i)
            return
    if len(events)>=512:
        raise ValueError('异常区间超过 512，需缩短检查范围或调整阈值')
    events.append(dict(kind=kind, target=target, frame=i, start=i, end=i, value=value, limit=limit))


class Track:
    def __init__(self, name, fps, limits, events):
        self.name, self.fps, self.limits, self.events=name, fps, limits, events
        self.prev=self.velocity=None
        self.peaks=dict(maxStepDeg=None,maxStepFrame=None,maxSpeed=None,maxSpeedFrame=None,
                        maxAcceleration=None,maxAccelerationFrame=None)
        self.distance=self.rotation=0

    def _peak(self, name, field, i, value):
        if self.peaks[name] is None or value > self.peaks[name]:
            self.peaks[name]=value
            self.peaks[name.replace('Deg','')+'Frame']=i
        if field in self.limits and value > self.limits[field]:
            _event(self.events,field,self.name,i,value,self.limits[field])

    def add(self,i,point,q):
        if not all(math.isfinite(v) for v in (*point,*q)) or not math.hypot(*q):
            raise ValueError(f'{self.name} F{i} 位姿无效')
        length=math.hypot(*q)
        rotation=tuple(v/length for v in q)
        if self.prev:
            origin,old=self.prev
            dot=abs(sum(x*y for x,y in zip(rotation,old)))
            angle=math.degrees(2*math.acos(min(1,dot)))
            self.rotation+=angle
            self._peak('maxStepDeg','max_step_deg',i,angle)
            dist=math.dist(point,origin)
            self.distance+=dist
            self._peak('maxSpeed','max_speed',i,dist*self.fps)
            v=tuple((x-y)*self.fps for x,y in zip(point,origin))
            if self.velocity is not None:
                self._peak('maxAcceleration','max_acceleration',i,math.dist(v,self.velocity)*self.fps)
            self.velocity=v
        self.prev=point,rotation

    def result(self):
        return dict(self.peaks,distance=self.distance,rotationDeg=self.rotation)


class Foot:
    def __init__(self, rule, events):
        self.rule,self.events=rule,events
        self.support=None
        self.gap=0
        self.slide=None

    def add(self,i,points):
        g=self.rule
        z=min(p[2] for p in points)
        first=self.support is None
        if first:
            self.size=len(points)
            self.support=[(j,p[:2]) for j,p in enumerate(points) if p[2] <= z+g['gap_m']]
        if self.size!=len(points):
            raise ValueError('接地检查要求稳定网格拓扑')
        dz=z-g['z']
        slide=max(math.dist(points[j][:2],xy) for j,xy in self.support)
        self.gap=max(self.gap,abs(dz))
        if not first:
            self.slide=max(self.slide or 0,slide)
        if abs(dz)>g['gap_m']:
            _event(self.events,'penetration' if dz<0 else 'floating',g['object'],i,abs(dz),g['gap_m'])
        if slide>g['slide_m']:
            _event(self.events,'slide',g['object'],i,slide,g['slide_m'])

    def result(self):
        return dict(self.rule,maxSlide=self.slide,maxGap=self.gap)


def _mesh(scene, dg, name, scale):
    item=scene.objects.get(name)
    if item is None or item.type!='MESH':
        raise ValueError(f'需要具体网格名 {name}')
    obj=item.evaluated_get(dg)
    matrix=obj.matrix_world
    vertices=[tuple((matrix@v.co)*scale) for v in obj.data.vertices]
    if not vertices or not obj.data.polygons or not all(math.isfinite(v) for p in vertices for v in p):
        raise ValueError(f'网格不可测 {name}')
    return vertices, obj.data.polygons


def _distance(left, right):
    # Vertex-to-surface samples give an upper bound, never proof of separation.
    d=math.inf
    for (points,_),(_,tree) in [(left,right),(right,left)]:
        for pt in points:
            hit=tree.find_nearest(pt)
            if hit[0] is not None:
                d=min(d,hit[-1])
    if not math.isfinite(d):
        raise ValueError('无可测距离')
    return d


def measure(bpy, request):
    from mathutils.bvhtree import BVHTree
    scene=bpy.context.scene
    n,fps=request['frames'],request['fps']
    if (bpy.app.autoexec_fail or bpy.data.libraries or not scene.camera or
        (scene.frame_start,scene.frame_end,scene.frame_step)!=(1,n,1) or
        abs(scene.render.fps/scene.render.fps_base-fps)>.00001 or
        '.'.join(map(str,bpy.app.version))!=request['blender']):
        raise ValueError('版本、帧范围、帧率、相机、外链或脚本状态异常')
    config=request['rules']
    scale=scene.unit_settings.scale_length
    issues=[]
    camera=Track(scene.camera.name,fps,config['camera'],issues)
    tracks={}
    for name in config['objects']:
        obj=scene.objects.get('__BVL__'+name) or scene.objects.get(name)
        if obj is None:
            raise ValueError('未找到运动对象 '+name)
        tracks[name]=(obj,Track(name,fps,config['limits'],issues))
    feet=[Foot(rule,issues) for rule in config['ground']]
    pairs=[dict(rule,intersectFrames=0, maxSampleGap=None) for rule in config['pairs']]
    for frame in range(1,n+1):
        scene.frame_set(frame)
        dg=bpy.context.evaluated_depsgraph_get()
        for obj,track in [(scene.camera,camera),*tracks.values()]:
            m=obj.evaluated_get(dg).matrix_world
            track.add(frame,tuple(m.translation*scale),tuple(m.to_quaternion()))
        meshes,trees={},{}
        def mesh(name):
            if name not in meshes:
                meshes[name]=_mesh(scene,dg,name,scale)
            return meshes[name]
        def tree(name):
            if name not in trees:
                vs,polys=mesh(name)
                trees[name]=(vs,BVHTree.FromPolygons(vs,[tuple(p.vertices) for p in polys]))
            return trees[name]
        for foot in feet:
            g=foot.rule
            if g['start']<=frame<=g['end']:
                foot.add(frame,mesh(g['object'])[0])
        for q in pairs:
            if not q['start']<=frame<=q['end']:
                continue
            a,b=tree(q['a']),tree(q['b'])
            target=q['a']+' / '+q['b']
            overlap=bool(a[1].overlap(b[1]))
            q['intersectFrames']+=int(overlap)
            if q['mode']=='clear':
                if overlap:
                    _event(issues,'mesh_overlap',target,frame,1,0)
            else:
                gap=0 if overlap else _distance(a,b)
                q['maxSampleGap']=max(q['maxSampleGap'] or 0,gap)
                if gap>q['gap_m']:
                    _event(issues,'contact_unconfirmed',target,frame,gap,q['gap_m'])
    coverage={'camera':'measured' if n>1 else 'unverified',
              'objects':('measured' if n>1 else 'unverified') if tracks else 'not_requested',
              'ground':'measured' if feet else 'not_requested',
              'pairs':'measured' if pairs else 'not_requested'}
    return dict(camera=camera.result(),objects={k:t.result() for k,(_,t) in tracks.items()},
                ground=[f.result() for f in feet],pairs=pairs,coverage=coverage,issues=issues,
                metersPerUnit=scale)


if __name__=='__main__':
    import bpy
    src,dst=map(Path,sys.argv[sys.argv.index('--')+1:])
    try:
        data=measure(bpy,json.loads(src.read_text(encoding='utf-8')))
    except ValueError as exc:
        data={'error':str(exc)}
    with dst.open('x',encoding='utf-8') as stream:
        json.dump(data,stream,ensure_ascii=False,allow_nan=False)

"""Read-only comparison of the Alpine study and its revision, using Blender's depsgraph."""
from pathlib import Path
import json
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from bvl.scenes.audit import delivery_errors
from bvl.storage import digest


def inspect(path, original):
    bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
    s=bpy.context.scene
    if bpy.app.autoexec_fail or delivery_errors(bpy,s) or (s.frame_start,s.frame_end)!=(1,264):
        raise ValueError('Not a packed 264-frame study')
    head=next(o for o in s.objects if o.name.startswith('Railcar'))
    wheels=sorted((o for o in s.objects if o.name.partition('.')[0]=='Wheel' and not o.hide_render),
                  key=lambda o:o.name)
    if len(wheels)!=24:
        raise ValueError('Expected 24 wheels')
    portal=s.objects['West portal ring']
    corners=(portal.matrix_world@v.co for v in portal.data.vertices)
    crown=min((p for p in corners if abs(p.y)<.36 and 5.92<p.z<6.24),
              key=lambda p:p.z+.12*abs(p.y))
    results={}
    for f in range(1,265):
        s.frame_set(f)
        if s.camera.name[0] != ('A' if f<81 else 'B' if f<133 else 'C'):
            raise ValueError(f'Camera cut mismatch at {f}')
        transforms=tuple(tuple(round(c,5) for row in o.matrix_world for c in row)
                         for o in [head]+wheels+[s.camera])
        if path==source:
            original[f]=(transforms, s.camera.data.lens)
        elif original[f]!=(transforms,s.camera.data.lens):
            raise ValueError(f'Motion or lens changed on frame {f}')
        if f in (1,49,80,81,107,115,132,133,214,264):
            def project(point):
                u,v,d=world_to_camera_view(s,s.camera,Vector(point))
                return [round(u,6),round(1-v,6),round(d,4)]
            x=head.matrix_world.translation.x
            row=dict(camera=s.camera.name,roof=project((x,0,3.92)),wheel_plane=project((x,0,0)))
            if f==49:
                row.update(arch=project(crown),joint=project((x-30.52,-1.46,2.65)))
            results[f]=row
        if f%48==0:
            print(path.name, f, flush=True)
    return dict(sha256=digest(path),wheels=len(wheels),frames=len(original),samples=results)


if __name__=='__main__':
    source, candidate, receipt = [Path(p).resolve() for p in sys.argv[sys.argv.index('--')+1:]]
    if receipt.exists() or source==candidate or receipt.suffix!='.json':
        raise ValueError('Use two different input files and a new .json receipt')
    original={}
    before,after=inspect(source,original),inspect(candidate,original)
    s=bpy.context.scene
    for obj in s.objects:
        if obj.name.partition('.')[0]=='Ledge' and not obj.hide_render:
            if max((obj.matrix_world@Vector(p)).z for p in obj.bound_box)>=0:
                raise ValueError('Ledge covers the safety rail')
    if s['arch_count']!=13 or s.objects['Viaduct | ring'].hide_render:
        raise ValueError('Missing arch rings')
    with receipt.open('x') as out:
        json.dump(dict(before=before,after=after,frames_equal=264,arches=s['arch_count']),out,indent=2)
    print('Verified cameras, railcar and 24 wheels at all 264 integer frames', flush=True)

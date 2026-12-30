"""Follow-up pass for the sky, snow and masonry in an Alpine bridge study."""
from pathlib import Path
import sys
import math
import bpy
import numpy as np
from mathutils import Vector

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parents[1])]
from viaduct import flake_factor
from bvl.scenes.audit import delivery_errors


def weather(scene):
    # A flake gets one size for its entire lifespan. No camera-space scaling at playback.
    clouds={o:[] for c in bpy.data.collections if c.name.startswith(('43 |','46 |'))
            for o in c.objects if o.type=='MESH' and o.name.startswith(('A |','C |','Lifted grains'))}
    if not clouds:
        raise ValueError('Expected Alpine snowfall layers')
    for frame in range(1,265):
        scene.frame_set(frame)
        cam=scene.camera
        for obj,views in clouds.items():
            if not obj.hide_render and obj.visible_camera:
                views.append((np.asarray(cam.matrix_world.inverted()@obj.matrix_world,dtype='f'),
                              float(cam.data.lens)))
    total=changed=0
    drift=0.
    for obj,views in clouds.items():
        if not views:
            continue
        mesh=obj.data
        layout=list(obj.get('cluster_layout',[len(mesh.vertices)//6,6]))
        data=np.empty(3*len(mesh.vertices),dtype='f')
        mesh.vertices.foreach_get('co',data)
        offset=0
        for count, stride in zip(layout[::2],layout[1::2]):
            if not count:
                continue
            xyz=data[offset:offset+3*count*stride].reshape(count,stride,3)
            offset+=3*count*stride
            ctr=xyz.mean(axis=1,dtype='d').astype('f')
            radius=np.linalg.norm(xyz-ctr[:,None,:],axis=2).max(axis=1)
            scale=np.ones(count,dtype='f')
            for transform,lens in views:
                v=ctr@transform[:3,:3].T+transform[:3,3]
                depth=-v[:,2]
                near=(depth>.001)&(depth<radius*lens/(.0055*36))
                near&=np.abs(v[:,0])<depth*19/lens+radius
                near&=np.abs(v[:,1])<depth*10/lens+radius
                for index in np.flatnonzero(near):
                    scale[index]=min(scale[index],flake_factor(radius[index],depth[index],lens))
            bounded=scale<1
            total+=count
            changed+=int(bounded.sum())
            xyz[bounded]=ctr[bounded,None,:]+(xyz[bounded]-ctr[bounded,None,:])*scale[bounded,None,None]
            drift=max(drift,float(np.linalg.norm(xyz.mean(axis=1,dtype='d')-ctr,axis=1).max()))
        if offset!=len(data) or drift>.00005 or not np.isfinite(data).all():
            raise ValueError('Unexpected particle layout or displaced center')
        mesh.vertices.foreach_set('co',data)
        mesh.update()
    print('SNOW',total,changed,drift,flush=True)


def relief(scene):
    for obj in scene.objects:
        if obj.name.startswith('Granite | crests '):
            smooth=obj.modifiers.new('Weathered ridge breaks','SMOOTH')
            smooth.use_x=smooth.use_y=False
            smooth.use_z=True
            smooth.iterations=5
            smooth.factor=.78
    # Solid bedding under the dressed cap; its lower face overlaps the top course.
    mortar=bpy.data.materials['Bridge masonry | eroded mortar']
    for x in (-.635,48.635):
        bpy.ops.mesh.primitive_cube_add(size=1,location=(x,0,7.983))
        block=bpy.context.object
        block.name='Portal | coping bed'
        block.dimensions=(.54,12.15,.192)
        bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
        block.data.materials.append(mortar)
        bevel=block.modifiers.new('Dressed edge','BEVEL')
        bevel.width=.016
        bevel.segments=2


if __name__=='__main__':
    source=Path(bpy.data.filepath).resolve()
    dest=Path(sys.argv[sys.argv.index('--')+1]).resolve()
    s=bpy.context.scene
    if (dest.parent!=source.parent or dest.exists() or dest.suffix!='.blend'
            or s.get('arch_count')!=13 or s.objects.get('Portal | coping bed')
            or delivery_errors(bpy,s) or bpy.app.autoexec_fail):
        raise ValueError('Expected an unmodified, packed skew viaduct and a fresh sibling path')
    weather(s)
    s.frame_set(214)
    relief(s)
    s['review_revision']='Ridge smoothing, solid coping beds and bounded snow aggregates'
    s.render.filepath='//scratch/'+dest.stem+'-####'
    bpy.context.view_layer.update()
    if delivery_errors(bpy,s):
        raise ValueError('Incomplete scene')
    if 'FINISHED' not in bpy.ops.wm.save_as_mainfile(filepath=str(dest),compress=True):
        raise RuntimeError('Save failed')

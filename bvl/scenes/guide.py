"""Blender background entry. Only the caller's private scratch directory is writable."""
import json
import math
from pathlib import Path
import sys


def _at(scene,t):
    whole=math.floor(t)
    scene.frame_set(whole,subframe=t-whole)


def _depth_range(scene,times):
    from mathutils import Vector
    nearest,farthest=math.inf,0
    for t in times:
        _at(scene,t)
        camera=scene.camera
        if camera.data.type not in ('ORTHO','PERSP'):
            raise ValueError('不支持此类深度相机')
        transform=camera.matrix_world.normalized().inverted()
        for ob in scene.objects:
            if ob.type!='MESH' or ob.hide_render or not ob.visible_camera:
                continue
            mat=transform@ob.matrix_world
            distances=[-(mat@Vector(v)).z for v in ob.bound_box]
            a=max(camera.data.clip_start,min(distances))
            b=min(camera.data.clip_end,max(distances))
            if a<=b:
                nearest,farthest=min(nearest,a),max(farthest,b)
    if nearest==farthest and math.isfinite(nearest):
        # A fronto-parallel plane legitimately has a constant positive depth.
        nearest,farthest=nearest*.99,farthest*1.01
    if not 0<nearest<farthest<math.inf:
        raise ValueError('不能确定有效的深度区间')
    return nearest,farthest


def _override(bpy,scene,kind,times):
    mat=bpy.data.materials.new('BVL reference')
    if not mat.node_tree:
        mat.use_nodes=True
    tree=mat.node_tree
    tree.nodes.clear()
    out=tree.nodes.new('ShaderNodeOutputMaterial')
    report={}
    if kind=='depth':
        near,far=_depth_range(scene,times)
        report.update(near=near,far=far,mapping='view-z-linear-near-white')
        info=tree.nodes.new('ShaderNodeCameraData')
        scale=tree.nodes.new('ShaderNodeMapRange')
        scale.clamp=True
        for key,value in [('From Min',near),('From Max',far),('To Min',1.),('To Max',0.)]:
            scale.inputs[key].default_value=value
        tree.links.new(info.outputs['View Z Depth'],scale.inputs['Value'])
        shader=tree.nodes.new('ShaderNodeEmission')
        tree.links.new(scale.outputs['Result'],shader.inputs['Color'])
    else:
        shader=tree.nodes.new('ShaderNodeBsdfDiffuse')
        shader.inputs['Color'].default_value=(.55,.55,.55,1.)
        bpy.ops.object.light_add(type='SUN',rotation=(.65,-.5,-.3))
        bpy.context.object.data.energy=2.0
    tree.links.new(shader.outputs[0],out.inputs['Surface'])
    bpy.context.view_layer.material_override=mat
    return report


def main():
    import bpy
    request,report=map(Path,sys.argv[sys.argv.index('--')+1:])
    spec=json.loads(request.read_text(encoding='utf-8'))
    kind,times=spec['kind'],spec['times']
    root=request.parent
    if not bpy.data.filepath or Path(bpy.data.filepath).parent!=root or root!=report.parent:
        raise ValueError('只支持临时工程副本')
    scene=bpy.context.scene
    if (len(scene.view_layers)!=1 or not scene.camera or bpy.data.libraries or bpy.data.texts
            or any(bpy.utils.blend_paths(packed=False)) or bpy.app.autoexec_fail):
        raise ValueError('需要已独立打包的单层工程')
    if any(not scene.frame_start<=t<=scene.frame_end for t in times):
        raise ValueError('不允许超出原镜头时间范围')
    r=scene.render
    if abs(r.fps/r.fps_base-spec['fps'])>.0001:
        raise ValueError('源帧率不一致')
    r.engine='CYCLES'
    scene.cycles.device='CPU'
    scene.cycles.samples=1 if kind=='depth' else 6
    scene.cycles.use_denoising=False
    r.use_motion_blur=False
    r.use_sequencer=False
    r.use_compositing=False
    r.use_stamp=False
    r.use_border=False
    r.resolution_x,r.resolution_y,r.resolution_percentage=spec['width'],spec['height'],100
    r.image_settings.file_format='PNG'
    r.image_settings.color_mode='RGB'
    r.image_settings.color_depth='8'
    r.film_transparent=False
    r.use_overwrite=False
    r.use_placeholder=False
    scene.view_settings.look='None'
    scene.view_settings.view_transform='Raw' if kind=='depth' else 'Standard'
    scene.view_settings.exposure=0
    scene.view_settings.gamma=1
    for ob in scene.objects:
        if ob.type in ('LIGHT','FONT'):
            ob.hide_render=True
    scene.world=bpy.data.worlds.new('Neutral field')
    level=0.0 if kind=='depth' else .6
    scene.world.color=(level,)*3
    if scene.world.node_tree:
        for node in scene.world.node_tree.nodes:
            if node.type=='BACKGROUND':
                node.inputs['Color'].default_value=(level,level,level,1.)
                node.inputs['Strength'].default_value=1.
    details=_override(bpy,scene,kind,times)
    details['camera']=scene.camera.name
    for i,t in enumerate(times,1):
        _at(scene,t)
        scene.camera.data.dof.use_dof=False
        r.filepath=str(root/f'frame_{i:06d}.png')
        if 'FINISHED' not in bpy.ops.render.render(write_still=True):
            raise RuntimeError('参考帧未完成')
    with report.open('x',encoding='utf-8') as output:
        json.dump(details,output,allow_nan=False)


if __name__=='__main__':
    main()

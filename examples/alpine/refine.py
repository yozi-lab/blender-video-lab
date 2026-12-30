"""Blender-only repair recipe for the editable railway study, never the signed film."""
from collections import defaultdict
from pathlib import Path
from random import Random
import sys

import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
from viaduct import Bridge, pieces
from bvl.scenes.audit import delivery_errors


def build(collection, geometry):
    # Correct winding per solid, including the curved wedges.
    layers = defaultdict(list)
    rng = Random(932)
    for kind, corners in pieces(geometry):
        layers[kind].append(corners)
    for kind, blocks in layers.items():
        verts, faces, colors = [], [], []
        for block in blocks:
            n = len(verts)
            verts.extend(block)
            colors.extend([rng.uniform(.23,.87),rng.uniform(.45,.94),rng.random()]*8)
            a,b,c = map(Vector,block[:3])
            forward = (b-a).cross(c-a).y < 0
            for f in [(0,1,2,3),(7,6,5,4),(0,4,5,1),(1,5,6,2),(2,6,7,3),(3,7,4,0)]:
                faces.append(tuple(i+n for i in (f if forward else reversed(f))))
        mesh = bpy.data.meshes.new('Viaduct | '+kind)
        mesh.from_pydata(verts,[],faces)
        if mesh.validate():
            raise ValueError('Invalid viaduct mesh: '+kind)
        mortar = kind in ('pier','support','vault')
        name = 'Bridge masonry | eroded mortar' if mortar else 'Granite | hand-dressed blocks'
        mesh.materials.append(bpy.data.materials[name])
        mesh.attributes.new('block','FLOAT_VECTOR','POINT').data.foreach_set('vector',colors)
        obj = bpy.data.objects.new(mesh.name,mesh)
        collection.objects.link(obj)
        if not mortar:
            bevel = obj.modifiers.new('Soft edges','BEVEL')
            bevel.width, bevel.segments = .012, 2


def improve(scene):
    if bpy.data.collections.get('Alpine | skew viaduct'):
        raise ValueError('Use an unmodified candidate')
    geometry = Bridge()
    retired = {'Pier','Spring stone','Footing','Buttress','Masonry arch','Arched soffit',
               'Pier flanks','Vault lining','Arch rings','Springing stones','Spandrel and pier facing',
               'Pier buttress facing','Pier flanks east','Vault lining east',
               'Arch rings east','Springing stones east'}
    seen = set()
    powers={'Glazed wall grazing':.44,'Wet stone pool':.41,'Cabin lamps':1.16}
    light_count=defaultdict(int)
    for obj in list(scene.objects):
        key = obj.name.partition('.')[0]
        if obj.hide_render:
            continue
        if key in retired:
            obj.hide_render=obj.hide_viewport=True
            seen.add(key)
        if key in ('Track deck','Deck band facing'):
            pivot = -.38 if key=='Track deck' else -.127
            base = -1.66 if key=='Track deck' else -1.741
            factor = (geometry.top-pivot)/(base-pivot)
            obj.matrix_world = (Matrix.Translation((0,0,pivot)) @ Matrix.Diagonal((1,1,factor,1))
                                @ Matrix.Translation((0,0,-pivot)) @ obj.matrix_world)
        if key in ('Ice on spring ledge','Icicles','Ledge'):
            highest = max((obj.matrix_world @ Vector(v)).z for v in obj.bound_box)
            obj.location.z += geometry.lift(key, highest)
            if key=='Ledge' and max((obj.matrix_world @ Vector(v)).z for v in obj.bound_box)>0:
                raise ValueError('Ledge unexpectedly above the track bed')
        if key in powers and obj.type=='LIGHT':
            if obj.data.users > 1:
                obj.data = obj.data.copy()
            obj.data.energy *= powers[key]
            light_count[key]+=1
        if key=='Saloon | opal bowl':
            # Lower the diffuser inside its existing support, retain a closed ceiling joint.
            obj.scale.z *= 1.25
            obj.location.z -= .012
    if seen != retired or set(light_count)!=set(powers):
        raise ValueError('Study does not match the original bridge or cabin layout')
    mat = bpy.data.materials['Lamps | opal prismatic glass']
    bsdf = next(n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
    socket = bsdf.inputs['Emission Strength']
    if socket.is_linked:
        scale=mat.node_tree.nodes.new('ShaderNodeMath')
        scale.operation='MULTIPLY'
        scale.inputs[1].default_value=1.85
        mat.node_tree.links.new(socket.links[0].from_socket,scale.inputs[0])
        mat.node_tree.links.new(scale.outputs[0],socket)
    else:
        socket.default_value*=1.85
    collection=bpy.data.collections.new('Alpine | skew viaduct')
    scene.collection.children.link(collection)
    build(collection, geometry)
    scene['viaduct_span_m']=geometry.span
    scene['arch_count']=geometry.spans
    print('VIADUCT',geometry,dict(light_count),flush=True)


def main():
    path = Path(sys.argv[sys.argv.index('--')+1]).resolve()
    original = Path(bpy.data.filepath).resolve()
    if (path.suffix!='.blend' or path.parent!=original.parent or path.exists()
            or bpy.app.autoexec_fail or len(bpy.data.scenes)!=1):
        raise ValueError('Expected one trusted input and a new sibling .blend file')
    s=bpy.context.scene
    if s.frame_end!=264 or not bpy.data.objects.get('West portal ring') or delivery_errors(bpy,s):
        raise ValueError('Requires a self-contained 264-frame alpine study')
    s.frame_set(214)
    improve(s)
    bpy.context.view_layer.update()
    errors=delivery_errors(bpy,s)
    if errors:
        raise ValueError(errors)
    if '--study-width' in sys.argv:
        width = int(sys.argv[sys.argv.index('--study-width')+1])
        if not 1600 <= width <= 4096 or width % 2:
            raise ValueError('Use an even study width between 1600 and 4096')
        s.render.resolution_x,s.render.resolution_y=width,width//2
    s.render.filepath='//scratch/'+path.stem+'-####'
    if 'FINISHED' not in bpy.ops.wm.save_as_mainfile(filepath=str(path),compress=True):
        raise RuntimeError('Save failed')


if __name__=='__main__':
    main()

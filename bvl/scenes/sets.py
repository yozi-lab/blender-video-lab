"""Studio softboxes and outdoor daylight. Coordinates and texture repeats in metres."""
import math
import random

import bpy
from mathutils import Vector

from . import cinematography, studio
from .media import Media
from .parts import material


def _floor(scene, shot, library, radius):
    outside = shot['scene'] == 'outdoor'
    width = max(radius*50, 30) if outside else max(radius*40, 12)
    if 'ground_radius_m' in shot:
        width = shot['ground_radius_m']*2
    if 'ground' in shot:
        surface = library.surface(shot['ground'])
    else:
        color = (.122,.147,.093) if outside else (.035,.041,.051)
        surface = material('Ground', color, rough=.75 if outside else .28)
    if 'ground_radius_m' in shot:
        # Soften the boundary between the physical ground patch and a panorama.
        surface = surface.copy()
        tree = surface.node_tree
        tex = tree.nodes.new('ShaderNodeTexCoord')
        distance = tree.nodes.new('ShaderNodeVectorMath')
        distance.operation = 'LENGTH'
        tree.links.new(tex.outputs['Object'],distance.inputs[0])
        blend = tree.nodes.new('ShaderNodeMapRange')
        blend.inputs['From Min'].default_value = width*.33
        blend.inputs['From Max'].default_value = width*.5
        blend.inputs['To Min'].default_value = 1
        blend.inputs['To Max'].default_value = 0
        tree.links.new(distance.outputs['Value'],blend.inputs['Value'])
        tree.links.new(blend.outputs[0],tree.nodes['Principled BSDF'].inputs['Alpha'])
    bpy.ops.mesh.primitive_plane_add(size=width)
    plane = bpy.context.object
    plane.name = 'Ground'
    plane.data.materials.append(surface)
    tile = width/shot.get('tiling_m',1.0)
    for loop in plane.data.uv_layers.active.data:
        loop.uv = (loop.uv.x*tile, loop.uv.y*tile)


def _softboxes(shot, centre, radius):
    dusk = shot.get('lighting') == 'dusk'
    for name, offset, width, height, watts, tint in [
            ('Key strip', (-2,-2,2.5), 1.4, 3, 320, (1,.80,.55) if dusk else (1,.94,.87)),
            ('Cool fill', (2,-1.3,1.2), 2.6, 2, 75, (.58,.73,1)),
            ('Rim strip', (1,1.6,1.8), .4, 3, 400, (.50,.76,1) if dusk else (.9,.96,1))]:
        bpy.ops.object.light_add(type='AREA', location=centre+Vector(offset)*radius)
        lamp = bpy.context.object
        lamp.name = name
        lamp.data.shape = 'RECTANGLE'
        lamp.data.size, lamp.data.size_y = width*radius, height*radius
        lamp.data.energy = watts*radius**2
        lamp.data.color = tint
        studio.look(lamp, centre)


def _grass(scene, shot, radius, anchors):
    # A single mesh of curved, tapered shoots. Leave a path along the Y axis.
    rng = random.Random(shot.get('seed', 0) + 101)
    verts, faces, tones = [], [], []
    for _ in range(shot['grass']):
        x = rng.uniform(-radius, radius)
        y = rng.uniform(-radius, radius)
        if (x*x+y*y > radius**2 or abs(x-.21*math.sin(y*2)) < rng.uniform(.31,.72)
                or any((Vector((x,y))-ob.location.xy).length < .7*max(s.x,s.y) for ob,s in anchors)):
            continue
        height = rng.uniform(.035,.17)
        tone = rng.randrange(4)
        for _ in range(13):
            angle = rng.uniform(0,math.tau)
            along = Vector((math.cos(angle), math.sin(angle), 0))
            across = Vector((-along.y,along.x,0))*rng.uniform(.001,.0045)
            base = Vector((x,y,-.002)) + along*rng.uniform(0,.035)
            h = height*rng.uniform(.5,1.25)
            mid = base + Vector((0,0,h*.65)) + along*h*.17
            top = base + Vector((0,0,h)) + along*h*rng.uniform(.32,.8)
            i = len(verts)
            verts.extend([base-across,base+across,mid+across*.61,mid-across*.61,top])
            faces.extend([(i,i+1,i+2,i+3),(i+3,i+2,i+4)])
            tones.extend([tone,tone])
    mesh = bpy.data.meshes.new('Field')
    mesh.from_pydata(verts,[],faces)
    for color in [(.073,.109,.012),(.14,.19,.04),(.25,.18,.045),(.29,.24,.07)]:
        mesh.materials.append(material('Blade',color,rough=.6))
    if tones:
        mesh.polygons.foreach_set('material_index',tones)
    scene.collection.objects.link(bpy.data.objects.new('Field',mesh))


def _outdoor(scene, shot, centre, radius, anchors):
    params = shot.get('sun', {})
    az = math.radians(params.get('azimuth_deg', -135))
    el = math.radians(params.get('elevation_deg', 23))
    vector = Vector((math.cos(az)*math.cos(el), math.sin(az)*math.cos(el), math.sin(el)))
    bpy.ops.object.light_add(type='SUN', location=centre+vector*10)
    sun = bpy.context.object
    sun.name = 'Daylight'
    sun.data.energy = params.get('energy', 3)
    sun.data.angle = math.radians(params.get('angle_deg', 1.2))
    sun.data.color = (1,.84,.66)
    studio.look(sun, centre)
    extent = shot.get('ground_radius_m', radius*11)*.82
    if shot.get('grass'):
        _grass(scene, shot, extent, anchors)
    count = shot.get('scatter', 0)
    if not count:
        return
    # Linked meshes, stable seed and an exclusion radius around each model.
    rng = random.Random(shot.get('seed', 0))
    rock = material('Granite', (.105,.091,.074), rough=.86)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1)
    proto = bpy.context.object
    proto.data.materials.append(rock)
    for point in proto.data.vertices:
        point.co *= rng.uniform(.85,1.1)
    placed = 0
    for _ in range(10*count):
        a, d = rng.uniform(0, math.tau), rng.uniform(0, extent)
        pos = centre + Vector((d*math.cos(a), d*math.sin(a), 0))
        pos.z = 0
        if pos.xy.length > extent:
            continue
        if any((pos.xy-ob.location.xy).length < max(size.x,size.y) for ob,size in anchors):
            continue
        pebble = proto if placed == 0 else proto.copy()
        if placed:
            bpy.context.collection.objects.link(pebble)
        pebble.name = 'Scree'
        pebble.location = pos
        pebble.rotation_euler.z = rng.uniform(0, math.tau)
        pebble.scale = Vector((1,.65,rng.uniform(.24,.62))) * (radius*rng.uniform(.02,.14))
        placed += 1
        if placed == count:
            return
    raise ValueError('主体周围没有足够的散布空间')


def build(scene, shot, run):
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = 1.0
    scene.view_settings.view_transform = 'AgX'
    scene.cycles.max_bounces = 6
    scene.cycles.use_animated_seed = False
    scene.cycles.seed = shot.get('seed',0)
    library = Media(run, shot)
    anchors = [library.place(scene, item, shot['frames']) for item in shot['instances']]
    scene.frame_set(1)
    targets = {item['id']: ob for item,(ob,_) in zip(shot['instances'],anchors)}
    hero, size = anchors[0]
    targets['subject'] = hero
    centre = hero.location.copy()
    radius = max(.01, size.length*.5)
    _floor(scene, shot, library, radius)
    if 'environment' in shot:
        library.world(scene, shot['environment'])
    if shot['scene'] == 'outdoor':
        _outdoor(scene, shot, centre, radius, anchors)
    else:
        _softboxes(shot, centre, radius)
    scene.frame_set(1)
    # A conservative first view of the lead asset; a group shot can override it.
    if 'cinema' not in shot:
        distance = radius * 3.6 * max(1,shot['width']/shot['height'])
        position = centre + Vector((.28,-1,.29)).normalized()*distance
        shot = dict(shot, cinema=dict(position=list(position), aim='subject', lens_mm=50,
                                        clip_start=.001,clip_end=max(1000,distance*3)))
    cinematography.apply(scene, shot, targets)

"""Shared cyclorama, palette, lights and camera rigs."""
import math

import bpy
from mathutils import Vector

from .parts import material, pivot, rotate


def palette(style):
    if style == 'porcelain':
        return (material('Copper', (.83, .29, .11), .83, .24),
                material('Ivory porcelain', (.95, .78, .57), .08, .19),
                material('Bronze', (.21, .09, .055), .78),
                material('Celadon', (.015, .36, .32), .26),
                material('Cinnabar', (.86, .03, .012), .12),
                material('Twilight', (.08, .04, .065), .07, .48))
    brass = material('Champagne brass', (.92, .41, .095), .78, .24)
    ink = material('Petrol enamel', (.012, .079, .108), .45, .22)
    steel = material('Brushed dark steel', (.083, .128, .166), .78)
    mint = material('Sea glass', (.30, .91, .79), .22)
    red = material('Vermilion indicator', (.95, .055, .009), .15)
    slate = material('Midnight blue', (.027, .058, .085), .08, .48)
    return brass, ink, steel, mint, red, slate


def look(obj, point):
    obj.rotation_euler = (Vector(point) - obj.location).to_track_quat('-Z', 'Y').to_euler()


def studio(scene, slate, lighting):
    # Curved seamless sweep.
    profile = [(-18, 0), (3, 0)]
    for i in range(1, 25):
        t = i * math.pi / 48
        profile.append((3 + 3 * math.sin(t), 3 - 3 * math.cos(t)))
    profile.append((6, 16))
    mesh = bpy.data.meshes.new('Cyclorama')
    verts = [(x, y, z) for y, z in profile for x in (-20, 20)]
    mesh.from_pydata(verts, [], [(a, a+1, a+3, a+2) for a in range(0, len(verts)-2, 2)])
    mesh.materials.append(slate)
    for poly in mesh.polygons:
        poly.use_smooth = True
    scene.collection.objects.link(bpy.data.objects.new('Cyclorama', mesh))

    if lighting == 'dusk':
        scene.world.color = (.028, .039, .083)
    for name, loc, size, power, color in [
            ('Key', (-3.5, -4, 6.5), 4, 800, (1, .86, .72)),
            ('Fill', (4, -3.5, 4.4), 3.5, 610, (.7, .90, 1)),
            ('Rim', (1, 2, 6), 2.4, 1050, (.52, .83, 1)),
            ('Background', (-3, 2, 3), 3, 550, (.25, .65, 1))]:
        bpy.ops.object.light_add(type='AREA', location=loc)
        light = bpy.context.object
        light.name = name
        light.data.energy, light.data.size, light.data.color = power, size, color
        look(light, (0, 5, 2) if name == 'Background' else (0, 0, 2))
        if lighting == 'dusk':
            light.data.energy *= {'Key': .52, 'Fill': .42, 'Rim': 1.2, 'Background': .1}[name]
            if name == 'Key':
                light.data.color = (1, .62, .29)
            if name == 'Rim':
                light.data.color = (.25, .57, 1)


def camera(scene, shot):
    style = shot.get('camera', 'static')
    wheel = shot['scene'] == 'wheel'
    focus = (0, 0, 2.0 if wheel else .69)
    if style == 'detail':
        focus = (0, -.42, 2.26) if wheel else (0, 0, 1.65)
    rig = pivot('Camera axis', focus)
    offset = Vector((3.35, -10.5, 2.32) if wheel else (3.8, -9.1, 4.85))
    # Blender AUTO fits the larger image axis. Keep the short side framed.
    aspect = shot['width'] / shot['height']
    offset *= max(1.0, aspect / (16 / 9), (1 if wheel else 1.02) / min(aspect, 1))
    if wheel and style in ('orbit', 'push'):
        offset *= 1.09
    if style == 'detail':
        offset *= .52
    bpy.ops.object.camera_add(location=offset)
    scene.camera = camera = bpy.context.object
    camera.parent = rig
    camera.data.lens = 50
    look(camera, (0, 0, 0))
    if style == 'orbit':
        rotate(rig, shot['frames'], math.radians(36), math.radians(-30))
    if style == 'push' and shot['frames'] > 1:
        camera.location = offset * 1.14
        camera.keyframe_insert(data_path='location', frame=1)
        camera.location = offset
        camera.keyframe_insert(data_path='location', frame=shot['frames'])

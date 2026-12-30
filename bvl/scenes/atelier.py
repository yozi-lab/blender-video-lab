"""Optional cumulative look development for the original clockwork orrery."""
import math

import bpy

from .parts import at, box, disc, ring
from .studio import look


def _gear(name, bore, radius, pitch_depth, z, height, count, mat, parent=None):
    """Sweep a closed, bevelled annulus. Each tooth has two flat lands and sloped flanks."""
    vertices, faces = [], []
    for i in range(count):
        for fraction, r in ((0, radius-pitch_depth), (.18, radius), (.52, radius),
                            (.70, radius-pitch_depth)):
            angle = math.tau * (i+fraction) / count
            start, end = len(vertices), (len(vertices)+4) % (count*16)
            for j, (x, h) in enumerate(((bore, 0), (r, 0), (r, height), (bore, height))):
                vertices.append(at(x, angle, z+h))
                k = (j+1) % 4
                faces.append((start+j, end+j, end+k, start+k))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent
    bevel = obj.modifiers.new('Milled edges', 'BEVEL')
    bevel.width, bevel.segments = .003, 2
    obj.modifiers.new('Face normals', 'WEIGHTED_NORMAL')


def _dial(gold, enamel, steel, ivory):
    _gear('Knurled bezel', 2.27, 2.36, .038, .144, .071, 192, gold)
    for r, width, z in ((2.32, .014, .125), (2.216, .012, .316),
                        (1.635, .009, .335), (1.59, .005, .335), (.45, .013, .336)):
        ring('Turned fillet', r, width, z, gold)
    for i, numeral in enumerate(('XII', 'I', 'II', 'III', 'IV', 'V',
                                 'VI', 'VII', 'VIII', 'IX', 'X', 'XI')):
        angle = math.pi/2 - i*math.tau/12
        # Blender's bundled font stays in the file without external dependencies.
        font = bpy.data.curves.new('Chapter ' + numeral, 'FONT')
        font.body, font.align_x, font.align_y = numeral, 'CENTER', 'CENTER'
        font.size, font.extrude, font.bevel_depth = .192, .003, .001
        font.materials.append(ivory)
        label = bpy.data.objects.new(font.name, font)
        bpy.context.scene.collection.objects.link(label)
        label.location = at(1.767, angle, .334)
        label.rotation_euler.z = angle-math.pi/2
        # Alternate slotted fasteners with the hour positions.
        a = angle + math.pi/12
        disc('Socket', .052, .015, at(1.766, a, .339), gold, bevel=.005)
        box('Slot', (.076, .011, .004), at(1.766, a, .347), steel, bevel=.001, spin=a)
    # A compass rose in two alloys, with alternating long and short points.
    verts, faces = [], []
    for i in range(16):
        a = math.tau*i/16
        start = len(verts)
        verts.extend((at(.46, a-.17, .333), at(1.30 if i%2==0 else .82, a, .333),
                      at(.46, a+.17, .333), at(.46, a, .352)))
        faces.extend(((start, start+1, start+3), (start+3, start+1, start+2)))
    mesh = bpy.data.meshes.new('Compass inlay')
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(gold)
    mesh.materials.append(enamel)
    for face in mesh.polygons:
        face.material_index = face.index % 2
    bpy.context.scene.collection.objects.link(bpy.data.objects.new(mesh.name, mesh))


def _mechanism(scene, colors):
    gold, enamel, steel, _, _, _ = colors
    _dial(gold, enamel, steel, bpy.data.materials['Moonstone'])
    ring('Hub trim', .37, .017, .464, gold)
    for i, name in enumerate(('Saturn', 'Mars', 'Mercury')):
        arm = scene.objects[name+' orbit']
        x, _, z = scene.objects[name+' axis'].location
        radius = scene.objects[name].dimensions.x / 2
        _gear(name+' gear', .15, .43-i*.035, .04, -.028, .056, 36-4*i, gold, arm)
        ring('Bearing seal', .229, .013, .031, steel, arm)
        box('Counterarm', (.56, .057, .043), (-.28, 0, 0), gold, arm, .012)
        disc('Counterweight', .096, .128, (-.56, 0, 0), steel, arm, .012)
        disc('Weight cover', .076, .019, (-.56, 0, .069), gold, arm, .005)
        for h, r, depth, mat in ((.060, .055, .062, steel), (.099, .046, .023, gold),
                                 (z-radius, radius*.45, .065, gold)):
            disc('Pivot collar', r, depth, (x, 0, h), mat, arm, .008)
        # Support each long pin with a diagonal strut that rotates with its own arm.
        length, rise = x*.42, (z-radius)*.64
        brace = box('Brace', (math.hypot(length, rise), .028, .029),
                    (x-length/2, 0, rise/2), gold, arm, .006)
        brace.rotation_euler.y = -math.atan2(rise, length)
    for z, radius in ((1.32, .16), (1.365, .194), (2.209, .176), (2.255, .104)):
        disc('Lantern cap', radius, .044, (0, 0, z), gold, bevel=.013)


def _finish(mat, scale, stops, roughness, relief, *, bands=False, luminous=False):
    tree = mat.node_tree
    shader = tree.nodes.get('Principled BSDF')

    def node(kind, x, y):
        item = tree.nodes.new('ShaderNode'+kind)
        item.location = (x, y)
        return item

    def link(output, target, socket):
        tree.links.new(output, target.inputs[socket])

    # Use each part's own space so texture features move with the orbiting bodies.
    coords = node('TexCoord', -1280, 240).outputs['Object']
    pattern = node('TexWave' if bands else 'TexNoise', -1010, 300)
    link(coords, pattern, 'Vector')
    pattern.inputs['Scale'].default_value = scale
    pattern.inputs['Detail'].default_value = 5
    if bands:
        pattern.bands_direction = 'Z'
        pattern.inputs['Distortion'].default_value = 3.8
        pattern.inputs['Detail Scale'].default_value = 3
    ramp = node('ValToRGB', -620, 300)
    link(pattern.outputs['Fac'], ramp, 'Fac')
    elements = ramp.color_ramp.elements
    for i, (position, color) in enumerate(stops):
        stop = elements[i] if i < 2 else elements.new(position)
        stop.position, stop.color = position, (*color, 1)
    link(ramp.outputs['Color'], shader, 'Base Color')
    if luminous:
        link(ramp.outputs['Color'], shader, 'Emission Color')
        shader.inputs['Emission Strength'].default_value = 2.6

    grain = node('TexNoise', -1010, -180)
    grain.inputs['Scale'].default_value = 115
    grain.inputs['Detail'].default_value = 2
    link(coords, grain, 'Vector')
    satin = node('MapRange', -600, -80)
    satin.inputs['To Min'].default_value, satin.inputs['To Max'].default_value = roughness
    link(grain.outputs['Fac'], satin, 'Value')
    link(satin.outputs['Result'], shader, 'Roughness')
    micro = node('Bump', -365, -390)
    micro.inputs['Strength'].default_value = .22
    micro.inputs['Distance'].default_value = relief
    link(grain.outputs['Fac'], micro, 'Height')
    link(micro.outputs['Normal'], shader, 'Normal')


def _surfaces(colors):
    gold, enamel, steel, jade, coral, slate = colors
    # Keep each chosen palette's key colours, darken the recesses in the alloys.
    for mat, scale, shade, roughness in ((gold, 7, .54, (.125, .37)),
                                         (enamel, 3, .34, (.14, .29)),
                                         (steel, 4, .30, (.24, .51))):
        shader = mat.node_tree.nodes.get('Principled BSDF')
        tint = shader.inputs['Base Color'].default_value[:3]
        _finish(mat, scale, ((.29, tuple(v*shade for v in tint)), (.72, tint)),
                roughness, .002)
    _finish(jade, 3.5, ((.08, (.012, .10, .12)), (.42, (.045, .26, .27)),
                         (.75, (.14, .43, .39)), (.97, (.36, .59, .49))),
            (.10, .23), .0009, bands=True)
    _finish(coral, 7, ((.30, (.18, .026, .012)), (.54, (.52, .085, .033)),
                        (.68, (.80, .26, .10))), (.2, .39), .002)
    _finish(bpy.data.materials['Moonstone'], 11,
            ((.29, (.36, .29, .17)), (.67, (.95, .85, .64))), (.14, .26), .001)
    _finish(bpy.data.materials['Amber lantern'], 4.5,
            ((.27, (.24, .039, .003)), (.45, (.76, .17, .008)),
             (.58, (1, .42, .068)), (.73, (1, .87, .47))), (.24, .42), .002, luminous=True)
    backdrop = slate.node_tree.nodes.get('Principled BSDF')
    backdrop.inputs['Base Color'].default_value = (.009, .016, .026, 1)
    backdrop.inputs['Roughness'].default_value = .63


def _lighting(scene):
    # Long strip boxes paint continuous reflections onto the turned metal.
    scene.world.color = (.009, .015, .028)
    for name, pos, size, power, color in (
            ('Key', (-4, -3.6, 4.5), (2.7, 3.5), 610, (1, .71, .46)),
            ('Fill', (4, -2, 2.7), (1.2, 3.2), 145, (.55, .79, 1)),
            ('Rim', (1.7, 3, 3.8), (3.6, .62), 475, (.51, .76, 1)),
            ('Background', (-2, 2, 2.5), (2.4, 1.3), 65, (.20, .51, 1))):
        obj = scene.objects[name]
        obj.location = pos
        obj.data.shape = 'RECTANGLE'
        obj.data.size, obj.data.size_y = size
        obj.data.energy, obj.data.color = power, color
        look(obj, (0, 5, 1) if name == 'Background' else (0, 0, .83))


def enhance(scene, shot, colors):
    stage = shot['atelier']
    _mechanism(scene, colors)
    if stage in ('surface', 'light'):
        _surfaces(colors)
    if stage == 'light':
        _lighting(scene)

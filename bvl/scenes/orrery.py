"""Clockwork planetarium with three independently geared arms."""
import math

from .parts import at, box, disc, material, pivot, ring, rotate, sphere


def build(shot, colors):
    gold, enamel, steel, jade, coral, _ = colors
    frames = shot['frames']
    motion = shot.get('motion', 1)
    ivory = material('Moonstone', (.78, .74, .57), .22)
    sun = material('Amber lantern', (1, .46, .06), .3)
    shader = sun.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Emission Color'].default_value = (1, .25, .02, 1)
    shader.inputs['Emission Strength'].default_value = 2.3

    # A stepped plinth, with an engraved dial below the orbital gear train.
    disc('Foot', 2.39, .12, (0, 0, .06), steel, bevel=.045)
    disc('Outer drum', 2.31, .23, (0, 0, .20), enamel, bevel=.045)
    ring('Gold lip', 2.30, .036, .26, gold)
    disc('Dial', 2.20, .032, (0, 0, .316), steel, bevel=.01)
    for r in (.9, 1.42, 1.92, 2.12):
        ring('Orbit engraving', r, .011, .336, gold)
    for i in range(48):
        a = math.tau * i / 48
        box('Hour mark', (.145 if i % 4 == 0 else .060, .019, .012),
            at(2.01, a, .34), ivory if i % 4 == 0 else gold, spin=a, bevel=.003)
    disc('Spindle', .122, 1.52, (0, 0, 1.04), gold)
    disc('Hub', .37, .19, (0, 0, .42), enamel)
    for h in (.48, .57, .83, 1.13):
        disc('Bearing race', .20, .056, (0, 0, h), gold, bevel=.012)

    # The outer arm runs below the shorter ones so the shafts do not collide.
    for name, r, h, z, size, color, phase, sweep in [
            ('Saturn', 1.92, .65, 1.56, .235, jade, -55, 106),
            ('Mars', 1.42, .92, 1.23, .162, coral, 122, 178),
            ('Mercury', .90, 1.22, 1.58, .101, ivory, 246, 272)]:
        arm = pivot(name + ' orbit', (0, 0, h))
        disc('Sleeve', .162, .12, (0, 0, 0), steel, arm)
        box('Bridge', (r, .062, .058), (r / 2, 0, 0), gold, arm, .018)
        disc('Joint', .073, .078, (r, 0, 0), gold, arm)
        disc('Pin', .025, z - h, (r, 0, (z - h) / 2), gold, arm, .006)
        body = pivot(name + ' axis', (r, 0, z - h), arm)
        body.rotation_euler.x = math.radians(18)
        sphere(name, size, (0, 0, 0), color, body)
        if name == 'Saturn':
            for radius, wire in ((.323, .023), (.37, .012), (.401, .008)):
                ring('Ice ring', radius, wire, 0, gold, body)
            ring('Latitude', .232, .009, -.044, ivory, body)
        rotate(arm, frames, math.radians(sweep) * motion, math.radians(phase))

    sphere('Sun', .45, (0, 0, 1.79), sun)
    axis = pivot('Solar axis', (0, 0, 1.79))
    for i in range(8):
        meridian = ring('Solar filigree', .454, .009, 0, gold, axis)
        meridian.rotation_euler = (math.pi / 2, 0, math.pi * i / 8)
    for z in (-.27, 0, .27):
        ring('Parallel', math.sqrt(.454 ** 2 - z ** 2), .013, z, gold, axis)
    rotate(axis, frames, math.radians(-40) * motion)
    disc('Finial', .062, .14, (0, 0, 2.27), gold)
    sphere('Pearl', .085, (0, 0, 2.37), ivory)

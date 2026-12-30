"""Original brass timing wheel."""
import math

import bpy

from .parts import at, box, disc, ring, rotate


def build(shot, colors):
    brass, ink, steel, mint, red, slate = colors
    box('Lower foot', (3.9, 1.55, .18), (0, .19, .09), steel, bevel=.08)
    box('Brass inlay', (3.69, 1.38, .055), (0, .19, .20), brass)
    box('Motor plinth', (3.64, 1.33, .32), (0, .19, .38), ink, bevel=.11)
    box('Support', (.82, .56, 2.05), (0, .41, 1.41), steel, bevel=.14)
    for i, m in enumerate((mint, mint, red)):
        box('Status light', (.12, .025, .045), (-.21+.21*i, -.48, .375), m, bevel=.012)

    bpy.ops.object.empty_add(location=(0, 0, 2.26))
    mount = bpy.context.object
    mount.name = 'Fixed housing'
    mount.rotation_euler.x = math.pi / 2
    disc('Housing', 1.64, .52, (0, 0, -.06), ink, mount, .085)
    disc('Recess', 1.49, .06, (0, 0, .2), steel, mount)
    ring('Polished rim', 1.56, .045, .212, brass, mount)
    for i in range(60):
        a = i * math.tau / 60
        box('Scale', (.10 if i%5 == 0 else .053, .025, .024), at(1.445, a, .24),
            mint if i%5 == 0 else brass, mount, .006, a)

    bpy.ops.object.empty_add()
    wheel = bpy.context.object
    wheel.parent = mount
    wheel.name = 'Rotor'
    disc('Flywheel', 1.19, .20, (0, 0, .355), brass, wheel)
    for i in range(24):
        a = i * math.tau / 24
        box('Tooth', (.22, .17, .20), at(1.216, a, .355), brass, wheel, .025, a)
    disc('Face', 1.04, .045, (0, 0, .474), ink, wheel)
    ring('Concentric inlay', .92, .015, .498, mint, wheel)
    for i in range(6):
        a = i * math.tau / 6
        box('Spoke', (.72, .145, .075), at(.635, a, .519), brass, wheel, .027, a)
        disc('Socket', .105, .035, at(.83, a, .573), steel, wheel, .01)
        disc('Bolt', .063, .04, at(.83, a, .594), mint, wheel, .012)
    disc('Bearing', .42, .15, (0, 0, .55), steel, wheel)
    disc('Cap', .288, .12, (0, 0, .65), brass, wheel)
    disc('Centre', .172, .07, (0, 0, .729), ink, wheel)
    box('Pointer', (.115, .93, .075), (0, .568, .738), red, wheel, .035)
    disc('Fastener', .092, .058, (0, 0, .794), mint, wheel, .013)
    rotate(wheel, shot['frames'], -math.pi * 1.37 * shot.get('motion', 1))

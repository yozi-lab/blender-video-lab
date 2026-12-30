"""Generate only the fittings package for the west tunnel set. Coordinates in metres."""
import argparse
import json
from math import cos, pi, sin
from pathlib import Path

# Match the five centre lines and radii of the existing service pipes at x=0.
PIPES = ((-3.364, .860, .106), (-3.388, 1.130, .029),
         (-3.375, 2.303, .029), (-3.377, 2.400, .034), (-3.368, 2.502, .022))


def saddle(name, x, pipes):
    """Sweep a rectangular steel strap over the pipe bank, bent back to the wall."""
    vertices, faces = [], [[0, 1, 2, 3]]

    def section(outer_y, outer_z, inner_y, inner_z):
        k = len(vertices)
        vertices.extend([[dx, round(y, 6), round(z, 6)] for dx, y, z in
                         [(-.047, outer_y, outer_z), (.047, outer_y, outer_z),
                          (.047, inner_y, inner_z), (-.047, inner_y, inner_z)]])
        if k:
            for i in range(4):
                a, b = k+i, k+(i+1) % 4
                faces.append([a-4, a, b, b-4])

    def flange(z):
        section(-3.590, z, -3.600, z)

    flange(pipes[0][1]-pipes[0][2]-.056)
    for y, z, radius in pipes:
        # Circumscribe the pipe to keep the polygonal chords outside the barrel.
        inner = radius/cos(pi/24)
        outer = inner + .010
        section(-3.590, z-outer, -3.600, z-inner)
        for step in range(-6, 7):
            a = step*pi/12
            section(y+outer*cos(a), z+outer*sin(a), y+inner*cos(a), z+inner*sin(a))
        section(-3.590, z+outer, -3.600, z+inner)
    flange(pipes[-1][1]+pipes[-1][2]+.056)
    faces.append(list(range(len(vertices)-1, len(vertices)-5, -1)))
    return dict(id=name, shape='mesh', material='steel', center=[x, 0, 0],
                vertices=vertices, faces=faces)


def build():
    parts = []
    # Wet pavers end 4 mm short of the original walk. Leave the rail corridor clear.
    for i in range(27):
        parts.append(dict(id=f'paver-{i:02}', shape='box', material='wet_stone',
                          center=[-1-2*i, -2.966, .004], size=[1.992, 1.264, .347], bevel=.012))
    parts.append(dict(id='kerb', shape='box', material='wet_stone',
                      center=[-27, -2.294, .09], size=[53.992, .080, .196], bevel=.009))
    for i, (y, z, radius) in enumerate(PIPES):
        parts.append(dict(id=f'pipe-{i}', shape='tube', material='steel',
                          points=[[-54, y, z], [0, y, z]], radius=radius))
    for i in range(13):
        x = round(-2.09-4.18*i, 4)
        parts.extend([saddle(f'lower-{i:02}', x, PIPES[:2]),
                      saddle(f'upper-{i:02}', x, PIPES[2:])])
        # The arm terminates at the top of the shade. The globe is supplied separately.
        parts.append(dict(id=f'arm-{i:02}', shape='tube', material='steel', radius=.038,
                          points=[[x, -3.53, 3.532], [x, -3.101, 3.532],
                                  [x, -3.02, 3.478], [x, -3.02, 3.434]]))
        parts.append(dict(id=f'shade-{i:02}', shape='cylinder', material='brass',
                          center=[x, -3.02, 3.4095], size=[.328, .328, .049], bevel=.006))
    return dict(id='fittings', owner='fittings', parts=parts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    folder = parser.parse_args().folder
    folder.mkdir(parents=True, exist_ok=True)
    with (folder/'fittings.json').open('x', encoding='utf8') as output:
        json.dump(build(), output, separators=(',', ':'))
        output.write('\n')

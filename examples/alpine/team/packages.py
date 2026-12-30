"""Generate a segmented barrel vault for the interior cut. No Blender imports."""
import argparse
from math import cos, sin, pi
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from bvl.storage import read_json, write_json
from bvl import assembly
from fittings import build as fittings


def vault(name, near, far, radius, outer, footing=-.74):
    # March a rectangular, finite-thickness strip from one spring line to the other.
    vertices, faces = [], []
    profile = [(-1, 0, footing)]
    profile += [(-cos(i*pi/64), sin(i*pi/64), 2.49) for i in range(65)]
    profile.append((1, 0, footing))
    for y, z, h in profile:
        k = len(vertices)
        vertices.extend([[x,r*y,h+r*z] for x,r in
                         ((near,radius),(far,radius),(far,outer),(near,outer))])
        if k:
            for j in range(4):
                a,b = k+j, k+(j+1)%4
                faces.append([a-4,b-4,b,a])
    faces.extend([[3,2,1,0],list(range(len(vertices)-4,len(vertices)))])
    return dict(id=name, shape='mesh', vertices=vertices, faces=faces, material='wet_stone')


def bore(detail):
    parts = [vault('shell',-.103,-54.,3.6,3.86)]
    for i in range(13):
        x = round(-2.09-4.18*i,4)
        parts.append(dict(id=f'globe-{i:02}', shape='cylinder', center=[x,-3.02,3.25],
                          size=[.164,.164,.27],material='brass',bevel=.01))
    if detail:
        for i in range(1,13):
            x = -4.18*i
            parts.append(vault(f'rib-{i:02}',x+.096,x-.096,3.529,3.60,2.45))
    return dict(id='bore',owner='structure',parts=parts)


def team():
    return dict(units='m',modules=[
        dict(id='bore',owner='structure',origin=[0,0,0],visible_frames=[81,132]),
        dict(id='fittings',owner='fittings',origin=[0,0,0],visible_frames=[81,132])],
        joints=[dict(a=[f'fittings.shade-{i:02}',0,0,-.0245],
                     b=[f'bore.globe-{i:02}',0,0,.135],gap=[0,.0001]) for i in range(13)])


def make(folder):
    folder.mkdir(parents=True,exist_ok=False)
    plan = read_json(Path(__file__).resolve().parents[1]/'clearance.json')
    for version in ('shell','ribbed'):
        dest = folder/version
        dest.mkdir()
        write_json(dest/'team.json',team())
        write_json(dest/'bore.json',bore(version=='ribbed'))
        write_json(dest/'fittings.json',fittings())
        model = assembly.plan(dest/'team.json')
    obstacles = ['bvl.bore.shell','bvl.fittings.kerb']
    obstacles += ['bvl.bore.rib-%02d'%i for i in range(1,13)]
    obstacles += ['bvl.fittings.pipe-%d'%i for i in range(5)]
    plan['checks'].append(dict(plan['checks'][1], id='gallery',frames=[81,132],against=obstacles))
    write_json(folder/'clearance.json',plan)
    print({key:len(item['parts']) for key,item in model['modules'].items()})


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    make(parser.parse_args().folder)

"""Reusable procedural materials, geometry and animation."""
import math

import bpy


def material(name, color, metal=0.0, rough=.32):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get('Principled BSDF')
    bsdf.inputs['Base Color'].default_value = (*color, 1)
    bsdf.inputs['Metallic'].default_value = metal
    bsdf.inputs['Roughness'].default_value = rough
    return m


def finish(name, mat, parent=None, bevel=.025):
    obj = bpy.context.object
    obj.name = name
    obj.parent = parent
    obj.data.materials.append(mat)
    if bevel:
        edge = obj.modifiers.new('Soft edge', 'BEVEL')
        edge.width = bevel
        edge.segments = 3
        obj.modifiers.new('Normals', 'WEIGHTED_NORMAL')
    return obj


def disc(name, radius, depth, position, mat, parent=None, bevel=.025):
    bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=radius, depth=depth, location=position)
    return finish(name, mat, parent, bevel)


def box(name, size, position, mat, parent=None, bevel=.02, spin=0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=position)
    obj = bpy.context.object
    obj.dimensions = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.rotation_euler.z = spin
    return finish(name, mat, parent, bevel)


def ring(name, radius, thickness, z, mat, parent=None):
    bpy.ops.mesh.primitive_torus_add(major_segments=112, minor_segments=12,
                                    major_radius=radius, minor_radius=thickness, location=(0, 0, z))
    obj = finish(name, mat, parent, 0)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj


def at(r, theta, z):
    return r * math.cos(theta), r * math.sin(theta), z


def sphere(name, radius, position, mat, parent=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=radius,
                                         location=position)
    obj = finish(name, mat, parent, 0)
    for face in obj.data.polygons:
        face.use_smooth = True
    return obj


def pivot(name, position, parent=None):
    bpy.ops.object.empty_add(location=position)
    node = bpy.context.object
    node.name = name
    node.parent = parent
    return node


def rotate(node, frames, angle, start=0):
    node.rotation_euler.z = start
    if frames > 1 and angle:
        node.keyframe_insert(data_path='rotation_euler', index=2, frame=1)
        node.rotation_euler.z = start + angle
        node.keyframe_insert(data_path='rotation_euler', index=2, frame=frames)

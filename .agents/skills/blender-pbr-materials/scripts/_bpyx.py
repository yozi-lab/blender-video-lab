"""Blender material tool helpers, adapted from EL4CTEO/blender-skills (MIT).
BVL removes unrelated import/render/cleanup helpers and refuses to replace files.
"""
import argparse
import json
import os
import sys

import bpy

MARK = "@@JSON@@"


def argv():
    """Arguments after '--' (Blender ignores them)."""
    return sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def _default(o):
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    if hasattr(o, "__len__") and not isinstance(o, str):
        try:
            return [round(v, 5) if isinstance(v, float) else v for v in o]
        except TypeError:
            pass
    return str(o)


def emit(data):
    """Print compact JSON on one marked line (parsed by run_in_blender.py)."""
    print(MARK + json.dumps(data, separators=(",", ":"), default=_default, allow_nan=False), flush=True)
    return data


class SkillParser(argparse.ArgumentParser):
    def error(self, message):
        emit({"ok": False, "error": message, "usage": self.format_usage().strip()})
        self.exit(2)

    def describe(self):
        """Expose the actual CLI. To save tokens, `dest` appears only when the run() keyword differs from
        the flag (--game-skeleton -> game_skel) and `default` only when there is one."""
        options = {}
        for action in self._actions:
            if action.dest == "help":
                continue
            entry = {}
            if action.dest != action.option_strings[0].lstrip("-").replace("-", "_"):
                entry["dest"] = action.dest
            if action.default is not None:
                entry["default"] = action.default
            if action.nargs == 0:
                entry["sets"] = action.const
            else:
                entry["type"] = getattr(action.type, "__name__", "str")
                if action.nargs is not None:
                    entry["nargs"] = action.nargs
            if action.required:
                entry["required"] = True
            if action.choices is not None:
                entry["choices"] = list(action.choices)
            if action.help:
                entry["help"] = action.help
            options[action.option_strings[0]] = entry
        return {"ok": True, "tool": self.prog, "description": self.description, "options": options}


def parser(doc):
    """Use the first paragraph of the module docstring as the tool description."""
    description = " ".join((doc or "").strip().split("\n\n")[0].split())
    return SkillParser(description=description, allow_abbrev=False)


def cli(run, p):
    """A completed check can return ok=true and pass=false. Only execution errors exit 1."""
    p.prog = os.path.basename(getattr(sys.modules["__main__"], "__file__", p.prog))
    flags = argv()
    if "--help" in flags or "-h" in flags:
        emit(p.describe())
        return
    args = p.parse_args(flags)
    try:
        kwargs = vars(args)
        save = kwargs.pop("save", None)
        if save and not save.lower().endswith(".blend"):
            raise ValueError("--save needs a .blend filename")
        result = run(**kwargs)
        if save and result.get("ok", True):
            path = os.path.abspath(bpy.path.abspath(save))
            if os.path.lexists(path):
                raise FileExistsError("Choose a new .blend output path")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            status = bpy.ops.wm.save_as_mainfile(filepath=path)
            if status != {"FINISHED"} or not os.path.isfile(path) or not os.path.getsize(path):
                raise RuntimeError(f"could not save {path}: {sorted(status)}")
            result["saved"] = path
        emit(result)
        if result.get("ok") is False and bpy.app.background:
            sys.exit(1)
    except Exception as e:  # report, don't dump a traceback into agent context
        emit({"ok": False, "error": f"{type(e).__name__}: {e}"})
        if bpy.app.background:
            sys.exit(1)


def add_common(p, save=True):
    """--objects / --save flags shared by most scripts."""
    p.add_argument("--objects", nargs="+", default=None,
                   help="exact object names (omit for the tool's default scope)")
    if save:
        p.add_argument("--save", default=None, help="CLI only: save .blend after a successful run")
    return p


def objects(names=None, types=("MESH",)):
    """Resolve names -> objects. No names: selected of `types`, else all visible of `types`."""
    if names is not None:
        if isinstance(names, str):
            names = [names]
        names = list(dict.fromkeys(names))
        if not names:
            raise ValueError("empty object list: pass names or omit objects for default scope")
        missing = [n for n in names if n not in bpy.data.objects]
        if missing:
            raise KeyError(f"objects not found: {missing}")
        return [bpy.data.objects[n] for n in names]
    bpy.context.view_layer.update()
    pool = [o for o in bpy.context.view_layer.objects if not types or o.type in types]
    sel = [o for o in pool if o.select_get()]
    return sel or [o for o in pool if o.visible_get()]


def resolve_object(name):
    """One object by name, with an actionable error instead of a bare KeyError."""
    try:
        return bpy.data.objects[name]
    except KeyError:
        raise KeyError(f"object not found: {name}") from None


def tag(block, tool):
    """Track outputs explicitly. A prefix alone does not establish ownership."""
    block["_bas_created_by"] = f"{tool}:{block.name}"
    return block


def owns(block, tool):
    """A renamed or duplicated block, or linked library data, is no longer ours to replace."""
    return (block is not None and not block.id_data.library
            and block.get("_bas_created_by") == f"{tool}:{block.name}")


def layer_materials(objects, key, remove=False, attribute=None):
    """Keep per-object layers off unrelated users, even if they share the mesh or material."""
    if not objects or any(not ob.is_editable for ob in objects):
        raise ValueError("choose at least one editable mesh")
    if attribute and not remove:
        for ob in objects:
            if attribute in ob.data.attributes and not ob.data.get("_bas_" + attribute):
                raise ValueError(f"{ob.name}: attribute {attribute} already exists. Preserve it under another name")
    targets = set(objects)
    external = {s.material for ob in bpy.data.objects if ob not in targets for s in ob.material_slots}
    copies, mats = {}, set()
    for ob in objects:
        if remove and not any(s.material and key in s.material for s in ob.material_slots) and not (
                attribute and ob.data.get("_bas_" + attribute)):
            continue
        if ob.data.users > 1 or ob.data.library:
            ob.data = ob.data.copy()
        for slot in ob.material_slots:
            mat = slot.material
            if not mat or not mat.node_tree or (remove and key not in mat):
                continue
            if mat in external or mat.library:
                if mat not in copies:
                    copies[mat] = mat.copy()
                slot.material = mat = copies[mat]
            mats.add(mat)
    return mats


def layer_node(tree, name, node_type, key):
    """Re-use one recorded node without claiming an artist node with a matching name."""
    current = tree.nodes.get(name)
    if current:
        if current.bl_idname != node_type or not owns(current, key):
            raise ValueError(f"{name} already exists outside this layer. Check the original material")
        return current
    node = tree.nodes.new(node_type)
    node.name = name
    return tag(node, key)


def check_layer_links(materials, key, prefix):
    """Only update or peel off the outer layer. Protect edits made since it was applied."""
    for mat in materials:
        tree = mat.node_tree
        record = json.loads(mat.get(key, "{}"))
        for bsdf in (n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"):
            group = tree.nodes.get(prefix + bsdf.name)
            if group and (bsdf.name not in record or not owns(group, key)):
                raise ValueError(f"{mat.name}: {group.name} is not a recorded layer")
        for name, sources in record.items():
            bsdf = tree.nodes.get(name)
            group = tree.nodes.get(prefix + name)
            if not bsdf or not group or not owns(group, key):
                raise ValueError(f"{mat.name}: recorded layer for {name} has changed")
            for dest, src in sources.items():
                links = bsdf.inputs[dest].links
                if not links or links[0].from_node != group:
                    raise ValueError(f"{mat.name}: {dest} was rewired. Remove newer layers first")
                if "node" in src and src["node"] not in tree.nodes:
                    raise ValueError(f"{mat.name}: original source {src['node']} is missing")


def output_socket(node, identifier):
    """Mix and similar nodes expose multiple sockets with the same display name."""
    return next((s for s in node.outputs if s.identifier == identifier), None) or node.outputs[identifier]


def remove_layer(mat, key):
    tree = mat.node_tree
    for name, sources in json.loads(mat[key]).items():
        for dest, src in sources.items():
            sock = tree.nodes[name].inputs[dest]
            if "node" in src:
                tree.links.new(output_socket(tree.nodes[src["node"]], src["out"]), sock)
            else:
                sock.default_value = src["value"]
    for node in [n for n in tree.nodes if owns(n, key)]:
        tree.nodes.remove(node)
    del mat[key]


def remove_attribute(mesh, name):
    marker = "_bas_" + name
    if mesh.get(marker):
        if name in mesh.attributes:
            mesh.attributes.remove(mesh.attributes[name])
        del mesh[marker]


def object_mode():
    """Leave edit/sculpt/pose modes; most data API work needs OBJECT mode."""
    ob = bpy.context.view_layer.objects.active
    if ob and ob.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")


def node(tree, type_):
    """First node of `type_` (e.g. 'BSDF_PRINCIPLED'). Names are localized - never look up by name."""
    return next((n for n in tree.nodes if n.type == type_), None)


def r(v, n=4):
    """Round a float or a vector for compact JSON."""
    if isinstance(v, float):
        return round(v, n)
    return [round(x, n) for x in v]

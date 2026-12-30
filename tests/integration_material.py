"""Native exercise of the exact scripts delivered with the PBR skill."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bvl import cli, tools, material
from bvl.storage import digest, read_json
from test_storyboard import image


class Materials(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()/'材质 Lab'
        self.root.mkdir()

    def test_all_presets_layer_removal_and_decal(self):
        # One disposable process for all presets, ORM channels, a reversible layer and a decal.
        scripts = Path(__file__).resolve().parents[1]/'.agents/skills/blender-pbr-materials/scripts'
        orm = self.root/'surface_orm.png'
        orm.write_bytes(image(bytes((120,100,200))))
        program = """
import sys, bpy, json
sys.dont_write_bytecode = True
sys.path.insert(0,sys.argv[-3])
import build_pbr_material as pbr, smart_material as finish, decal
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add()
obj = bpy.context.object
for key, (color,rough,metal) in pbr.PRESETS.items():
    info = pbr.run(name='BVL_'+key, objects=[obj.name], preset=key)
    m = obj.active_material
    assert info['material'] == m.name
    bsdf = next(n for n in m.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
    assert abs(bsdf.inputs['Metallic'].default_value-metal) < 1e-4
    assert abs(bsdf.inputs['Roughness'].default_value-rough) < 1e-4
    assert all(abs(x-y)<1e-4 for x,y in zip(bsdf.inputs['Base Color'].default_value,color))
info = pbr.run(name='ORM',objects=[obj.name],textures=[sys.argv[-2]])
m = obj.active_material
bsdf = next(n for n in m.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
assert bsdf.inputs['Metallic'].links[0].from_socket.name == 'Blue'
assert bsdf.inputs['Roughness'].links[0].from_socket.name == 'Green'
assert finish.run(objects=[obj.name],wear=.2,grime=.3)['ok']
assert 'TX_Curvature' in obj.data.attributes
assert finish.run(objects=[obj.name],remove=True)['ok']
assert 'TX_Curvature' not in obj.data.attributes
assert bsdf.inputs['Roughness'].links[0].from_socket.name == 'Green'
placed = decal.run(target=obj.name,at=[0,0,1],size=.25)
assert placed['ok'] and bpy.data.objects[placed['decal']].parent == obj
with open(sys.argv[-1],'w') as stream:
    json.dump(sorted(pbr.PRESETS),stream)
"""
        output = self.root/'presets.json'
        subprocess.run([tools.blender(),'-b','--factory-startup','--offline-mode','--disable-autoexec',
                        '--python-exit-code','1','--python-expr',program,'--',str(scripts),
                        str(orm),str(output)],cwd=self.root,check=True,timeout=120)
        self.assertEqual(json.loads(output.read_bytes()), sorted(material.PRESETS))

    def test_maps_are_packed_and_reopened_before_both_previews(self):
        with patch.object(cli,'ROOT',self.root):
            cmd = ['assets','add','tiles@1','--source','fixture','--name','青瓷',
                   '--license','own','--usage','test']
            for role,rgb in [('base-color',(38,110,120)),('normal',(128,128,255)),
                             ('metallic',(0,0,0)),('roughness',(80,80,80))]:
                path = self.root/(role+'.png')
                path.write_bytes(image(bytes(rgb)))
                cmd.extend(['--'+role,str(path)])
            cli.main(cmd)
            result = cli.main(['material','tiles','--asset','tiles@1','--dx-normal','--tile','2',
                               '--dust','0.2'])
            report = result['inspection']
            self.assertTrue(report['reopened'] and report['layered'] and report['dx_normal'])
            self.assertEqual(report['color_spaces'],
                dict(base_color='sRGB',metallic='Non-Color',normal='Non-Color',roughness='Non-Color'))
            folder = Path(result['blend']).parent
            self.assertEqual(read_json(folder/'recipe.json')['tile'],2)
            self.assertTrue(all(str(self.root).encode() not in Path(p).read_bytes()
                                for p in result['images']))
            (self.root/'assets').rename(self.root/'hidden-library')
            self.assertEqual(cli.main(['material','tiles','--check']),result)
            before = digest(folder/'material.blend')
            (folder/'neutral.png').write_bytes(b'bad')
            with self.assertRaises(ValueError):
                cli.main(['material','tiles','--check'])
            self.assertEqual(digest(folder/'material.blend'),before)

import argparse
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from bvl import assembly, storage


class AssemblyPlan(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.file = self.root/'team.json'
        self.team = {'units':'mm', 'modules':[
            dict(id='grip',owner='metals',origin=[0,0,0],rotation=[0,0,90]),
            dict(id='pad',owner='insulation',origin=[0,60,0])],
            'joints':[dict(a=['grip.tube',50,0,0],b=['pad.foot',0,-10,0],gap=[0,0])]}
        self.grip = dict(id='grip',owner='metals',parts=[
            dict(id='tube',shape='tube',radius=4,material='steel',
                 points=[[0,0,0],[0,0,60],[50,0,60],[50,0,0]])])
        self.pad = dict(id='pad',owner='insulation',parts=[
            dict(id='foot',shape='box',size=[30,20,10],material='rubber')])
        self.save()

    def save(self):
        storage.write_json(self.file,self.team)
        storage.write_json(self.root/'grip.json',self.grip)
        storage.write_json(self.root/'pad.json',self.pad)

    def test_handoff_and_join(self):
        parser=argparse.ArgumentParser()
        assembly.register(parser.add_subparsers())
        args=parser.parse_args(['assembly','split',str(self.file),'--name','pack'])
        info=assembly.command(self.root,args)
        batch=Path(info['folder'])
        self.assertEqual(storage.read_json(batch/'team.json'),self.team)
        self.assertEqual(set(info['owners']),{'grip','pad'})
        self.assertEqual(storage.read_json(batch/'grip.json')['owner'],'metals')
        with self.assertRaises(FileExistsError):
            assembly.command(self.root,args)
        plan=assembly.plan(self.file)
        self.assertAlmostEqual(plan['modules']['grip']['parts']['tube']['radius'],.004)
        self.assertAlmostEqual(plan['joints'][0]['distance_m'],0)
        self.team['modules'][1]['rotation']=[10,0,0]
        self.save()
        with self.assertRaisesRegex(ValueError,'接口'):
            assembly.plan(self.file)

    def test_rebuild_scope(self):
        prior=assembly.plan(self.file)
        with self.assertRaises(ValueError):
            assembly.rebuild(prior, prior, 'pad')
        self.pad['parts'][0]['size'][0]=31
        self.save()
        update=assembly.plan(self.file)
        assembly.rebuild(prior,update,'pad')
        with self.assertRaises(ValueError):
            assembly.rebuild(prior,update,'grip')
        for key, value in [('owner','hijack'),('parent','Mount')]:
            other=deepcopy(update)
            other['modules']['pad'][key]=value
            with self.assertRaises(ValueError):
                assembly.rebuild(prior,other,'pad')

    def test_bad_payload(self):
        original=deepcopy(self.grip['parts'][0])
        for patch in [dict(radius=0),dict(radius=True),dict(points=[[1,1,2]]*2),
                      dict(rotation=[0,1]),dict(code='print(1)'),dict(material='invisible'),
                      dict(shape='mesh',vertices=[],faces=[])]:
            self.grip['parts']=[dict(original,**patch)]
            self.save()
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                assembly.plan(self.file)
        self.grip['parts']=[original]
        self.grip['owner']='elsewhere'
        self.save()
        with self.assertRaises(ValueError):
            assembly.plan(self.file)
        self.grip['owner']='metals'
        self.grip['parts'].append(original)
        self.save()
        with self.assertRaises(ValueError):
            assembly.plan(self.file)

    def test_link_and_duplicate_assignment(self):
        (self.root/'pad.json').rename(self.root/'target.json')
        (self.root/'pad.json').symlink_to(self.root/'target.json')
        with self.assertRaises(ValueError):
            assembly.plan(self.file)
        self.team['modules'].append(self.team['modules'][0])
        storage.write_json(self.file,self.team)
        with self.assertRaises(ValueError):
            assembly.plan(self.file)

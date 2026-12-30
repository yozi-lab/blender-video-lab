"""Reopen a local assembly in fresh Blender processes, then replace just one module."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from bvl import assembly
from bvl.storage import digest, read_json, write_json


class AssemblyIntegration(TestCase):
    def test_partial_and_base(self):
        parser = argparse.ArgumentParser()
        assembly.register(parser.add_subparsers())
        with TemporaryDirectory() as name:
            root = Path(name)

            def run(*args):
                return assembly.command(root,parser.parse_args(['assembly',*args]))

            def scene(info):
                return Path(info['scene'])

            def measured(info):
                return read_json(scene(info).parent/'measured.json')

            example = Path(__file__).resolve().parents[1]/'examples/assembly/team.json'
            base = run('build',str(example),'--name','demo')
            self.assertEqual(base,run('check','demo'))
            self.assertAlmostEqual(measured(base)['joints'][0],0,places=5)
            self.assertEqual(measured(base)['visibility_frames'],[1,80,81,132,133,264])
            spec = dict(units='m',modules=[
                dict(id='cone',owner='design',origin=[0,0,0],visible_frames=[1,1],
                     parent='bvl.grip.tube')])
            write_json(root/'team.json',spec)
            cone = dict(id='cone',owner='design',parts=[
                dict(id='tip',shape='mesh',material='brass',vertices=[
                    [0,0,0],[.03,0,0],[0,.03,0],[0,0,.03]],
                    faces=[[0,2,1],[0,1,3],[0,3,2],[1,2,3]])])
            write_json(root/'cone.json',cone)
            adopted = run('build',str(root/'team.json'),'--name','aug','--base',str(scene(base)))
            self.assertEqual(measured(adopted)['modules']['cone']['tip']['faces'],4)
            for k in ['team','grip','pad']:
                write_json(root/f'{k}.json',read_json(example.with_name(f'{k}.json')))
            spec = read_json(root/'pad.json')
            spec['parts'][0]['size'][0] += 4
            write_json(root/'pad.json',spec)
            after = run('build',str(root/'team.json'),'--name','altered',
                        '--from-run','demo','--module','pad')
            left,right = measured(base)['modules'],measured(after)['modules']
            self.assertEqual(left['grip'],right['grip'])
            self.assertNotEqual(left['pad'],right['pad'])
            self.assertEqual(after['rebuilt'],['pad'])
            self.assertEqual(digest(scene(base)),base['files']['scene.blend'])
            scene(after).write_bytes(b'damaged')
            with self.assertRaises(ValueError):
                run('check','altered')

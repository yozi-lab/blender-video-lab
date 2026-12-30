import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bvl import cli, pipeline, project
from bvl.storage import digest, write_json
from test_storyboard import image


class FrameSelection(unittest.TestCase):
    def test_frames(self):
        from bvl.selection import keyframes
        self.assertEqual(keyframes(20, []), [1, 10, 20])
        self.assertEqual(keyframes(28, []), [1, 14, 28])
        self.assertEqual(keyframes(216, [108, 103, 103]), [1, 103, 108, 216])
        self.assertEqual(keyframes(1, [1]), [1])
        for n in [0, 12, True, '1']:
            with self.assertRaises(ValueError):
                keyframes(11, [n])


class OfflineReview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.run = self.root/'runs'/'archive-v1'
        self.run.mkdir(parents=True)
        self.plan = self.root/'plan.json'
        self.shots = [dict(id='a', frames=3, scene='archived', description='</script><a>'),
                      dict(id='b', frames=1, scene='other')]
        settings = dict(width=32, height=16, samples=1, fps=16)
        p = dict(id='archive', title='测试', version=1, schema=1, render=settings, shots=self.shots)
        write_json(self.run/'project.json', p)
        write_json(self.run/'snapshot.json', {'project.json': digest(self.run/'project.json')})
        write_json(self.run/'mode.json', {'mode':'METAL'})
        jobs = []
        for shot in self.shots:
            folder = self.run/'shots'/shot['id']
            (folder/'frames').mkdir(parents=True)
            (folder/'scene.blend').write_bytes(b'fixture')
            write_json(folder/'spec.json', {**settings, **shot})
            build = dict(blender='5.2.6', sha256=digest(folder/'scene.blend'))
            write_json(folder/'build.json', build)
            job = dict(**settings, id=shot['id'], frames=shot['frames'], sha256=build['sha256'])
            jobs.append(job)
            write_json(folder/'render.json', {**job,'device':'METAL'})
            for i in range(1,shot['frames']+1):
                (folder/'frames'/f'frame_{i:04d}.png').write_bytes(image(bytes([i,2,3])))
        write_json(self.run/'batch.json', dict(schema=1,run=self.run.name,blender='5.2.6',jobs=jobs))
        self.frm = self.run/'shots'/'a'/'frames'/'frame_0002.png'
        self.plan_for(2)

    def plan_for(self, frame):
        write_json(self.plan, {self.run.name: {'events': [{'shot':'a','frame':frame,'label':'撞击'}]}})

    def call(self, *args):
        with patch.object(cli,'ROOT',self.root), patch('subprocess.run',side_effect=AssertionError):
            return cli.main(list(args))

    def build(self, name='screen', *args):
        return self.call('review', self.run.name, '--plan', str(self.plan), '--name', name, *args)

    def test_archived_template_read_only_and_cut(self):
        before = {p:digest(p) for p in self.run.rglob('*') if p.is_file()}
        result = self.build()
        self.assertTrue(Path(result['page']).is_file())
        report = json.loads(Path(result['manifest']).read_text())
        film = report['films'][0]
        self.assertEqual(film['cuts'],[3])
        self.assertEqual([f['global'] for f in film['frames']],[1,2,3,4])
        self.assertEqual(film['frames'][1]['labels'],['中帧','撞击'])
        self.assertFalse(film['video'])
        self.assertNotIn('</script><a>',Path(result['page']).read_text())
        self.assertEqual(before,{p:digest(p) for p in self.run.rglob('*') if p.is_file()})
        with self.assertRaises(ValueError):
            project.load(self.run)
        with self.assertRaises(FileExistsError):
            self.build()

    def test_rejects_stale_notes_and_changed_media(self):
        a = self.build()
        self.call('review-check','screen')
        self.frm.write_bytes(image(bytes([0,1,4])))
        with self.assertRaisesRegex(ValueError,'变化|过期'):
            self.call('review-check','screen')
        feedback = self.root/'feedback.json'
        write_json(feedback,{self.run.name:dict(evidence=a['films'][0]['evidence'],scope='目视',
                   findings=[dict(start=2,end=4,title='切点',text='复看')])})
        with self.assertRaisesRegex(ValueError,'过期'):
            self.build('second','--notes',str(feedback))
        self.assertFalse((self.run.parent/'reviews'/'second').exists())

    def test_visible_gap_and_per_frame_proof(self):
        self.frm.unlink()
        (self.run/'shots'/'a'/'frames'/'frame_0001.png').write_bytes(b'corrupt')
        folder=self.run/'proofs'/'CPU'/'a'
        (folder/'frames').mkdir(parents=True)
        rec=json.loads((self.run/'shots'/'a'/'render.json').read_text())
        write_json(folder/'render.json',{**rec,'device':'CPU'})
        (folder/'frames'/self.frm.name).write_bytes(image(bytes([1,2,3])))
        a=self.build()
        film=json.loads(Path(a['manifest']).read_text())['films'][0]
        self.assertEqual([f['source'] for f in film['frames']],['缺帧','试帧 CPU','正式 METAL','正式 METAL'])
        self.assertEqual(film['valid'],2)

    def test_no_paths_or_invalid_frames(self):
        self.plan_for(4)
        with self.assertRaises(ValueError):
            self.build()
        self.plan_for(1)
        with self.assertRaises(ValueError):
            self.build('../unsafe')
        self.frm.unlink()
        self.frm.symlink_to(self.run/'project.json')
        with self.assertRaises(ValueError):
            self.build()

    def test_validate_film_and_snapshot(self):
        self.plan_for(1)
        (self.run/'film.mp4').write_bytes(b'invalid')
        write_json(self.run/'quality.json',dict(sha256='wrong'))
        with self.assertRaisesRegex(ValueError,'验收'):
            self.build()
        (self.run/'project.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'快照'):
            self.build()

    def test_proof_cli_guards(self):
        with self.assertRaises(ValueError):
            self.call('render',self.run.name,'--keyframes')
        with self.assertRaises(ValueError):
            self.call('render',self.run.name,'--event','a:2')


    def test_notes_bound_to_evidence_and_html(self):
        result = self.call('review', self.run.name,'--inspect','--plan',str(self.plan))
        self.assertFalse((self.run.parent/'reviews').exists())
        notes = self.root/'notes.json'
        write_json(notes,{self.run.name:dict(
            evidence=result['films'][0]['evidence'],scope='帧表',
            findings=[dict(start=3,end=4,title='前后镜头',text='</script>')])})
        ready = self.build('notes','--notes',str(notes))
        self.assertTrue(self.call('review-check','notes')['verified'])
        manifest = Path(ready['manifest'])
        data = json.loads(manifest.read_text())
        data['films'][0]['notes']['scope'] = '错误的覆盖范围'
        write_json(manifest,data)
        with self.assertRaisesRegex(ValueError,'变化|不符'):
            self.call('review-check','notes')

    def test_frame_selection_from_cli_only_in_proofs(self):
        p = json.loads((self.run/'project.json').read_text())
        for s in p['shots']:
            s['scene']='wheel'
        with patch.object(project,'load',return_value=p), patch.object(pipeline,'local') as draw:
            with self.assertRaises(ValueError):
                self.call('render',self.run.name,'--proof','--keyframes','--event','b:2')
            draw.assert_not_called()
            self.call('render',self.run.name,'--proof','--keyframes','--event','a:2')
            self.assertEqual(draw.call_args.kwargs['keyframes_by_shot'],{'a':[2]})
            self.assertFalse((self.run/'status.json').exists())

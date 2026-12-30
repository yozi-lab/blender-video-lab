import json
import tempfile
from pathlib import Path
from unittest import TestCase

from bvl import project


def sample():
    return {"schema": 1, "id": "clock", "version": 3, "title": "时刻",
            "render": {"width": 1920, "height": 1080, "fps": 24, "samples": 16},
            "shots": [{"id": "open", "scene": "wheel", "frames": 96},
                      {"id": "close", "scene": "orrery", "frames": 144}]}


class ProjectTests(TestCase):
    def test_timeline(self):
        plan = project.plan(sample())
        self.assertEqual((plan["frames"], plan["seconds"]), (240, 10))
        self.assertEqual([(s["first"], s["last"]) for s in plan["timeline"]], [(1, 96), (97, 240)])

    def test_fail_before_build(self):
        for section, key, value in (("render", "width", 801), ("render", "fps", True),
                                    ("shots", "id", "../oops"), ("shots", "frames", 0),
                                    ("shots", "id", "con"), ("shots", "scene", "eval"),
                                    ("shots", "width", 800), ("shots", "cmd", "run"),
                                    ("shots", "id", "close"), ("shots", "camera", "none"),
                                    ("root", "schema", 2), ("root", "version", -1),
                                    ("root", "audio", "../outside.wav"), ("root", "audio", "x.mov")):
            p = sample()
            group = {"render": p["render"], "shots": p["shots"][0], "root": p}[section]
            group[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                project.plan(p)

    def test_strict_json(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "project.json"
            for data in ('{"schema":1, "schema":1}', '{"test":NaN}'):
                path.write_text(data)
                with self.assertRaises(ValueError):
                    project.read_json(path)

    def test_audio_and_immutability(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "project.json"
            p = dict(sample(), audio="mix.wav")
            path.write_text(json.dumps(p))
            with self.assertRaises((OSError, ValueError)):
                project.create(path, Path(root)/"runs")
            (path.parent/"mix.wav").write_bytes(b"audio")
            a, b = [project.create(path, Path(root)/"runs") for _ in range(2)]
            self.assertNotEqual(a, b)
            (path.parent/"mix.wav").write_bytes(b"modified")
            self.assertEqual((a/"audio.wav").read_bytes(), b"audio")
            self.assertEqual(project.load(a)["audio"], "audio.wav")
            (a/"project.json").write_text("{}")
            with self.assertRaises(ValueError):
                project.load(a)

    def test_audio_symlink(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)/"project"
            folder.mkdir()
            (folder/"mix.wav").symlink_to(Path(root)/"other.wav")
            (Path(root)/"other.wav").write_bytes(b'')
            path = folder/"project.json"
            path.write_text(json.dumps(dict(sample(), audio="mix.wav")))
            with self.assertRaises(ValueError):
                project.create(path, folder/"runs")

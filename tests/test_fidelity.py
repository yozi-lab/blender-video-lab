"""No media generation. Synthetic numbers exercise measurement and selection."""
import math
import unittest
from unittest.mock import patch

from bvl import fidelity as q


class Measurements(unittest.TestCase):
    def test_parse_strictly_counts_from_one_and_handles_perfect_match(self):
        a = b'n:1 mse_avg:0.00 mse_r:0.00 mse_g:0.00 mse_b:0.00 psnr_avg:inf\n'
        self.assertEqual(q.parse_stats(a, 1), [0])
        self.assertIsNone(q.db(0))
        self.assertAlmostEqual(q.db(6.5025), 40)
        for bad in (a+a, b'', a.replace(b'n:1', b'n:0'),
                    a.replace(b'0.00', b'nan'), a.replace(b'0.00', b'-1')):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                q.parse_stats(bad, 1)

    def test_pool_squared_errors_and_keep_worst_global_frame(self):
        self.assertEqual(q.summary([1, 9], 21)['worst'], 22)
        self.assertAlmostEqual(q.summary([1, 9], 21)['db'], 10*math.log10(65025/5), places=3)

    def test_calibration_never_uses_holdout_to_select_matrix(self):
        metrics = dict(default=[10]*8, bt601=[6]*8, bt709=[15]*8,
                       center601=[3]*5+[9]*3, center709=[8]*5+[1]*3)
        result = q.select(metrics, [(1, 8)], 'unknown')
        self.assertEqual(result['profile'], 'center601')
        self.assertEqual(result['holdout'], 3)
        self.assertEqual(result['improved'], 3)
        self.assertEqual(q.select(metrics, [(1, 8)], 'bt709')['profile'], 'center709')
        self.assertEqual(q.select(metrics, [(1, 8)], 'unknown')['holdout_db'], q.db(9))

    def test_no_holdout_or_regression_in_one_shot_keeps_decoder(self):
        data = dict(default=[10]*14, bt601=[8]*14, bt709=[11]*14,
                    center601=[4]*13+[20], center709=[12]*14)
        self.assertEqual(q.select(data, [(1,7),(8,14)], 'unknown')['profile'], 'default')
        self.assertEqual(q.select({k:v[:5] for k,v in data.items()}, [(1,5)], 'unknown')['profile'], 'default')

    def test_lag_not_confused_with_static_sequence_or_exact_match(self):
        seq = [bytes([v])*10 for v in (10, 25, 70, 70)]
        self.assertEqual(q.alignment(seq, seq)['suspect'], [])
        self.assertEqual(q.alignment(seq, [seq[0], seq[0], *seq[2:]])['suspect'], [2])
        with self.assertRaises(ValueError):
            q.alignment(seq, seq[:-1])

    def test_no_video_output_path_or_adaptive_fps(self):
        with patch.object(q, '_read', return_value=b'n:1 mse_avg:1.00\n') as read:
            q.measure('film.mp4', 'frame_%04d.png', 24, 21, 1, 'center601')
        cmd = read.call_args.args[0]
        self.assertEqual(cmd[-3:], ['-f', 'null', '-'])
        graph = cmd[cmd.index('-filter_complex')+1]
        for word in ('trim=start_frame=20:end_frame=21','repeatlast=0','format=gbrp'):
            self.assertIn(word, graph)
        self.assertNotIn('libx264', cmd)
        self.assertNotIn('-r', cmd)

    def test_focus_bounds_apply_to_source_not_shortened_edit(self):
        self.assertEqual(q.focus([dict(frame=48, box=[0,0,8,4], label='尾帧')],48,8,4)[48]['label'], '尾帧')
        for n, box in [(49,[0,0,8,4]),(1,[1,0,8,4]),(1,[0,0,0,4]),(True,[0,0,1,1])]:
            with self.assertRaises(ValueError):
                q.focus([dict(frame=n,box=box,label='bad')],48,8,4)

    def test_yuv_control_keeps_native_planes_and_uses_absolute_indices(self):
        with patch.object(q,'_read',return_value=b'n:1 mse_avg:5 mse_y:1 mse_u:6 mse_v:7\n') as read:
            residual = q.yuv('film.mp4','frame_%04d.png',16,21,1,'bt601')
        self.assertEqual(residual,{'y':[1],'u':[6],'v':[7]})
        cmd = read.call_args.args[0]
        graph = cmd[cmd.index('-filter_complex')+1]
        self.assertIn('out_color_matrix=bt601',graph)
        self.assertIn('trim=start_frame=20:end_frame=21',graph)
        self.assertNotIn('rgb24',graph)
        self.assertEqual(cmd[-3:],['-f','null','-'])

    def test_holdout_includes_every_nontraining_frame(self):
        values = [10]*13
        data = {key:values for key in ('default','bt601','bt709','center601','center709')}
        self.assertEqual(q.select(data,[(1,6),(7,13)],'unknown')['holdout'],3)

import base64
import hashlib
import unittest
from pathlib import Path

from bvl.critique_page import build_page


class CritiquePageTest(unittest.TestCase):
    def setUp(self):
        self.row = dict(id='A', name='入洞', frame=49, reference='../refs/a #1.png',
                        before='before.png', after='after.png', issues=['偏下'],
                        fixes=['调整机位'], review=['仍需复核'])
        metric = dict(id='arch', axis='y', reference=.185, tolerance=.02)
        self.row.update(before_metrics=[dict(metric, actual=.302, delta=.117, status='drift')],
                        after_metrics=[dict(metric, actual=.18, delta=-.005, status='ok')])

    def test_local_gallery(self):
        page = build_page(Path('.'), '列车', [self.row, dict(self.row, id='B', name='洞内', frame=115)])
        self.assertEqual(page.count('<article'), 2)
        for item in ('../refs/a%20%231.png', 'before.png', 'after.png', 'F115', '偏下', '调整机位',
                     '仍需复核', '18.5%', '30.2%', '18.0%', '+11.7', '-0.5', '超出容差', '容差内',
                     '<dialog', 'type="range"'):
            self.assertIn(item, page)
        script = page.split('<script>')[1].split('</script>')[0]
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("'sha256-" + digest + "'", page)

    def test_uncertain_and_untrusted_text(self):
        mark = '<img src=x onerror="alert(1)">'
        self.row.update(name=mark, review=[mark])
        self.row['after_metrics'][0].update(actual=None, delta=None, status='uncertain', id=mark)
        self.row['before_metrics'][0]['id'] = mark
        page = build_page(Path('.'), mark, [self.row])
        self.assertNotIn(mark, page)
        self.assertIn('&lt;img', page)
        self.assertIn('无法确认', page)
        self.assertNotIn('None', page)
        self.assertNotIn('容差内', page)

    def test_refuses_non_local_images(self):
        for value in ('https://example.org/x.png', '//example.org/x.png', 'javascript:alert(1)'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                build_page(Path('.'), '测试', [dict(self.row, reference=value)])

"""Run from any directory. Never install software, start network jobs or publish output."""
import argparse
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bvl import tools


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--blender', action='store_true', help='also run local Blender integration tests')
    options = parser.parse_args()
    os.chdir(ROOT)
    tools.configure_path()
    if options.blender:
        tools.diagnostics()
    patterns = ['test_*.py']
    if options.blender:
        patterns.append('integration_*.py')
    ok = True
    for pattern in patterns:
        suite = unittest.TestLoader().discover('tests',pattern=pattern)
        if not suite.countTestCases():
            raise SystemExit('No tests found: ' + pattern)
        report = unittest.TextTestRunner(verbosity=1).run(suite)
        ok = ok and report.wasSuccessful()
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

"""Foreground worker. This entry point is also packaged as a standalone zipapp."""
import argparse
from pathlib import Path
import subprocess
import sys

from .exchange import worker
from .render import DEVICES


def main(argv=None):
    parser = argparse.ArgumentParser(description='Render a pinned, trusted Blender batch once')
    parser.add_argument('run')
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--share', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--blender', type=Path, required=True)
    parser.add_argument('--device', default='CPU', choices=DEVICES)
    args = parser.parse_args(argv)
    try:
        blender = str(args.blender.resolve(strict=True))
        version = subprocess.check_output([blender, '--version']).splitlines()[0].split()[1].decode('ascii')
        worker(args.share, args.work, args.run, args.sha256, blender, version, args.device)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
    print('done', args.run)


if __name__ == '__main__':
    main()

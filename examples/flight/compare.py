"""Create a portable local inspection page alongside a verified flight preview."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from bvl import cli
from bvl.storage import read_json


def main(name):
    result = cli.main(['flight',name,'--check'])
    folder = Path(result['preview'])
    rows = read_json(folder/'roll.json')['frames']
    if len(rows) != result['pairs']:
        raise ValueError('缺少逐帧测量，不能生成同步对比页')
    plan = read_json(folder.parent/'plan.json')
    data = json.dumps(dict(rows=rows,fps=plan['fps'],width=plan['width']),
                      allow_nan=False).replace('<',r'\u003c')
    html = Path(__file__).with_name('compare.html').read_text(encoding='utf-8')
    path = folder.parent/'index.html'
    with path.open('x',encoding='utf-8') as dst:
        dst.write(html.replace('/*DATA*/',data))
    print(path)


if __name__=='__main__':
    main(sys.argv[1])

"""Reuse the three selected winter originals, with a scope for each gate."""
from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from bvl.storage import read_json, write_json
from bvl import cli

GOALS = {
    'model': ['检查车身与门拱关系，车厢接缝和车顶结构。', '对照洞口纵深与车头位置，核查拱顶、灯座及管道连接。', '检查车身位置、轮轨和连续桥拱的结构。'],
    'surface': ['比较雪层、暗红漆面与窗框。','比较隧道的湿石、管线、金属车身和玻璃。','比较桥面砌石、覆雪山坡及水面质感。'],
    'light': ['保留冷雪、窗内灯光和渐暗的洞内轨道。','双灯和司机可辨，湿砖有递远暖光，远端洞口缩至约画高一成。','检查前后岸及水面分离、远山纵深与桥拱层次。']
}


def analyze(previous, folder, prefix):
    folder.mkdir(parents=True,exist_ok=False)
    original = read_json(previous)
    for stage,goals in GOALS.items():
        brief = dict(builder='team-builder', title=original['title'], stage=stage, shots={})
        for key,goal in zip('abc',goals):
            item = original['shots'][key]
            shot = {k:item[k] for k in ('shot','frame','reference','anchors','name')}
            brief['shots'][key] = dict(shot,goal=goal)
        file = folder/(stage+'.json')
        write_json(file,brief)
        data = cli.main(['critique',prefix+'-'+stage,'--analyze',str(file)])
        print(stage,{k:v['positions'] for k,v in data['shots'].items()})


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('previous',type=Path)
    parser.add_argument('folder',type=Path)
    parser.add_argument('prefix')
    analyze(**vars(parser.parse_args()))

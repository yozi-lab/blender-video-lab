# 先量尺寸，再做零件和装配

用尺寸明确的刚性零件搭建道具。示例是自行设计的雪地标柱，尺寸来自[示例清单](../examples/parts/marker.json)，不能作为实物测绘数据。Python 控制器只用标准库，构建和重开使用本机 Blender。输出留在本机 `runs/parts/<名称>/`，已有名称拒绝覆盖。

## 从单件到完整装配

在项目根目录运行以下命令。前两条不需要启动 Blender。后两条各自生成独立的可编辑工程。

~~~bash
python3 -m bvl parts materials
python3 -m bvl parts plan examples/parts/marker.json
python3 -m bvl parts build examples/parts/marker.json --name cap-only --part cap
python3 -m bvl parts build examples/parts/marker.json --name marker-v1
python3 -m bvl parts check marker-v1
~~~

`plan` 返回以米为单位的尺寸、全局中心、父子关系、贴合方向、倒角、材料和实际设计间隙。确认数据再构建。清单采用以下约定。

- `units` 统一用 mm、cm 或 m。第一项为根件，其余按父件在前的顺序排列。1 到 512 件，单个长度和中心坐标不超过 100 米，最小尺寸为 0.1 毫米。
- `id` 不重复。每件用 `size` 表示 X、Y、Z 三个方向的全长，`center` 为相对父件中心的位移，根件使用场景坐标。Z 轴向上。可选 `bevel` 为非负倒角宽度，须小于最短边的一半。
- `shape` 可选 box 或 cylinder。圆柱沿 Z 轴，前两个尺寸是同一个直径。子件用 `parent` 指定父件，用 `face` 指定父件的 +x、-x、+y、-y、+z 或 -z 面。圆柱只支持端面连接。
- `gap` 是子件相对父件的允许间隔区间。例如在毫米清单中，`[0,0]` 表示应贴合，`[1,2]` 允许留出 1～2 毫米。实际值随中心和尺寸计算。程序检查接触面投影、间隙、所有零件的相互穿插。按未切角实体排除穿插，以扣去倒角的平面检查支撑范围。这是保守近似，未模拟受力、螺纹、任意旋转或运动净空。

## 只重建改过的部件

单用 `--part cap` 会构建 cap 连同子件 snow，保留原装配中的全局位置，并将选中件与其上游分离。下面的例子从完整工程取副本，把雪帽直径从 180 毫米缩至 162 毫米。

~~~bash
python3 - <<'PY'
import json
from pathlib import Path
spec = json.loads(Path('examples/parts/marker.json').read_text())
next(p for p in spec['parts'] if p['id']=='snow')['size'] = [162,162,20]
with Path('runs/marker-v2.json').open('x') as file:
    json.dump(spec,file)
PY
python3 -m bvl parts build runs/marker-v2.json --name marker-v2 --from-run marker-v1 --part cap
python3 -m bvl parts check marker-v2
~~~

局部重建会先校验原装配，再在副本删除并重做指定子树，同时按新组合的整体尺寸重新布置展示用机位与棚灯。选择范围以外的零件不得改变。若要改动多个分支，请选择共同父件或重新做完整构建。手工改过原工程会导致摘要核对失败，手工版本应另存。

`scene.blend` 中的实体都是独立网格，保留父子关系与可编辑倒角。`spec.json` 保存输入，`job.json` 记录米制尺寸、重建范围和旧版来源。`measured.json` 在另一个禁用自动脚本的 Blender 进程中重开后采集修改器求值后的顶点，检查尺寸、位置、父件、材质与间隙，尺寸和位置允许 0.02 毫米数值误差。工程不得有未打包依赖、脚本或驱动。`receipt.json` 记录各文件摘要。`check` 对照已测数据和摘要，不会重新启动 Blender。工程用于试制，正式使用前仍按[美术三关](look.md)和原审批流程复查。

## 在其他道具复用材质

在 Blender 自带的 Python 中把已信任的项目根加入模块搜索路径，再使用这个接口。几何按米建模，先应用物体缩放。每个预设在同一文件中复用一个可编辑材质，单独修改一件时先对材质执行 `copy()`。

~~~python
from bvl.parts_blender import material
obj.data.materials.append(material('wet_stone'))
~~~

| material | 用途 | 主纹理尺度 | 微表面高度参数 |
| --- | --- | ---: | ---: |
| wet_stone | 潮湿石面，水膜反光 | 135 mm | 2.4 mm |
| lacquer | 暗红漆，透明面漆 | 34 mm | 0.105 mm |
| snow | 积雪，轻微次表面散射 | 25 mm | 0.76 mm |
| brass | 黄铜，斑驳的金属反射 | 16 mm | 0.075 mm |
| steel | 钢，粗糙度变化 | 32 mm | 0.17 mm |
| rubber | 橡胶，细颗粒低反射 | 6 mm | 0.082 mm |

这些数值是程序材质参数。两层物体空间噪声驱动底色、粗糙度和法线，随物体一起运动，表面凹凸不改变实际尺寸。积雪厚度仍由几何给出。

## 本地验证

~~~bash
python3 -m unittest discover -s tests -p test_parts.py -v
python3 -m unittest discover -s tests -p integration_parts.py -v
~~~

第二条实际在临时目录构建、重开并检查整件、子树和替换后的新版本，最后验证被改写的副本无法通过校验。不会投递到远端。

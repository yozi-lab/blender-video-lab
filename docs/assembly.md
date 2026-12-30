# 分模块建模与独立装配

`assembly` 适用于需要多个制作者并行做几何、统一复核装配位置、保留现有动画工程的项目。只需要长方体和竖直圆柱的轴向贴合、穿插检查时，优先用 [parts](parts.md)。本模块支持旋转、折线管和自定义网格。它核验具名接口点的距离，不能由此推断所有表面无碰撞。

## 从分工到装配

总控先写 [team.json](../examples/assembly/team.json)，固定单位、每个模块的负责人、局部原点、朝向、可见帧和共用接口。运行下面的命令不会调用 Blender、模型服务或启动任何 Agent。

~~~bash
python3 -m bvl assembly split examples/assembly/team.json --name handle-work
~~~

返回的 `runs/assignments/handle-work/` 内有一份共同的 `team.json` 和每模块一个空部件表。调度者把同一版总表和各自文件交给不同的 Agent。指定每位只填自己的 `<id>.json`，禁止改总表或写同一份 Blender 文件。样例中金属件由 [grip.json](../examples/assembly/grip.json) 描述，底座和按钮由 [pad.json](../examples/assembly/pad.json) 描述。总控收齐后核对原计划。文件内的 `owner` 用于防止混用，身份和写入范围由调度者管理。

可直接用已填好的样例练习。以实际分工包构建时，把以下路径改为 `runs/assignments/handle-work/team.json`。

~~~bash
python3 -m bvl assembly plan examples/assembly/team.json
python3 -m bvl assembly build examples/assembly/team.json --name handle-v1
python3 -m bvl assembly check handle-v1
~~~

`plan` 按约定文件名读入同级模块，检查分工、形状和接口，输出统一的米制坐标与弧度。缺件、空模块、重名、单位错误、接口超差会阻止构建。生成样例可从第 100 帧看完整装配，底座演示只在 81 到 132 帧可见的布景。新建独立工程会配一个展示机位和棚灯。

要给现有镜头增加部件，在第一次 `build` 时加 `--base /path/to/packed.blend`。只使用可信的本机打包工程，检验后在副本中以禁用自动脚本的后台 Blender 构建。保留原机位、灯、时间线和输出设置。已存在的目标名称会被拒绝。

## 数据约定

- 长度单位由 `units` 统一指定为 `m`、`cm` 或 `mm`。按一 Blender 单位等于一米设计。Z 轴向上，旋转为局部 XYZ 欧拉角，输入单位是度。模块、部件标识用小写字母、数字、连字符和下划线，不超过 24 字符。每模块文件最多 4 MiB，每包最多 128 个模块，每模块最多 1024 件，共最多 2048 件。
- 模块有 `id`、`owner` 和 `origin`。可选 `rotation` 默认全零，`parent` 为底稿里已有对象的准确名称。省略父对象时模块以世界坐标放置，有父对象时相对其局部坐标放置并继承其动画和缩放。制作前确认父对象的尺度。模块空对象命名为 `bvl.<模块>`，零件为 `bvl.<模块>.<部件>`。
- 可选的 `visible_frames: [81,132]` 用每个新增部件的 `hide_render` 关键帧控制渲染，含首尾。视口仍可编辑。重开后在时间线内复核首尾和相邻帧。已有工程须覆盖指定帧段。没有帧段的部件全程显示。
- 每份模块文件含同名 `id`、`owner` 及非空 `parts`。每件需 `id`、`shape`、`material`，可加相对模块的 `center` 和 `rotation`。材质选用 [parts 的预设](parts.md#在其他道具复用材质)，其余字段取决于形状。

| shape | 局部几何 |
| --- | --- |
| box | `size` 按 X、Y、Z 三轴全长给出 |
| cylinder | `size` 为直径、同一直径、高，沿局部 Z 轴 |
| tube | 用 `points` 列出 2 至 8192 个连续路径点，`radius` 指管半径。截面为实心圆，使用封口折线曲线 |
| mesh | `vertices` 列出局部顶点，`faces` 为从 0 起的多边形顶点索引。顶点数和面数均最多 32768，单面最多 4096 个索引。注意面绕序、法向和封口 |

除管线外可指定 `bevel` 倒角。网格校验会拒绝重复面索引、越界和退化面，未验证水密性、自相交或力学性能。

可选 `joints` 的每条记录形如 `{"a":["grip.tube",50,0,0],"b":["pad.foot",0,25,5],"gap":[0,0]}`。首项是模块和部件名，后三项是相对该部件原点、未应用本件旋转的三维点。两件须共享外部父坐标系。装配前及重开后都检查两个锚点在这个坐标系里的欧氏距离。锚点应由制作者选在相接表面，程序不猜测真实接触部位。样例中底座顶面和经 90 度旋转的手柄右端相接。

## 局部重建与复查

先复制样例清单，在副本里只改底座宽度，其他部件文件不变。

~~~bash
python3 - <<'PY'
from pathlib import Path
from bvl.storage import read_json, write_json
src, dest = Path('examples/assembly'), Path('runs/handle-v2-input')
dest.mkdir()
for name in ('team.json','grip.json','pad.json'):
    data = read_json(src/name)
    if name=='pad.json':
        data['parts'][0]['size'][0] += 4
    write_json(dest/name,data)
PY
python3 -m bvl assembly build runs/handle-v2-input/team.json --name handle-v2 --from-run handle-v1 --module pad
python3 -m bvl assembly check handle-v2
~~~

局部更新在上版副本中替换整个目标模块。其他模块、分工、接口、父对象、原点、朝向和可见帧段都须保持一致。重开后比较未改模块的顶点摘要、尺寸、材质和面数。若需修改分工或总表，用原底稿另建新版本。

结果位于 `runs/assemblies/<名称>/`。检查 `scene.blend`、含统一坐标与分工的 `job.json`、实测 `measured.json` 和文件摘要 `receipt.json`。`check` 核对已构建时的记录和文件摘要，不重跑 Blender。宿主检查覆盖对象名、类型、父子关系、切镜标记、画幅和帧范围，未证明所有原动画或画面逐帧不变。复杂动画另做运动与碰撞复查，按 [look-study](look.md) 执行三关和独立审图。参见[雪景列车示例](../examples/alpine/README.md)。

~~~bash
python3 -m unittest discover -s tests -p test_assembly.py -v
python3 -m unittest discover -s tests -p integration_assembly.py -v
~~~

集成测试用本机 Blender 临时构建、从打包工程追加网格、重建一个模块、验证可见帧边沿及拒绝文件漂移，不投递到远端。

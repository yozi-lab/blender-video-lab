# 场景库

项目的每个镜头通过 `scene` 选择一个受信的本地模板。构图、运动、灯光和材质由镜头参数决定，分辨率和采样统一取项目的 `render`。调整镜头时复制项目 JSON，修改版本号和需要变化的字段，重新构建即可。

各镜头支持 look_frames 追加美术检查的帧号，行星仪还可用 atelier 选择累积改造层级。详见[试帧与验收](look.md)。

## 产品棚拍与户外

详见[两个完整静态样例](../examples/studio/project.json)。所有模板都可启用 [cinema](camera.md) 与 [framing](scene-audit.md)。新模板用实例控制物体的运动，不接受旧模板的 `motion`、`palette`、`camera`。

| 字段 | 含义 |
| --- | --- |
| `scene` | `product` 使用主光、补光和轮廓光，灯的距离与能量跟随主物体尺寸，支持 `lighting: studio` 或 `dusk`。`outdoor` 使用独立地面和太阳。 |
| `instances` | 1～64 个实例。每项必填唯一 `id` 与 `model` 版本号。第一个为主物体，`subject` 为其摄影别名，不能作为实例 ID。 |
| 实例 `location` | 旋转后的底面中心，默认世界原点，单位米。`rotation_deg` 为 XYZ 欧拉角。按网格真实顶点范围放置，不做自动避碰。 |
| 实例 `height_m`、`scale` | 指定米制高度，或按库中单位乘比例，二选一。省略则按登记单位原尺寸加载。 |
| 实例 `material`、`detail` | 可选 PBR 版本覆盖，要求模型有 UV。默认保留原材质。可指定 `close`、`medium`、`wide` 预检模型和覆盖材质。最近景别依据人工登记，不自动估计。 |
| 实例 `move_to`、`turn_deg` | 可选底面终点及绕自身竖轴转角。要求至少两帧。相同模型和材质共用网格，各实例保留自己的锚点、比例和姿态。 |
| `environment` | 可选对象，必填 `hdri` 版本，可设 `strength` 和 `rotation_deg`。HDRI 用来照明和展示远景，近景视差要靠实际几何。 |
| `ground`、`tiling_m` | 地面 PBR 版本和每次平铺覆盖的宽度（米）。无贴图时使用内置材质。 |
| 户外 `sun` | 可指定 `azimuth_deg`、`elevation_deg`、`energy`、`angle_deg`。方位从世界 +X 向 +Y 旋转。环境光已含明显太阳时，注意对齐方向或降低能量。 |
| 户外 `ground_radius_m`、`grass`、`scatter`、`seed` | 可选原点附近的柔边地面，草丛采样次数 0～5000、石块数 0～500 和固定种子。草石避开初始主体附近；不会根据运动轨迹让路。 |

实例中的模型是已授权的静态 GLB 或 .blend 指定集合，支持网格和空物体层级。先在本地整理并打包贴图，移除链接、驱动、约束、脚本和额外相机。项目文件不接收可执行路径。剧组模型的骨架、带驱动绑定及外置模拟不属于这个静态导入范围。

若未写 `cinema`，相机按第一个实例的外接范围给默认机位。拍多个物体时应明确相机位置、瞄准点和构图主体。摄影机看向实例的几何中心，可用 `aim_offset` 改变注意点。每个物体的构图要求用具体实例 ID 标明。

## 原有机械模板

```json
{
  "id": "planet",
  "scene": "orrery",
  "frames": 90,
  "description": "摄影机环绕仪器，三颗行星依次越过黄铜刻线。",
  "camera": "orbit",
  "lighting": "dusk",
  "palette": "brass",
  "motion": 0.75
}
```

| 参数 | 可选值与效果 |
| --- | --- |
| `scene` | 必填。`wheel` 机械转轮，`orrery` 三臂机械行星仪。两者均为程序生成的三维模型。 |
| `camera` | `static` 固定全景（默认），`push` 缓推，`orbit` 绕主体旋转 36°，`detail` 局部特写，允许边缘裁切。 |
| `lighting` | `studio` 柔光棚（默认），`dusk` 暖主光与蓝色轮廓光。 |
| `palette` | `brass` 黄铜和蓝黑珐琅（默认），`porcelain` 铜色金属和象牙白釉。 |
| `motion` | -4 到 4 的数字，默认为 1。倍率作用于主体在整个镜头内的转角。负数反转，0 固定主体，摄影机运动不受影响。 |

镜头内的帧号从 1 开始。单帧镜头取首帧姿态。延长镜头会放慢动作，转角不随时长自动增加。转轮默认顺时针转动 246.6°，行星仪的三臂从外向内默认分别转动 106°、178° 和 272°。这是一台用于演示的机械模型，没有模拟真实天体轨道。

## 新增模板

1. 在 `bvl/scenes/` 添加受信的 Python 构建器。机械模板可沿用 `build(shot, colors)`，独立布景参考 [sets.py](../bvl/scenes/sets.py) 的 `build(scene, shot, run)`。所有依赖必须能随工程保存。
2. 将名字加入 [模板白名单](../bvl/scenes/__init__.py)，在 [scene.py](../scene.py) 中显式导入和注册构建函数。按模型尺寸检查 [摄影棚和摄影机](../bvl/scenes/studio.py) 的构图。不要从镜头描述或共享目录加载脚本。
3. 先运行 `python3 -m unittest discover -s tests -p test_scenes.py -v`，再实际渲染首、中、尾帧检查遮挡、边界与运动方向。使用新名字保存结果，保留先前版本。

仅 Blender 进程导入 `bpy`。独立调试时，`scene.py` 在 `--` 后接收目标 .blend 路径和展开后的镜头 spec.json。省略后一个参数会构建旧版 48 帧验收转轮。正常制作从项目入口开始，以便记录任务版本和文件校验值。

# 接触、碰撞和运动净空

在本机 Blender 后台只读打开可信的独立打包工程。按清单检查指定对象在每个整数帧的实际位置。超差时命令返回失败并保留测量记录，供调整源模型或动作后另起版本。检查不会渲染、保存原场景或投递任务。

## 在独立工程中使用

下面以需要自备工程的列车示例[清单](../examples/alpine/clearance.json)为例。工程留在本机，示例名称需要未占用。

~~~bash
scene=runs/alpine/train.blend
python3 -m bvl clearance train-motion --blend "$scene" --plan examples/alpine/clearance.json
python3 -m bvl clearance train-motion --blend "$scene" --plan examples/alpine/clearance.json --check
python3 -m bvl look-study train-study --blend "$scene" --clearance train-motion --event 49 --event 80 --event 81 --event 107 --event 115 --event 133 --event 214
~~~

登记 `--clearance` 会将同一工程对应的通过报告绑定到这一次 [look-study](look.md) 检查。之后查询和提交都复核该记录。原有工程不补签。有指定参考的项目还要在登记时绑定相应参考，继续独立审图、三关、动态预览和审批。

`runs/clearance/<名称>/` 包含锁定的 `plan.json`、逐帧数据 `samples.jsonl` 和汇总 `report.json`。每一行依次为帧号、规则 ID、按 moving 顺序排列的测量值。每个测量值给出米制间隙、目标对象和是否检出三角面相交。汇总按规则提供最差帧、双方对象、样本数、失败样本数、失败帧数和首次失败帧。`--check` 不启动 Blender，它重算逐帧汇总并核对工程、清单、样本、测量脚本的摘要。指定 `--plan` 还会校对期望清单。更改工程或测量脚本后，用新名称重新测量。

## 怎样写清单

~~~json
{
  "frames": [1, 120],
  "checks": [
    {"id":"landing","kind":"contact","moving":["Foot.L","Foot.R"],"against":["Deck"],"tolerance_m":0.002,"frames":[76,120]},
    {"id":"arch","kind":"clearance","moving":["Cab","Roof"],"against":["Arch"],"minimum_m":0.12,"surface":true}
  ]
}
~~~

- 顶层帧范围必须等于工程起止帧，步长为 1。每条规则默认覆盖全片，可指定包含首尾的片段。例如双脚只在落地后检查接触，起跳时另测头顶净空。没有规则覆盖的帧没有检查结果。列出准确对象名，规则区间内对象必须存在且可测。拒绝空几何、隐藏对象和视口与渲染开关不一致的修改器。
- `contact` 以世界 Z 轴为竖直方向。对每个运动件，从其求值后顶点对应的 XY 位置向下寻找支撑件最高表面，取最小有符号高度差。正值表示留缝，负值表示低于支撑面。绝对值超过容差或完全无支撑命中即失败。适用于轨道、台面等上方能直接落脚的支撑面。每个需要单独验证的支点应拆成独立运动件。顶点采样可能漏掉仅发生在边或面内部的接触，不能判断摩擦、打滑或侧向接触。
- `clearance` 默认用两物体世界坐标包围盒之间的最短距离作为**保守下界**。例如两根斜管的包围盒可能先相交。对隧道内壁等中空表面可显式启用 `surface`，逐个目标三角形取包围盒与运动件包围盒的最小距离。该模式只检查目标表面，不判断整个物体是否处于封闭实体的内部。下界低于要求一律阻断。下界为零时用 BVH 再查实际三角面相交。`intersects=true` 是查到面相交，`false` 并不排除包围或共面情况。需区分保守阻断和实测相交，必要时将过大的运动件分片检查。
- 每帧取依赖图求值后的网格和世界矩阵，按场景单位换算为米。支持 MESH 和有实体表面的 CURVE，曲线临时转网格后立即释放。限单场景、单视图层。仅覆盖列出的几何及整数帧，未展开集合实例、材质置换、渲染专用细分或帧间连续碰撞。仍须看动态预览。

## 本机验证

~~~bash
python3 -m unittest discover -s tests -p test_clearance.py
python3 -m unittest discover -s tests -p integration_clearance.py
~~~

第二条用临时三帧工程验证起末帧正常但中间帧浮空、墙面相交、可见区间、曲线管道和记录改动。示例清单的 0.15 毫米轮轨容差和 0.1 米净空是这份动画的试验目标，不是铁路工程规范。

# 飞行试镜与同帧测角

用同一条航线评估转弯倾斜。相机从原相机的构图出发，朝向前方，先从原始角度平滑过渡，再以短前瞻跟随路径。A 不额外倾斜，B 叠加局部滚转。视角差异全部在 Blender 内逐帧生成。工程中的两段首尾相接，中间是一次硬切。

## 先看轨迹，再决定检查帧

```sh
python3 -m bvl flight example --trace examples/flight/north.json
```

这一步只需要 Python。返回 `trajectory_only`、每段帧数和时长、正负侧倾峰值及两段的事件帧。示例每段 84 帧，第 22 帧和第 70 帧分别达到正负峰值。峰值的 `frame` 是段内帧号，`level_frame` 是第一段的全片帧号（不加侧倾），`banked_frame` 是第二段的全片帧号（施加侧倾）。示例里对应第 22 ↔ 106、70 ↔ 154 帧。另看 84 → 85 的硬切。没有读取原工程、渲染或测量碰撞。技术源头与适用范围见 [Nano 七个案例](nano-code2video.md)。

## 准备同一路径的 A/B 试验

需要已通过三关的静态 study 和对应试帧。把[航线计划](../examples/flight/north.json)复制到 `projects/flight/`，换为实际 study、机位和障碍物。按[参考清单格式](critique.md)在同一目录准备 model.json、surface.json、light.json。每份写两段的起始帧及各自的参考图、检查点和测量范围。

~~~bash
name=north-trial-02
for stage in model surface light; do
  python3 -m bvl critique "$name-$stage" --analyze "projects/flight/$stage.json" || exit 1
done
python3 -m bvl flight "$name" --plan projects/flight/north.json
dir="runs/flights/$name"
python3 -m bvl clearance "$name" --blend "$dir/scene.blend" --plan "$dir/clearance.json"
python3 -m bvl look-study "$name" --blend "$dir/scene.blend" --clearance "$name" --references "$name" \
  --event 22 --event 43 --event 70 --event 85 --event 106 --event 127 --event 154
python3 -m bvl look-study "$name" --render
~~~

任何一步失败先查原因。按[三关独立审图](critique.md#强制三关独立审图)把每关的 blind 目录交给独立审图者。通过后制作人逐帧看图并按 [look-study](look.md) 评分、提交、进入下一关。这里各关对照两段的起始帧，其他风险帧由制作人审阅。改镜头后新建版本，按新的峰值、时长和切点调整取样。

~~~bash
python3 -m bvl look-study "$name" --check "$dir/scene.blend"
python3 -m bvl flight "$name" --preview "$name"
python3 -m bvl flight "$name" --check
python3 examples/flight/compare.py "$name"
~~~

默认使用本机 CPU，也可按[美术检查说明](look.md)指定已经验证的设备。预演会渲染全段，写入 preview 下的无声 level.mp4、bank.mp4 和 pair.mp4。打开 index.html 可逐帧切换和慢放。相对链接依赖同一目录结构。预演和对照页均拒绝覆盖。复核命令只核对工程、绑定的三关和净空、版本、轨迹与输出摘要，不重新渲染或重新测角。没有用户审批或远端提交步骤。

## 计划和限制

- 使用米制静态 Cycles 工程，无动画数据、脚本和外部依赖。要求居中的透视镜头、无景深、近裁面至少 2 cm。预演为方形像素 16:9，禁用运动模糊。每段 12–240 帧、12–60 fps，宽 320–960 且为 32 的倍数，1–16 采样。
- forward_m 是世界 XY 平面前进向量，left_m 是相对其向左的平滑侧移，drop_m 为总降高。左右加速度由五次曲线导数给出。按 atan2(横向加速度, 9.81) 乘 bank_fraction，限幅 24°，时间常数 0.14 秒。是相机姿态模型，没有模拟电机、风力和完整飞行器。尾帧仍有速度和少量侧倾，适合接镜。
- 先在原场景沿每个连续帧间的相机中心线发射射线。另用 2 cm 方块对指定网格的三角形包围盒测整数帧净空。测量块置于镜后 2 cm，净空下限相应由 25 cm 提高到 27 cm。若测量块包住光心，白模棚灯的中心射线会先打中它，照明随错误距离缩小。这里只约束列出的表面和中心线，不保证机翼、视锥、帧间体积或未列出的物体无碰撞。
- 从两段 PNG 的九个同心圆独立搜索旋转角，再对比 track.json。正值表示画面顺时针倾斜。最大误差在 1° 以内为 matched，超差为 review，证据不足为 unverified。低纹理、旋转对称、弱匹配或不完整帧不能判通过。移轴、变焦、人物运动、光线变化或光轴不同均不适用。结果只说明侧倾幅度，不证明飞行真实或观看舒适。另看画面噪点和速度变化。

~~~bash
python3 -B -m unittest discover -s tests -p 'test_flight*.py'
~~~

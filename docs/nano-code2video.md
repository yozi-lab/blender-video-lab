# Nano Code2Video 的七个案例

[项目 Skill](../.agents/skills/nano-code2video/SKILL.md) · [飞行试镜](flight.md) · [材质试样](materials.md)

## 哪些方法已经接入

项目参考了 [NVlabs 独立 Skill](https://github.com/NVlabs/nanolize/blob/6d45b185aeb4d3417d129741882842042037fa01/nano-code2video/skill/SKILL.md) 的分镜、参数化建模和关键帧复核方法。BVL 的 `flight` 工具在同一路线上分别验证无侧倾与随动侧倾，区分预期轨迹、实际画面与主观舒适度。其余方法按镜头需要选用。

```sh
python3 -m bvl flight example --trace examples/flight/north.json
```

这条命令无需 Blender 或已有工程，输出两个方向的侧倾峰值与建议检查帧。它不会生成视频、签发审图回执或触发远端任务。完整的画面对照需要先准备自己的静态工程和三关参考。上游 [Linux / Slurm 调度器](https://github.com/NVlabs/nanolize/blob/6d45b185aeb4d3417d129741882842042037fa01/nano-code2video/harness/docs/LIMITATIONS.md) 不随包提供。

## 镜头与运动

| 作品及代码 | 源码做法 | 在本项目如何使用 |
| --- | --- | --- |
| Rally in the Rain · [轮胎与悬挂](https://github.com/NVlabs/nanolize/blob/3e4a3a542106457f4c7cb5daec7961ac8249cfdc/scene/simulate.py#L876-L965)、[分层雨雾](https://github.com/NVlabs/nanolize/blob/3e4a3a542106457f4c7cb5daec7961ac8249cfdc/render/rainy.py#L47-L54) | 一份模拟产生载荷、悬挂和事件。天气单独调整，雨雾切薄层后相应增加透明反弹上限。 | 先固定路线、时间和焦距，改变相机侧倾并验证。薄雾可在第二轮单独试，透明反弹数会影响成本。示例未移植车辆动力学。 |
| The Last Bowl · [首镜](https://github.com/NVlabs/nanolize/blob/2adbf64d1cea2a63d8629d71cd73fc49efa18155/scenes/lb_a/shot_s1.py#L15-L43)、[路面积水](https://github.com/NVlabs/nanolize/blob/2adbf64d1cea2a63d8629d71cd73fc49efa18155/scenes/lb_a/region_road.py#L226-L335) | 相机和目标独立运动，镜头边界仍有速度。水洼合并建网格，深度影响边缘。 | 示例航线保留向前速度，视线短暂前瞻。静态积水适合平坦街面，坡道上需要另做高程与流向。 |
| Space Elevator · [瞄准塔体](https://github.com/NVlabs/nanolize/blob/32ff7616feefc59a4800d235775ce41433f4541f/scenes/elev_a/shot_s1.py#L10-L43)、[表面变化](https://github.com/NVlabs/nanolize/blob/32ff7616feefc59a4800d235775ce41433f4541f/scenes/elev_a/surface.py#L286-L320) | 横移时跟踪主体方位角并加构图偏移。按法线方向与边缘距离控制表面变化。 | 若钟楼要留在画内，可另做目标跟随对照。示例航线跟随路径，钟楼会离开画面。 |
| Apollo 11 · [着陆检查](https://github.com/NVlabs/nanolize/blob/a186eb99f95aae197086d18e1090312aae123dae/refine/check_landing.py#L63-L118)、[抖动工具](https://github.com/NVlabs/nanolize/blob/a186eb99f95aae197086d18e1090312aae123dae/kit/tremble.py#L265-L302) | 逐脚检查离地、触地后滑动和连接误差。可用像素幅度反算远景角抖动。 | 接触检查用于脚掌和轮轨。近景还有视差，远景限幅不能代表整幅画面的运动。 |

## 光线与近景

| 作品及代码 | 源码做法 | 在本项目如何使用 |
| --- | --- | --- |
| Nano Interstellar · [屏幕补光](https://github.com/NVlabs/nanolize/blob/ced54f64bc6766fd9af1fc7240b2f5448386bc69/scenes/bhole/look.py#L247-L287)、[世界光](https://github.com/NVlabs/nanolize/blob/ced54f64bc6766fd9af1fc7240b2f5448386bc69/scenes/bhole/base.py#L201-L205) | 用矩形灯近似发光屏幕的贡献，分开控制镜面反射和漫反射。 | 可用于夜景橱窗。逐盏关灯做同帧检查，防止重复照明。 |
| Relay Station · [风雪分层](https://github.com/NVlabs/nanolize/blob/41741a29131482374dffe7ad3f41e0c15f437c84/scene/look.py#L445-L538)、[近景阵风](https://github.com/NVlabs/nanolize/blob/41741a29131482374dffe7ad3f41e0c15f437c84/scene/shot_s1.py#L358-L404) | 远景雾层以不同速度移动，近处粒子按风带分布。 | 适合列车远山与近景风雪分开制作。穿越路线不能碰到背景面片。 |
| The Watchmaker · [微距构图](https://github.com/NVlabs/nanolize/blob/8268c8bf3f74c31cd7863cabcfb290afd40102d8/scenes/show_watchmaker/shot_s3.py#L23-L60)、[游丝](https://github.com/NVlabs/nanolize/blob/8268c8bf3f74c31cd7863cabcfb290afd40102d8/scenes/show_watchmaker/region_heart.py#L889-L925) | 由物体覆盖画宽反推相距，跟随侧移调整焦点。周期形变用同一相位，在子帧取样。 | 钟楼机械近景可先锁定齿轮占画宽比例，再验焦点与快门区间。周期形变仍需碰撞检查。 |

## 如何判断有效

[运动预演](https://github.com/NVlabs/nanolize/blob/6d45b185aeb4d3417d129741882842042037fa01/nano-code2video/harness/docs/TIME.md) 建议在转向和事件附近连续看帧。[数据与画面对照](https://github.com/NVlabs/nanolize/blob/6d45b185aeb4d3417d129741882842042037fa01/nano-code2video/harness/docs/PROOF.md) 将通道数据、保存的场景和渲染运动分开检查。本地试验只处理同一位置、同一光轴、不同滚转角的两个镜头。先从两张实渲独立测角，再比较轨迹表。与上游通用区域位移测量的适用范围不同。

七个分支均按所链接的版本做源码研究。没有运行上游的影片生产脚本、下载其音乐或影片、启动集群或模型服务。作品的资产条款需单独核对。

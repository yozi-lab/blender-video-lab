# 制作手册

[首页](../README.md) · [首次安装](setup.md) · [技术设计](RD.md) · [English](../README.en.md)

**第一次来**　先运行 `python3 -m bvl demo`。下文的 `RUN` 指输出中的实际运行编号，`NAME` 用新的小写英文名称。Windows 把 `python3` 换成 `py -3`。

## 随包的两套 AI Skill

运行 `python3 -m bvl skills` 核对文件、许可和命令。AI 客户端没有自动识别时，打开根目录 `AGENTS.md`，直接读取对应的 `SKILL.md`。

- [Nano Code2Video](../.agents/skills/nano-code2video/SKILL.md) · [七个案例与轨迹复核](nano-code2video.md)
- [Blender PBR Materials](../.agents/skills/blender-pbr-materials/SKILL.md) · [试样与贴图](materials.md) · [双光位样本册](materials.html)

## 一条短片的制作路径

| 想做什么 | 从哪里开始 | 可以看到什么 |
| --- | --- | --- |
| 安装工具，检测设备 | [先检查再应用](setup.md) | 本机安装计划、插件和硬件摘要 |
| 学一份分镜 | [轻量示例](../examples/debut/project.json) · [高清示例](../examples/showcase/project.json) | 同一组镜头，两档渲染规格 |
| 摆放物体，调整镜头 | [场景](scenes.md) · [资产](assets.md) · [摄影](camera.md) | 镜头参数、素材版本、拉焦和运镜 |
| 重开工程检查 | [镜头审查](scene-audit.md) · [实时试调](live.md) | 构图边界、数据完整性、独立的调灯副本 |
| 评估画面 | [白模、材质、灯光](look.md) · [参考与独立审图](critique.md) | 同帧对照、逐镜问题、返修和复查 |
| 检查运动 | [动态预览与审批](preview.md) · [运动诊断](motion.md) · [接触与净空](clearance.md) | 轨迹、交接、遮挡与风险帧 |
| 导出短片 | [剪辑、字幕与验收](edit.md) · [可选工作机](windows-worker.md) | 成片、分镜表、质量记录 |
| 重新剪辑 | [审片](review.md) · [后期版本](post.md) · [选段](cuts.md) · [配音](dubbing.md) | 原版与修订版并存，按帧对齐 |
| 检查多版本交付 | [双片验收](acceptance.md) · [工程协议](architecture.md) | 原帧、编码画面和版本记录之间的对应关系 |

## 三种学习材料

**可直接运行**　[机械转轮](../examples/wheel/project.json)、[一秒与一年](../examples/clockwork/project.json)、[同机位三关](../examples/plate/project.json)和[零件装配](assembly.md)都不依赖个人素材。`plate` 有意要求逐关检查，使用 `build` 和 `look`。可从[标柱零件](parts.md)学习怎样定义尺寸与间隙。

**自备素材**　[产品棚拍与户外](../examples/studio/README.md)给出所需版本和来源。[飞行预演](flight.md)需要已经验收的静态工程。[雪景桥梁](../examples/alpine/README.md)是按特定对象命名编写的改造配方，附有独立几何测试，不包含影片工程。

**可选模型服务**　[网格导入与本机生成](meshgen.md)、[灰模与深度参考](guides.md)、[候选对照](assist.md)、[画面采用规则](candidate.md)、[本机视频工作流](local-video.md)、[云端适配器](providers.md)。首次试渲完全不需要这些服务。真实提交前应单独核对授权、费用、服务条款及素材去向。

## 找回一次运行

```sh
python3 -m bvl list
python3 -m bvl status RUN
python3 -m bvl inspection RUN
python3 -m bvl verify RUN
```

`inspection` 适用于已建好的工程，`verify` 适用于已交付的影片。两者都不能代替看图。需要修改时另建版本，保留旧运行。查看全部入口用 `python3 -m bvl --help`。

# 发行说明 · Distribution notes

## 项目许可 · Project license

Copyright (C) 2026 Blender Video Lab contributors

自 v0.1.0 起，除另有标注的第三方内容外，Blender Video Lab 社区版按 [GNU 通用公共许可证第 3 版或任何后续版本](LICENSE)（`GPL-3.0-or-later`）发布，涵盖控制器、Blender 脚本、Shot Desk 插件、文档及示例。允许商业使用。分发修改版时须遵守 GPL 的许可、变更标注和源码提供要求。软件按现状提供，不作担保。

Starting with v0.1.0, Blender Video Lab is free software. You may redistribute it and/or modify it under the terms of the [GNU General Public License](LICENSE) as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version. This covers the controller, Blender scripts, Shot Desk add-on, documentation and examples, except where separate terms are identified. The software is provided without warranty, including the implied warranties of merchantability and fitness for a particular purpose.

仅使用本工具渲染自己的影片，不会让影片自动适用 GPL。使用第三方素材、模型或服务时，请另行核对授权。

Using the tools to render your own film does not by itself put the film under the GPL. Check the separate terms for any assets, models or services you use.

## 宣传片 · Showreel

《希干希纳区 · 越过晨钟》是以《进击的巨人》中的城镇为灵感制作的非官方致敬短片。影片、预览和海报仅用于作品展示，不在本仓库的软件许可范围内。相关原作权利归各自权利人所有。公开版无声，未附城市工程、参考素材或配乐。

*Shiganshina · Dawn Flight* is an unofficial fan film inspired by the town in *Attack on Titan*. The film, preview and poster are presented for viewing and are outside the software license. Rights in the original work remain with their respective holders. This silent presentation excludes the city project, reference files and soundtrack.

## 包含的内容

- Python 控制器、Blender 场景脚本、Shot Desk 面板、离线页面、测试与示例配置。
- [日心仪封面](docs/media/orrery.png)来自随附的[分镜](examples/cover/project.json)和[机械模型](bvl/scenes/orrery.py)。发行 ZIP 的离线入门页还包含由[放映版分镜](examples/showcase/project.json)生成的两秒无声短片。仓库源码中的入门页使用静帧。
- 不包含个人项目、素材库、软件安装包、模型权重、第三方程序或用户设备记录。

## 随包 Skill 来源与变更

以下上游组件各自保留许可证。项目整体的授权决定与第三方组件分开。

| 来源与固定版本 | 保留的版权与许可 | 本版适配 |
| --- | --- | --- |
| [NVlabs/nanolize · Nano Code2Video](https://github.com/NVlabs/nanolize/tree/6d45b185aeb4d3417d129741882842042037fa01/nano-code2video/skill) | Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved. [Apache-2.0](.agents/skills/nano-code2video/LICENSE) | 沿用原工程的项目级改写。重写 Blender 命令与分镜参考，接入本地运镜、三关与净空检查。未打包上游集群、清理脚本、影片和音频。 |
| [EL4CTEO/blender-skills · Blender PBR Materials](https://github.com/EL4CTEO/blender-skills/tree/d26a1324ab74b5e1b952b1f7d5e776231d3aae8e/skills/blender-pbr-materials) | Copyright (c) 2026 EL4CTEO. [MIT](.agents/skills/blender-pbr-materials/LICENSE) | 保留预设、材质构建、表面层、贴花和参考资料。适配 Python 入口、颜色空间、节点初始化、保存保护和本机试样。移除未用的通用导入、清理与渲染辅助函数。 |

The embedded upstream components keep their own licenses. The local Nano guide replaces the upstream invocation and cleanup example. The PBR tools and references are adapted to BVL's local workflow. The bundled sample renders were generated in Blender from the project scene and material settings.

## 本机视频工作流 · Local video workflow

本机视频适配器的节点和采样设计参考了 [blender-wan-6gb](https://github.com/arasarkan/blender-wan-6gb/tree/b9474829297f81677589228d6ad30ccd71d3ce5a)（Copyright (c) 2026 aras arkan）。[上游 MIT 许可及适配说明](docs/local-video.md#上游许可)。

The local video adapter draws on the node and sampling design of blender-wan-6gb. Its [MIT notice](docs/local-video.md#上游许可) is included with the workflow guide.

## 外部组件

| 组件 | 用途 | 获取方式 |
| --- | --- | --- |
| [Blender](https://www.blender.org/) | 建场、Cycles、内置 Python | 使用本机安装或从官方发布源单独取得 |
| [Node Wrangler](https://docs.blender.org/manual/en/latest/addons/node/node_wrangler.html) 和 [Rigify](https://docs.blender.org/manual/en/latest/addons/rigging/rigify/index.html) | 可选的节点与绑定工具 | 由 Blender 提供，仓库不复制源码 |
| [FFmpeg](https://ffmpeg.org/) 和 [ffprobe](https://ffmpeg.org/ffprobe.html) | 编码、转封装与解码检查 | 使用本地发行包或单独获取 [Gyan Windows 构建](https://www.gyan.dev/ffmpeg/builds/) |
| [Python](https://www.python.org/) | 运行控制器与测试 | 使用系统或官方解释器 |
| [示例素材来源](examples/studio/README.md) | 可选的模型、贴图与环境光 | 仅提供来源和配置。使用者自行获取、核对适用许可并登记 |

外部组件分别遵循各自的许可和使用条款。项目与这些上游团队无隶属关系。云端、ComfyUI 和工作机适配均是可选功能。

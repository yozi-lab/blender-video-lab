# 发行说明 · Distribution notes

这是供维护者审阅的私有候选版。是否公开、何时公开、使用什么许可证，留待维护者审核决定。仓库中没有为整个项目授予开源许可。

This is a private review build. Publication and project-wide licensing are pending maintainer review. This repository does not grant a project-wide open-source license.

## 包含的内容

- Python 控制器、Blender 场景脚本、Shot Desk 面板、离线页面、测试与示例配置。
- [日心仪封面](docs/media/orrery.png)来自随附的[分镜](examples/cover/project.json)和[机械模型](bvl/scenes/orrery.py)。发行 ZIP 的离线入门页还包含由[放映版分镜](examples/showcase/project.json)生成的两秒无声短片。仓库源码中的入门页使用静帧。
- 不包含个人项目、素材库、软件安装包、模型权重、第三方程序或用户设备记录。

## 外部组件

| 组件 | 用途 | 获取方式 |
| --- | --- | --- |
| [Blender](https://www.blender.org/) | 建场、Cycles、内置 Python | 使用本机安装或从官方发布源单独取得 |
| [Node Wrangler](https://docs.blender.org/manual/en/latest/addons/node/node_wrangler.html) 和 [Rigify](https://docs.blender.org/manual/en/latest/addons/rigging/rigify/index.html) | 可选的节点与绑定工具 | 由 Blender 提供，仓库不复制源码 |
| [FFmpeg](https://ffmpeg.org/) 和 [ffprobe](https://ffmpeg.org/ffprobe.html) | 编码、转封装与解码检查 | 使用本地发行包或单独获取 [Gyan Windows 构建](https://www.gyan.dev/ffmpeg/builds/) |
| [Python](https://www.python.org/) | 运行控制器与测试 | 使用系统或官方解释器 |
| [示例素材来源](examples/studio/README.md) | 可选的模型、贴图与环境光 | 仅提供来源和配置。使用者自行获取、核对适用许可并登记 |

外部组件分别遵循各自的许可和使用条款。项目与这些上游团队无隶属关系。云端、ComfyUI 和工作机适配均是可选功能。发布前应逐项核对代码来源、Blender 插件的分发条件、作品与第三方引用。

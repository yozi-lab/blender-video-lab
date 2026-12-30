<p align="center"><img src="docs/media/mark.svg" width="62" alt=""></p>
<h1 align="center">Blender Video Lab</h1>

<p align="center"><strong>从一页分镜，到一部可以逐帧修改的短片。</strong></p>

<p align="center">
  <a href="https://github.com/zyz1994-9900/blender-video-lab/releases/download/v0.1.0/Blender-Video-Lab.zip"><b>下载体验包</b></a>　·　
  <a href="https://github.com/zyz1994-9900/blender-video-lab/releases/download/v0.1.0/Shiganshina-Dawn-Flight-1080p60.mp4">宣传片 · 1080p60</a>　·　
  <a href="docs/README.md">制作手册</a>　·　
  <a href="docs/RD.md">技术设计</a>　·　
  <a href="LICENSE">GPL-3.0-or-later</a>　·　
  <a href="README.en.md">English</a>
</p>

<p align="center">
  <a href="https://github.com/zyz1994-9900/blender-video-lab/releases/download/v0.1.0/Shiganshina-Dawn-Flight-1080p60.mp4">
    <picture>
      <source media="(prefers-reduced-motion: reduce)" srcset="https://github.com/zyz1994-9900/blender-video-lab/releases/download/v0.1.0/Shiganshina-Poster.jpg">
      <img src="https://github.com/zyz1994-9900/blender-video-lab/releases/download/v0.1.0/Shiganshina-Preview.webp" width="100%" alt="希干希纳区的清晨。镜头贴着运河穿过木桥，掠过钟楼，拉升至城墙外。点击下载完整宣传片。">
    </picture>
  </a>
</p>
<p align="center"><strong>希干希纳区 · 越过晨钟</strong>　 ·　 <a href="https://github.com/zyz1994-9900/blender-video-lab/releases/download/v0.1.0/Shiganshina-Dawn-Flight-1080p60.mp4">下载完整宣传片</a><br><sub>48.5 秒　 ·　 1080p60　 ·　 无声</sub></p>

运河边立起第一栋房子，街区逐渐成形，河水和红瓦染上晨光。12.5 秒后，镜头贴水穿桥，掠过铜钟，最后升至城墙外，俯瞰整座城。

<sub>这部非官方致敬短片由 Blender Video Lab 辅助制作。片头用定制 Metal 渲染器呈现建城过程，飞行段由 Blender Cycles 渲染。体验包内含日心仪示例，不含城市工程和片头脚本。</sub>

用一台电脑就能开始。把镜头、运镜、材质和时长写进 JSON，Blender 为每个镜头生成独立的 `.blend`，FFmpeg 把帧序列剪成 MP4。想改一盏灯，可以打开镜头副本。渲染中断后，可以只补坏帧和缺帧。

**首次体验不需要独显、第二台电脑、付费模型或素材库。** 已有软件时，示例可以离线完成。AI 助手可以带你安装和检查环境，也可以在制作过程中调整分镜、核对画面。

## 用日心仪拍第一部短片

[两秒样片](https://github.com/zyz1994-9900/blender-video-lab/releases/download/v0.1.0/Orrery.mp4) · [查看分镜](examples/showcase/project.json) · [复现日心仪封面](docs/RD.md#复现封面)

下载上方的体验包，完整解压，打开 **`Start.html`**。在时间线上拖到第 21 帧，看看镜头怎样从发光的灯球切到整座仪器。页面内可复制本机启动命令或 AI 安装提示词。直接克隆源码时，页面显示日心仪静帧。

| 你在用 | 从解压目录启动 | 向导会做什么 |
| --- | --- | --- |
| Windows | 双击 **`Start.cmd`** | 检查 Python、Blender、FFmpeg，显示缺项与来源 |
| macOS | 终端运行 `sh Start.command` | 已安装的应用和 Homebrew 工具会优先复用 |
| Linux | 终端运行 `sh Start.command` | 检查本机工具，按需使用系统包或便携 Blender |

向导会先说明变更。选择安装后，可启用独立的 **Shot Desk** 面板、把硬件摘要保存在本机，再渲染两秒钟的示例。看到 `film.mp4` 和 `storyboard.html` 的路径，就可以直接打开看了。

> [!TIP]
> 有了 Python 3.9+、Blender 5.2+ 和带 `libx264` 的 FFmpeg、ffprobe，运行 `python3 -m bvl demo` 就能出片。Windows 可将 `python3` 换成 `py -3`。无需 pip。

## 让 AI 帮你准备工作室

用有终端权限的 AI 助手打开这个文件夹，复制下面这段话。仓库提供 [AGENTS.md](AGENTS.md) 和 [Claude Code 入口](CLAUDE.md)。

> 按 AGENTS.md 在这一台电脑上配置 Blender Video Lab。先列出缺少的软件、插件、下载来源和命令。等我确认后安装必要软件与 Shot Desk，把硬件摘要保存在本机。检查插件，渲染 demo 并复验。给我成片和分镜表路径。不连接其他机器，不调用付费模型，不上传素材。

工具会区分**发现设备**和**真正渲染成功**。没有合适的 GPU 时默认 CPU。有 GPU 时，可先用 `hardware` 查看 Cycles 后端，再指定设备做一次独立试渲。打开 [安装与设备指南](docs/setup.md) 查看便携安装、路径、权限与卸载。

<details>
<summary><strong>喜欢自己操作？展开命令行步骤</strong></summary>

```sh
python3 -m bvl setup --addon shot-desk
python3 -m bvl setup --addon shot-desk --apply
python3 -m bvl doctor
python3 -m bvl studio --check
python3 -m bvl demo
```

第一行只列计划，第二行才执行。想保留默认插件配置，可以省去 `--addon shot-desk` 和 `studio --check`。在 Windows x64 上可给两条 `setup` 命令都加 `--portable`，只在解压目录安装缺少的 Blender 与 FFmpeg。

把 `RUN` 换成返回的编号。第一条复验成片，第二条打开可编辑副本，第三条生成离线审片页。

```sh
python3 -m bvl verify RUN
python3 -m bvl studio --run RUN --shot orbit
python3 -m bvl review RUN --name first-review
```

</details>

## 随包的两套 AI Skill

| [黄铜 · 中性光](docs/media/materials/brass-neutral.jpg) | [磨损漆面 · 掠射光](docs/media/materials/paint-grazing.jpg) | [玻璃 · 中性光](docs/media/materials/glass-neutral.jpg) |
| :---: | :---: | :---: |
| ![黄铜](docs/media/materials/brass-neutral.jpg) | ![旧漆](docs/media/materials/paint-grazing.jpg) | ![玻璃](docs/media/materials/glass-neutral.jpg) |

**[Blender PBR Materials](docs/materials.md)**　用 18 种预设或已登记的贴图制作可编辑材质。打开体验包里的 `docs/materials.html`，可以拖动分界线比较两种布光，再复制对应的试渲命令。

**[Nano Code2Video](docs/nano-code2video.md)**　用分镜约束运镜、构图和时间。示例可以直接试算侧倾峰值，真正的飞行预演需要自己的场景和审图记录。

```sh
python3 -m bvl skills
python3 -m bvl material brass-test --preset brass --roughness 0.26
python3 -m bvl flight example --trace examples/flight/north.json
```

第一条核对随包资源和许可。第二条实际调用本机 Blender，输出到 `runs/materials/brass-test/`。第三条只计算航线。两套 Skill 随项目保存在 `.agents/skills/`。AI 助手未自动识别时，请它从 [AGENTS.md](AGENTS.md) 读取对应入口。

## 同一座日心仪，三次检查

| 白模　/　Model | 材质　/　Surface | 灯光　/　Light |
| :---: | :---: | :---: |
| [![检查底座、支撑和齿面的轮廓](docs/media/model.png)](docs/media/model.png) | [![检查矿石纹理和金属反射](docs/media/surface.png)](docs/media/surface.png) | [![检查灯球与冷色轮廓光](docs/media/light.png)](docs/media/light.png) |
| 底座有无被裁掉？ | 黄铜与珐琅能否分开？ | 最亮的表盘上还看得见刻度吗？ |

这三张图来自[同一份工程](examples/plate/project.json)的同一帧。点开看大图。把问题定位到具体阶段，调整后就能用原机位复查。

## 第一条自己的片子

```sh
python3 -m bvl init my-film
python3 -m bvl plan projects/my-film/project.json
python3 -m bvl build projects/my-film/project.json
```

`init` 会生成可编辑的分镜。试着把第二镜的 `camera` 改成 `detail`，或者用 [cinema](docs/camera.md) 设置从土星到太阳的拉焦。每次建场都会获得独立的运行编号。在 `runs/RUN/` 里看分镜和可重开的镜头工程。

| 制作阶段 | 这时应看什么 | 入口 |
| --- | --- | --- |
| 定构图 | 首帧、中帧、尾帧，主体有无出画 | `render RUN --proof --keyframes` · [构图审查](docs/scene-audit.md) |
| 看质感 | 同机位依次检查白模、材质和灯光 | `look RUN --render` · [逐关复核](docs/look.md) |
| 看运动 | 切点、接触、穿插、拉焦和节奏 | `preview RUN --name take1 --draft` · [动态预览](docs/preview.md) |
| 出片 | 续渲、复查画幅、时长、音轨和字幕 | `resume RUN` → `verify RUN` · [合成](docs/edit.md) |

表内命令均以 `python3 -m bvl` 开头。新项目默认开启美术检查，每关要看图并提交结果。需要创作者确认画面和动作时用 `init my-film --require-approval`。示例 `demo` 可以直接跑通。

## 挑一个起点

| 案例 | 适合先试 | 需要准备 |
| --- | --- | --- |
| [日心仪 · 轻量版](examples/debut/project.json) | 24 帧、2 秒、两个镜头 | 无 |
| [日心仪 · 放映版](examples/showcase/project.json) | 720p、24 fps、景深与环绕 | 无，渲染时间更长 |
| [一秒与一年](examples/clockwork/project.json) | 转轮与行星仪、硬切与软字幕 | 无 |
| [分工装配](docs/assembly.md) | 用两组零件验证接触和局部重建 | 无 |
| [产品与户外](examples/studio/README.md) | GLB、PBR、HDRI 和构图安全区 | 按素材表自行登记 |
| [实时试调](docs/live.md) | 通过 MCP 在副本调灯光和焦距 | 一份可信、已打包的工程 |

更多能力见[制作手册](docs/README.md)，包括独立参考审图、飞行预演、网格导入、版本比较和后期返工。可选的 [Mac → Windows 工作机](docs/windows-worker.md) 需单独配置和明确提交。

## 数据与验证

程序不会主动上传硬件档案。`hardware --save` 写入 `.local/hardware.json`，`hardware --clear` 清除这一份记录。`.local/`、`projects/`、`assets/` 和 `runs/` 均由 Git 忽略。若使用外部 AI 客户端，请留意其终端输出和文件访问设置。

```sh
python3 scripts/check.py
python3 scripts/check.py --blender
```

第二条包括 Blender 实际建场、补帧、插件、模型导入、离线审片相关检查和本地模拟的工作机收发。详见[验证范围](docs/RD.md#验证范围)。

**社区版 · 0.1.0**　[GPL-3.0-or-later](LICENSE) ·　[发行与第三方说明](NOTICE.md) · [安全边界](SECURITY.md)

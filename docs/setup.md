# 安装与设备指南

[首页](../README.md) · [English](../README.en.md) · [AI 工作说明](../AGENTS.md) · [技术设计](RD.md)

把解压后的**整个文件夹**放在可写的本机磁盘上，保留目录结构。Windows 建议使用较短路径，例如 `C:\BVL`。工作盘需要支持硬链接，例如 APFS、NTFS 或 ext4。渲染帧、资产和项目会占用这个磁盘。先用两秒示例估算实际开销。

## 第一次打开

| 系统 | 启动向导 | 仅检查，不安装 |
| --- | --- | --- |
| Windows | 双击 `Start.cmd` | 在 PowerShell 执行 `.\Start.cmd --plan` |
| macOS | 在项目目录执行 `sh Start.command`，也可双击受信任的脚本 | `sh Start.command --plan` |
| Linux | 在项目目录执行 `sh Start.command` | `sh Start.command --plan` |

向导分开询问插件、安装与记录、试渲、播放。按回车默认拒绝。遇到系统权限或安装条款，请亲自核对。用户密码只交给系统。公司设备如果限制安装，按其管理规则使用已批准的软件。遇到系统阻止运行的提示，先核对来源，避免关闭系统保护。

**已有工具可以直接使用。** Python 3.9+ 运行控制器，Blender 5.2+ 提供内置 Python、Cycles 和场景 API。FFmpeg 需带 `libx264`，同目录或 PATH 还要有 `ffprobe`。无需 pip 或项目虚拟环境。启动器找不到系统 Python 时，会在常见目录查找 Blender 5.x 自带的解释器。仍未找到时给出安装选项，也可先从 [Python 官网](https://www.python.org/downloads/) 安装。

## 交给 AI 完成

在可以执行终端命令的 AI 客户端中打开本目录，把下面的话发给它。只有网页聊天时，直接使用启动向导。终端操作结果是否发送给 AI 服务商取决于你的客户端设置。

> 读取本仓库 AGENTS.md，按单机流程检查 Python、Blender、FFmpeg 和可用 GPU。先展示缺项、下载来源和安装命令，确认后安装所需软件与 Shot Desk，把硬件摘要保存在本机。验证插件，渲染 demo 并复验，给我影片和分镜表路径。不要连接别的电脑、调用付费模型或上传素材。

## 命令行

以下命令中的 `python3` 在 Windows 换为 `py -3` 或已验证的 `python`。每条从仓库根目录执行。

```sh
python3 -m bvl setup --addon shot-desk
python3 -m bvl setup --addon shot-desk --apply
python3 -m bvl doctor
python3 -m bvl studio --check
python3 -m bvl demo
```

第一条只检查软件，显示 `commands`、`downloads`、`manual` 和 `issues`。`ready` 描述软件条件，插件要看 `studio --check`。第二条按重新检测的缺项执行，保存本机硬件摘要。服务商条款、管理员确认由你处理。系统包已安装而下一步失败时，保留已安装的软件并重新检查。不会擅自升级不兼容的 Blender。没有缺项且不需要插件或档案时，直接 `doctor` 和 `demo` 即可。

| 环境 | 软件从哪里来 | 可以改用 |
| --- | --- | --- |
| macOS Apple Silicon | [Homebrew Blender LTS](https://formulae.brew.sh/cask/blender@lts) 与 [FFmpeg](https://formulae.brew.sh/formula/ffmpeg) | 手动安装并指定下方路径 |
| Windows | [WinGet](https://learn.microsoft.com/windows/package-manager/winget/install) 精确匹配 `BlenderFoundation.Blender`、`Gyan.FFmpeg` | x64 可对两项使用 `--portable`，ARM64 提供 Blender 便携包 |
| Linux | [Blender Snap](https://snapcraft.io/blender) 使用 classic 权限。FFmpeg 用 apt 或 pacman | x64 支持便携 Blender。需自备 FFmpeg 和图形运行库 |

交互向导在 Windows 和 Linux 上会优先尝试能完整解决当前缺项的便携方案。命令行 `setup` 默认显示包管理器方案。如果系统缺少对应包管理器，会优先检查能否使用便携版，否则给出 [Blender](https://www.blender.org/download/) 或 [FFmpeg](https://ffmpeg.org/download.html) 的下载入口。Intel Mac 等无法运行目标版 Blender 的环境不承诺兼容。不要用其他平台的软件包替代。

### 便携安装

```sh
python3 -m bvl setup --portable --addon shot-desk
python3 -m bvl setup --portable --addon shot-desk --apply
```

`--portable` 仅为缺项下载已固定版本，禁止调用系统包管理器。已有合格版本会保留。受支持的便携版可与系统旧版 Blender 共存。显式指定的 `BLENDER_BIN` 始终优先，若指向旧版应先取消设置。不支持便携安装的缺项须先解决。Linux x64 需要 tar 和 xz。下载到本项目 `.local/tools/` 下的临时目录，对照 [Blender 5.2.6 官方清单](https://download.blender.org/release/Blender5.2/blender-5.2.6.sha256) 和 [Gyan FFmpeg 9.1 Windows 构建](https://github.com/GyanD/codexffmpeg/releases/tag/9.1) 的[固定摘要](../bvl/portable.py)，校验通过才解包。核对程序后一次改名，不改系统 PATH。首次下载较大，要为压缩包和解包后的程序留出空间。

### 已安装但没有识别

`BLENDER_BIN` 指向可执行文件，`BVL_FFMPEG_DIR` 指向同时包含两个 FFmpeg 工具的目录。路径优先于本项目便携包和系统查找。路径失效时修正或取消设置。以下路径均为示例。

```powershell
$env:BLENDER_BIN = 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe'
$env:BVL_FFMPEG_DIR = 'C:\Tools\ffmpeg\bin'
py -3 -m bvl doctor
```

```sh
export BLENDER_BIN="/opt/blender/blender"
export BVL_FFMPEG_DIR="/usr/local/bin"
python3 -m bvl doctor
```

macOS 的应用程序可执行文件通常是 `/Applications/Blender.app/Contents/MacOS/Blender`。如果是刚装的 WinGet 软件，重新打开终端再试。请只选择来源可信的程序。

## 项目 Skill 是否已就绪

使用 `python3 -m bvl skills` 检查当前目录的两套制作说明、配套脚本和原始许可。它只读本机文件。若缺少文件，请从官方项目 ZIP 完整解压，尤其不要遗漏隐藏目录 `.agents/`。新打开的项目会话可以按 `AGENTS.md` 的链接读取说明。自动识别和点名方式由当前 AI 客户端决定。不需要向全局技能目录写文件。

[运镜 Skill](nano-code2video.md) 和 [材质 Skill](materials.md) 随项目提供。`setup --addon` 管理的是下面三款 Blender 会话插件。使用材质或轨迹命令时无需先装它们。

## 隔离插件

| 参数 | 实际行为 | 适合 |
| --- | --- | --- |
| `--addon shot-desk` | 把本仓库[面板源码](../addons/bvl_shot_desk.py)按摘要复制进 `.local/addons/`，验证注册与三次跳帧 | 镜头复查 |
| `--addon node-wrangler` | 在独立会话启用 Blender 内置的 Node Wrangler | 节点与材质 |
| `--addon rigify` | 在独立会话启用 Blender 内置的 Rigify | 骨骼工具 |

```sh
python3 -m bvl setup --addon shot-desk --addon node-wrangler --addon rigify --apply
python3 -m bvl studio --check
python3 -m bvl studio --run RUN --shot orbit
```

将 `RUN` 换成 `demo` 返回的编号。最后一条会打开可编辑副本，位于 `runs/studio/`。在 3D 视图按 **N → BVL → Shot Desk**，用 First / Mid / Last 定位。单独运行 `studio` 打开空白会话。临时 Blender 配置在窗口关闭后结束，记得把自己的文件另存到持久目录。插件只影响此入口，普通 Blender 启动和后台批量渲染不加载该配置。

传入一个或多个 `--addon` 会替换完整选择。没有传则保留已有配置。验证失败时上一个选择保持可用。`python3 -m bvl studio --reset` 取消选择，缓存副本留在 `.local/addons/`。没有未知 ZIP、远程脚本或第三方插件自动安装入口。

## 硬件与渲染

```sh
python3 -m bvl hardware
python3 -m bvl hardware --save
python3 -m bvl hardware --clear
```

三条命令依次为实时查看、更新、删除本地摘要。`.local/hardware.json` 包含采集时间、系统版本、架构、CPU 型号、逻辑线程数、物理内存、工作盘可用空间、可获取的显卡名称、Cycles 后端与建议设备。只保存最新一份。程序不记录登录名、机器名、硬件序列号、设备 ID、网络地址或凭据。无遥测。若把整个工作目录交给云盘同步，Git 忽略规则无法阻止同步。

用 `hardware` 实时探测。`probe=unavailable` 表示未完成枚举，显卡型号不证明 Blender 支持加速。`recommended_device` 为按后端排列的候选，不含性能实测。缺数据时默认 CPU。使用本机明确可用的 `METAL`、`OPTIX`、`CUDA`、`HIP` 或 `ONEAPI` 做另一轮 `demo --device DEVICE`。先用试帧确认真实渲染。正式运行固定设备，`resume RUN` 会沿用原本地设备。设备丢失时保留原运行，另建一轮 CPU 版本。

## 解决问题与撤销

- **已生成工程但任务中断**　用 `list` 找到编号，执行 `status RUN` 和 `resume RUN`。若镜头受美术或创作审批约束，请先完成[相应检查](look.md)。
- **安装失败或校验不符**　停止安装，核对来源和空间。不要跳过摘要。便携包可关闭 Blender 后移走 `.local/tools/` 下对应的版本目录。系统安装的软件由原包管理器或系统卸载，先核对其他项目是否仍需要它。
- **找不到影片**　正常输出为 `runs/RUN/film.mp4`。先看 `quality.json`，再执行 `verify RUN`。不要用空文件补齐，也不要手改摘要。
- **迁移到另一台电脑**　重新下载发行版，按需迁移你自己的 `projects/`、`assets/` 与完整 `runs/`。不要复制 `.local/`。重跑本机检查。只想使用另一台机器算图时再看[双机指南](windows-worker.md)。

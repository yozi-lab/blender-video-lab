# 可选的双机执行器

Mac 控制前台任务，SMB 负责工程和结果，SSH 只负责启动 Windows 私有目录里的执行器。每次指定一个批次，程序按镜头顺序处理完就退出。Windows 不需要 FFmpeg，也不需要安装常驻服务。仅用于自己的可信工程。

## 日常使用

Mac 和 Windows 安装同一补丁版 Blender。首次使用先按下节准备好独立执行器和本机配置。确认访达挂载了指定共享，将下方路径换为实际卷根目录。

~~~bash
python3 -m bvl build examples/clockwork/project.json
# 把下面的编号替换为上一条输出的 run
RUN='替换为运行编号'
python3 -m bvl render "$RUN" --proof
python3 -m bvl dispatch "$RUN" --share /Volumes/RenderQueue
~~~

可在另一个终端执行 `python3 -m bvl status RUN --share /Volumes/RenderQueue`。local 为 Mac 状态，worker 为 Windows 的最后回执。首次接收完成前可能显示 no_receipt。渲染时 index 和 count 是当前镜头序号和总数，done 和 total 是本镜完成帧和总帧数。每批最多 12 帧。更新时间过旧时先核对工作进程。dispatch 保持前台 SSH 会话，运行期间保持两台机器在线。

## 首次配置

1. 使用用户自己指定的专用 SMB 卷。在 Windows 上创建只供当前账户读写的专用目录，在 macOS 上通过访达连接并认证，勿开放到公网。Mac 需要向 inbox 写入和改名，从 outbox 读取。Windows 使用本机路径访问共享和独立工作区。限制访问范围，保留身份校验，不共享工具、工作区或整块盘。
2. Mac 在仓库根目录执行 `python3 -m bvl bundle`。输出 runs/tools 下的独立 Python 压缩包和完整 SHA-256。通过可信通道把它复制到 Windows 私有目录，使用新文件名，不在共享中存放执行器。用 PowerShell 的 `Get-FileHash -Algorithm SHA256` 对照 Mac 的摘要。升级执行器时新旧包并存，便于切回。
3. Windows 可以使用 Blender 自带的 Python。先运行下面的帮助命令，验证包和解释器。以下文件路径仅作示例。
4. 若已配置专用 SSH 别名并核实主机密钥，使用仓库根目录下已忽略的 `.local/windows.json` 配置本机。没有 SSH 时走下一节的手动流程。凭据保留在系统或 SSH 配置中。

~~~powershell
$py = 'D:/Applications/Blender-5.2/5.2/python/bin/python.exe'
$tool = 'D:/LocalTools/worker.pyz'
& $py -I $tool --help
~~~

~~~json
{
  "host": "my-render-node",
  "device": "CPU",
  "python": "D:/Applications/Blender-5.2/5.2/python/bin/python.exe",
  "worker": "D:/LocalTools/worker.pyz",
  "blender": "D:/Applications/Blender-5.2/blender.exe",
  "share": "D:/RenderQueue",
  "work": "D:/RenderScratch/queue"
}
~~~

device 可省略，默认 CPU，按工作机实际能力填写。host 取自本机可信的 SSH 别名。路径使用带盘符的正斜杠绝对路径，限英文、数字、空格和 ._-。SSH 采用 Windows 的 cmd 命令行参数规则。执行程序、解释器、共享和队列位置由本机配置决定，不能来自项目或传入的任务清单。为一张 GPU 固定使用同一工作目录，操作系统文件锁阻止同时处理两个批次。

## 不用 SSH 的分步运行

1. Mac 执行 `python3 -m bvl submit RUN --share /Volumes/RenderQueue`。只在提交成功后使用控制台输出的运行编号和完整摘要。通过可信通道交给 Windows，不从共享里的清单反算期望摘要。
2. 在 Windows 的 PowerShell 中使用上节的 py 和 tool，替换编号和摘要后执行下面的命令。设备默认 CPU。按工作机实际能力追加 `--device OPTIX`、`--device CUDA`、`--device HIP` 或 `--device ONEAPI`。
3. Windows 报 done 后，Mac 执行 `python3 -m bvl collect RUN --share /Volumes/RenderQueue`，检查并回收帧，按项目合成影片。

~~~powershell
& $py -I $tool RUN --sha256 SHA256 --share D:/RenderQueue --work D:/RenderScratch/queue --blender D:/Applications/Blender-5.2/blender.exe
if ($LASTEXITCODE -ne 0) { throw 'Worker failed' }
~~~

## 中断、重试和停用

- 传输中断时保留 .part，重试同一个 submit 或 dispatch。未发布的目录不会被取件。选定批次的所有工程先复制到本地，逐一与清单核对，之后才开始渲染。
- SSH 断线时先查 status，再检查 Windows 上是否仍有 Blender 进程。若已完成只需 collect。若中断，确认旧进程结束后重跑同一批次。执行器检查渲染记录、PNG 数据和尺寸，跳过有效帧，补渲损坏或缺失的帧。
- 如已发布内容和本机不同，拒绝覆盖。保留旧目录，先核实分歧，必要时用 build 新建运行。Windows 详细日志在工作区下的运行编号和镜头编号目录。错误回执只上报类型。
- 任务结束后无后台进程。停用时停止提交，等待前台命令结束，正常断开共享。可保留本地配置与包用于恢复。此流程不需要调整全局 Blender 偏好、Windows 启动项或网络策略。

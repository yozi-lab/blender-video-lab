# 在独立 Blender 副本上实时试调

`bvl.live` 是本地 [MCP stdio](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) 服务。每次会话固定一个可信、已打包的 .blend 和一个帧号。默认只读。首次有效工具调用时，控制器复制并核对文件，在私有临时目录启动一个独立的后台 Blender。后续工具共用同一进程，无需反复加载工程。会话结束时关闭子进程并移除副本。

## 先从仓库根目录检查

~~~bash
python3 -m bvl live --blend my-shot.blend --frame 49
python3 -m bvl live --blend my-shot.blend --frame 49 --smoke --edit
~~~

第一条输出场景摘要。第二条先选可编辑的透视相机焦距，遇到正交相机、共享数据或动画时，改用一盏可编辑的非零功率灯。分别试改后撤销、再试改后完整恢复，最后做 CPU 预览。结果只在实际验证后返回 tested_camera 或 tested_light 名称。跳过相机会写明 skipped_camera。两者均不可改时另有 skipped_light，undo 和 restore 均为 false，只检查预览。两条均校验原文件摘要。需要本机 Blender 和 Python 3.9+，可设置 BLENDER_BIN。按项目的独立打包规则检查文本块、外部链接、驱动及缓存，拒绝不可独立打开的工程。只选用自己信任的本地文件。

## 接入 MCP 客户端

在客户端为这个仓库指定工作目录，命令填写 `python3`，参数独立填写。将下例的路径和帧号替换成当前实际试制的副本来源。若客户端不支持指定工作目录，可用本机脚本先切换到仓库根目录，再调用下面的命令。

~~~bash
python3 -m bvl.live --blend /absolute/path/to/my-shot.blend --frame 49 --edit
~~~

使用 `bvl.live` 入口才会持续处理 [MCP 生命周期](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle) 和 [工具调用](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)。采用换行分隔的 JSON-RPC 2.0，支持 initialize、notifications/initialized、ping、tools/list 和 tools/call。初始化声明支持 2025-11-25、2025-06-18、2025-03-26 和 2024-11-05。每次处理一个调用。标准输出只传协议数据。服务不监听网络端口，也不接管已打开的桌面工程。

| 工具 | 示例参数 | 操作 |
| --- | --- | --- |
| scene_info | `{}` | 返回帧号、相机、焦距、灯光和对象概况。最多列出 128 盏灯和前 64 个对象，优先保留可试调灯光 |
| camera_preview | `{}` | 从当前相机用 Cycles CPU 试渲，最长边 640 像素、4 采样，返回 PNG。关闭合成、序列编辑和运动模糊 |
| set_camera | `{"factor":1.1}` | 调整当前透视相机焦距，允许 0.75 至 1.25 倍 |
| set_light | `{"light":"Key","factor":0.8}` | 调整指定名称的灯光功率，允许 0 至 3 倍 |
| undo | `{}` | 撤销最近一次调整 |
| restore | `{}` | 恢复本次会话全部焦距和灯光调整 |

后四项需在启动参数中明确加 `--edit`。倍数取原工程数值为基准，连续设置不累乘。最多保留 64 步，先撤销再继续。正交相机不可调焦。相机、灯光共享数据，或其对象、数据带动画时不可改。实际编辑时先读场景、试渲基线，再只改一个量并重拍。原工程和用户客户端配置都不会写入。需要采用结果时，在建场脚本或新版本中复现同样参数，走[美术复查](look.md)。

客户端结束会话时关闭 stdin。单个工具等待 Blender 结果最多 180 秒，超时将关闭本次子进程。客户端自己的超时应覆盖加载、试渲与本机文件复制时间。进程只接受启动时确定的工程，工具不提供任意代码、保存、文件路径、远端提交或发布入口。

## 验证

~~~bash
python3 -m unittest discover -s tests -p test_live.py -v
python3 -m unittest discover -s tests -p integration_live.py -v
~~~

第一组测试不用 Blender。第二组用本机 Blender 新建小场景，驱动实际 stdio 程序，核对相机预览、调整、撤销、灯光恢复及原文件摘要。客户端图形界面需要另行验证。

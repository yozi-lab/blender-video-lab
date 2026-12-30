# 单图生成三维网格

`python3 -m bvl meshgen` 把一张已选定的单主体参考图交给**本机**的 ComfyUI Hunyuan3D 2.0 单图工作流，回收 GLB 并生成可编辑的独立 Blender 工程。也能离线接收现成 GLB。结果适合作为单个零件或角色的初始几何。真实尺寸、拓扑质量、背面、材质、骨骼和动作仍需分别处理。不会修改原工程或发起生产渲染。

## 离线准备与本机生成

需要 Python 3.9+、FFmpeg。生成时使用本机已运行的 ComfyUI，监听 `127.0.0.1:8188`。使用原生节点和 `models/checkpoints/hunyuan3d-dit-v2_fp16.safetensors`，路径与[官方单图模板](https://github.com/Comfy-Org/workflow_templates/blob/main/templates/3d_hunyuan3d_image_to_model.json)一致。模型用途见 [Hunyuan3D 文档](https://docs.comfy.org/tutorials/3d/hunyuan3D-2)。此流程只生成形状。程序不安装组件、启动服务、下载权重、接受任意工作流或使用收费接口。

~~~bash
python3 -m bvl meshgen prop-v1 --reference /path/to/reference.png
python3 -m bvl meshgen prop-v1
python3 -m bvl meshgen prop-v1 --submit
python3 -m bvl meshgen prop-v1 --collect --wait 120
python3 -m bvl meshgen prop-v1 --build
~~~

- 第一条命令仅在本地准备。PNG 使用 8 位 RGB 或 RGBA，最长边 4096 像素，最大 24 MiB。优先简单背景，主体居中并留边，视觉编码使用中心裁切。运行目录为 `runs/meshgen/prop-v1/`，含参考副本、固定工作流和状态。快照保留原图字节及其元数据。请用可交给本机服务处理的图片。
- 不带动作时只做本地摘要复查。明确选择 `--submit` 后才上传副本并回读相同字节，随后调用一次本机队列。只用[本机路由](https://docs.comfy.org/development/comfyui-server/comms_routes)，不跟随重定向或环境代理。本机服务自身的插件和权限需要可信。
- `queued` 表示已取得任务 ID。用 `--collect` 检查一次，或加 `--wait` 在 0 至 3600 秒内轮询。单次 HTTP 请求还受独立的 30 秒超时约束。返回 queued 可继续 collect。仅接收本次 SaveGLB 节点历史中的唯一同前缀 GLB，状态变为 downloaded 后执行 build。
- 若提交后无法确认回执，保留 unconfirmed，禁止自动重发。用本机队列中的同名输出前缀核对进度。已有输出可另取名字使用下方离线命令。准备或生成会在 ComfyUI 自身 input、output 目录留下文件，不自动替换或删除。
- 生成失败先查本机历史、节点和权重。修正后使用新任务名。工作流、参考、输出或已保存工程发生变更会阻止沿用原记录。

## 现成网格与 Blender 验证

~~~bash
python3 -m bvl meshgen lamp-v1 --import-glb /path/to/lamp.glb
python3 -m bvl meshgen lamp-v1 --build
python3 -m bvl meshgen lamp-v1
python3 -m unittest discover -s tests -p test_meshgen.py -v
~~~

只接收可信的 GLB 2.0，最大 128 MiB，JSON 区块最多 4 MiB，单内嵌二进制缓冲区，贴图需要内嵌 bufferView。含 URI、超界缓冲区或空几何会被拒绝。结构校验不能保证不可信模型可安全打开。导入使用 Blender 的 glTF 导入器。程序关闭自动脚本、打包依赖、检查网格、移除导入临时副本并在另一进程中重开核对。保留下载或导入的 `model.glb`。built 对应 `asset/model.blend` 和 `asset/inspection.json`。请另存副本再编辑。加入镜头后按[美术自检](look.md)验收。

离线测试使用自建四面体和模拟 HTTP 返回，覆盖重复提交、异常回执、任务串用、外链、文件摘要、二次重开和状态复查。模型推理成功须另有真实 ComfyUI 任务及其产物。

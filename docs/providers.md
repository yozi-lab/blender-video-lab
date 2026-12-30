# 外部视频模型接口

适配器处理**已有视频参考生成**。以一段经审核的无声 MP4 加可选外观图为输入。候选仅用于画面，保留原有配音和剪辑时间线。2026-12-24 按公开文档核对参数，以模拟 HTTP 响应测试请求和查询。未连接真实服务、上传文件、扣费或生成视频。

| 标识 | 官方模型 ID | 可选输出 | 输出整秒 | 参考图上限 |
| --- | --- | --- | --- | --- |
| `seedance-2.5` | `doubao-seedance-2-5-260628` | 480p、720p、1080p、4k | 4～30 | 30 |
| `seedance-2.5-flash` | `doubao-seedance-2-5-flash-261115` | 480p、720p | 4～30 | 10 |
| `seedance-2.6` | `doubao-seedance-2-6-261215` | 720p、1080p、4k | 4～30 | 30 |
| `seedance-2.6-flash` | `doubao-seedance-2-6-flash-261215` | 480p、720p、1080p | 4～30 | 10 |
| `happywan` | `happywan` | 480P、720P、1080P | 2～45 | 50 |

- [方舟模型列表与素材约束](https://docs.volcengine.com/docs/ark/seedance-2-5-and-2-6?lang=zh&redirect=1)和[创建任务](https://www.volcengine.com/docs/82379/1520757)规定视频使用 URL 或素材 ID，图片与视频的 Base64 支持不同。视频输入 2～30 秒、24～60 fps、每边 300～6000 像素、宽高比 0.4～2.5，总像素 407696～8847360。适配器显式指定 `omni_reference_task_type=reference` 和 `generate_audio=false`。1080p 和 4K 为 10 位 HEVC，需在目标浏览器另验回放。
- [百炼 HappyWan 参考接口](https://help.aliyun.com/zh/model-studio/happywan-video-generation-api-reference)规定视频使用公网或 OSS 临时地址，单视频 2～45 秒、24～60 fps、每边 240～4096 像素，最长边不超过短边八倍。使用标准版、北京工作空间专属域名、`reference_task_type=reference` 和 `audio=false`。两家都不超过 200 MB，适配器按十进制字节保守检查。
- 共同支持固定比例 16:9、4:3、1:1、3:4、9:16、21:9。计划以 24 fps 核对候选规格，仍需对返回文件解码验收。`adaptive` 不能保证与原片一致，适配器返回未知宽高。要求精确尺寸的流程会阻止它提交。1920×960 的 2:1 湖景不能直接当作 1920×1080，16 fps 的转轮也不满足参考帧率。不要自动裁切、插帧或替换画幅。

## 地址与授权

1. 本机 `providers.plan` 只输出含占位符的参数。计划中的 `manual=true` 表示需要自行准备已获准的 HTTPS 地址，`can_submit=true` 仅说明有请求适配器。即使已准备本地文件，也不能据此推定允许托管或外发。
2. 控制端通过 `BVL_REFERENCE_URL`、`BVL_IMAGE_URLS`（按图像顺序排列的 JSON 字符串数组）接收地址。只使用已经批准、限定版本的媒体。核对远端文件与本地输入相同，含签名的 URL 和密钥不要写进计划、提示词或库。程序只校验域名语法和地址摘要，不读取远程参考文件；同一地址下的内容变化仍须人工防范。适配器不代办托管。
3. 正式提交或查询才需要 `ARK_API_KEY`，或 `DASHSCOPE_API_KEY` 与 `DASHSCOPE_WORKSPACE_ID`。只使用北京官方端点。确认用户对素材、模型和费用的当次授权后，才可由控制端发起。价格以当次官方报价及最终账单为准，不由适配器推定。
4. 每次提交或查询只发一个请求，不追随重定向。提交结果不确定时先查服务端，不自动重发。[方舟查询文档](https://www.volcengine.com/docs/82379/1521309)和[百炼查询文档](https://help.aliyun.com/zh/model-studio/happywan-video-generation-api-reference)分别使用任务 ID 取结果。返回的媒体链接有时效，只供获准的回收过程使用。适配器不下载结果，禁止把临时链接和原始 HTTP 响应记入日志、审批、对照页或 Git。

离线验证用 `python3 -B -m unittest discover -s tests -p test_providers.py -v`。密钥及网络调用均由测试夹具替代。

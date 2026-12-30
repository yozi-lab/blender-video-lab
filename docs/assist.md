# 可选的模型辅助与同帧采用

只在三维直出存在明确缺陷时考虑候选。逐项记录解决目标、必须保留的动作、参考权利和费用。先核对形状、运动方向、接触、遮挡、机位、节奏与可修改性，再比较纹理。没有可复核的改进就保留三维版。

## 只回看旧片

从仓库根目录执行。需要 Python 3.9+、FFmpeg、ffprobe 以及完整原片、正式帧和验收记录。以下操作不调用模型、上传、渲染、编码或写正式决定。

~~~bash
python3 -m bvl list
python3 -m bvl assist demo RUN1 RUN2 --name control
python3 -m bvl assist demo-check control
python3 -m bvl assist ledger
~~~

打开 `runs/comparisons/control/index.html`，使用切点、拖动条及左右方向键。每部片的两侧都读取同一文件。交叉使用另一部原片与缩短预期区间一帧分别演练两类错误。检查结果保存在 `comparison.json`。演练不会创建候选，不能进入剪辑。保留相对目录结构。


## 准备一份计划

一次尝试限定在一个镜头内。首尾帧从 1 开始，含两端。程序折算全片区间。以下是供已有外部候选使用的字段示例。运行前用真实、已核对的资料替换说明。外部候选需能独立确认授权、制作参数与来源。

~~~json
{
  "model": "manual",
  "shot": "orbit",
  "first": 1,
  "last": 28,
  "problem": "远端白色行星轮廓不清楚",
  "keep": ["行星数、运动方向与轨道不变", "保留前景遮挡和完整 28 帧"],
  "prompt": "填写实际使用的提示词或处理参数",
  "origin": "填写来源、模型版本、任务编号和对应参考版本",
  "rights": "填写许可依据和允许用途",
  "estimate_fen": 0,
  "limit_fen": 0
}
~~~

~~~bash
python3 -m bvl assist prepare RUN --name take-a --plan plan.json
python3 -m bvl assist status take-a
~~~

`prepare` 仅写入独立目录 `runs/assist/take-a/`，不支持覆盖。检查 `attempt.json` 中的方案、源版本、提示词、输入摘要、请求体、模型和费用。状态命令返回当前 token，每次操作后更新。摘要和锁用来识别意外变化与并发操作，不能代替身份认证。仅在受信任的本机工作区使用，说明中禁止放入密钥和签名地址。

| 方式 | 方案差异与条件 |
| --- | --- |
| 手工导入 | `manual` 只接收已经准备好的本机 MP4，不带 `reference` 和 `images`，不能发送。直接走接收检查。 |
| [云端视频参考](providers.md) | 设置受支持的模型标识、无声无字幕的 `reference`、`resolution` 和 `ratio`，可附 `images` 数组。需单镜整秒、同输出尺寸和帧率。估价按单次人民币分填正整数。素材须已获准托管，在准备方案前设置环境中的地址，核对云端与本地版本。若缺少地址可检查计划，但不能发送。 |
| [本机深度控制](local-video.md) | 模型填 `wan-vace-1.3b`，`reference` 是 16 fps 深度片，两项服务费用填零。可选 `steps`、`seed` 和 `endpoint`。默认 `strict`。24 fps 方案含插值和重采样，应检查运动伪影。只访问本机 127.0.0.1 的 8188 端口。 |

素材路径相对于计划所在目录，禁止上跳、链接和特殊文件。先复制，再核对副本。若使用本项目的[灰模或深度参考](guides.md)，可将计划放在 `runs/guides/` 下并指向 `版本名/reference.mp4`，程序同步核对旁边的 `guide.json` 与原工程、批次、帧范围和采样位置。独立提供的参考需要人工核实内容及权利。

**制作参考需要另行获准，会运行 Blender 和编码器。** 入口为 `assist guide RUN --name NAME --shot SHOT --first F --last L --kind clay|depth --confirm`。深度输入多一个右端点时，`--hold-boundary` 仅表示最后一次采样保持末帧姿态。输出端另需明确选择 `"endpoint": "drop_boundary"` 才可在生成流程中舍弃这个端点。接收时从不自动修正成片帧数。

## 仅在获准后发送

下表命令省略 `python3 -m bvl assist` 前缀。每个 NAME 只对应一次尝试。真实模型调用前必须得到用户对指定素材、模型、去向和本次费用的同意。

| 操作 | 行为 |
| --- | --- |
| `authorize NAME --scope cloud --limit-fen N --confirm-urls --token T` | 核对方案完整摘要、外发清单和额度，确认云端文件版本。批准本机任务则用 `--scope local --limit-fen 0`，省略地址确认。只记录批准。 |
| `cancel NAME --token T` | 仅撤销未提交的计划或授权。 |
| `send NAME --token T --confirm` | **实际提交**。使用批准后新 token。云端得到提示词和预先备好的素材地址，本机工作流接收深度副本。失败或超时绝不自动重发。 |
| `reconcile NAME --token T --job-id ID --note 说明` | 提交结果未知时，先向服务方核实，再回填一次实际任务号。不会重新排队。 |
| `poll NAME` | 只查询一次任务，保留状态和允许记录的数值用量。不下载结果，不在清单和日志中保留临时下载地址。 |
| `settle NAME --token T --actual-fen N --work-minutes M --note 说明` | 在人工对账后关闭失败、提交结果未知或已成功但放弃接收的任务。关闭后不能接收。源片改变后仍可查询或对账。 |

额度在本机限制估价和采用，**无法阻止服务商实际超扣**。先核对报价和服务端限额，按最终账单记账。不要把未知费用记为零。`ledger` 统计已知费用、未结算次数、退回或放弃次数、已录入的工时和有效候选秒数。秒数按已接受且仍有效的尝试相加，重叠备选也分别计入，不能当作成片长度。

## 接收、退回和入剪

1. 手工核实任务与本地下载文件的对应关系。用 `receive NAME --file FILE.mp4 --actual-fen N --work-minutes M --job-id ID` 接收。手工导入省略任务号，工时可省略。程序校验任务编号，不向服务商验证下载字节。文件以本地冻结副本和摘要为准。
2. 打开尝试目录里的 `index.html`，逐项查看[验收规则](candidate.md)和同帧对照。规格不符、同画面、超预算均不可采用。对无法读取的文件先核实回收过程，决定放弃时另行结算。技术通过仍须审片，检查缺失的色彩标签、原声和字幕的位置、接缝及动作。
3. 退回用 `decide NAME --token T --decision reject --note 理由`。人工确认保留项与质量改进且获得采用决定后，用 `--decision accept --confirm-quality` 并填写复核说明。允许之后退回，历史保留。
4. 在[后期计划](post.md)对应项目下增加 `"replacements": ["take-a"]`，新建后期版本。每处引用必须完整包含候选区间，禁止重叠。仅采用画面，声音与字幕来自后期版本。复核原工程的动作报告时要另看候选画面。设置空数组恢复原画。
5. 候选采用、后期版本批准和实际交付是独立决定。导出前和最终发布时都会对比来源和决定。导出只在独立临时目录解码选中的候选帧，不写入旧片、工程、原帧或 Windows 批次。已交付的历史文件不会被追溯修改。

离线测试可用 `python3 -B -m unittest discover -s tests -p test_assist.py -v`。连接、任务、收费、候选采用和解码写出使用模拟数据。实际运行模型前仍需检查环境、服务权限和成本。

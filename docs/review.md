# 离线审片与独立复核

本页说明怎样回看已有 MP4 和关键帧。若要从 PNG 序列生成可播放的预览、演练退回或签发正式审批，见[动态预览与审批](preview.md)。

审片页直接引用当前机器上已有的 MP4 和 PNG。只在 `runs/reviews/新名称/` 写入 `index.html` 与 `review.json`，不改原有分镜、状态、工程、帧或成片。双击 HTML 即可播放，保持其与原运行目录的相对位置。页面不启动服务，不上传媒体。只分发 HTML 无法带走画面。

## 使用步骤

1. 在独立项目根目录执行 `python3 -m bvl list`。选定一至多个有完整工程和批次清单的运行编号。下文的 RUN 要替换成实际编号。
2. 执行 `python3 -m bvl review RUN --name pass1`。用浏览器打开输出的 page。多个版本可一起传入，沿用同一审片名称会被拒绝。
3. 点击分镜图定位原片。按左右键或逐帧按钮检查前后画面。点两张图下方的“对比”可以并排放大，切换影片时保留选择。点击原图查看未经 MP4 编码的 PNG。
4. 有独立评语时点标题循环播放该段，再次点标题退出循环并暂停。切点对照也可回放。全片与镜内帧均从 1 开始，第一帧起点为 0 秒。软字幕按已核对的项目文字和时间显示，原播放器的排版可能不同。
5. 交接或复用评语前运行 `python3 -m bvl review-check pass1`。页面显示的是生成时的检查结果，打开 HTML 不会自行执行校验。媒体变化需重新评审，另存新名称。

## 事件与评语

事件计划示例。键 RUN 为完整运行编号，shot 为真实镜头 ID，frame 为镜内帧号。默认首、中、尾帧和事件按编号去重；同帧可有多个标签。

~~~json
{"RUN":{"events":[{"shot":"inlet","frame":103,"label":"飞雁过山口"}]}}
~~~

~~~bash
python3 -m bvl review RUN --plan events.json --inspect
python3 -m bvl review RUN --plan events.json --name first-look
~~~

`--inspect` 仅在终端返回每部片的 evidence，供独立审片时记录。让审片人先看项目意图和原片，提供能定位的意见，写清所看片段、没核验的范围和复验建议。复制对应影片的 evidence 到以下格式。start 与 end 使用**全片帧号，含首尾**，能跨镜头。已填评语不等于用户已批准制作或交付。

~~~json
{"RUN":{"evidence":"替换成对应影片的完整摘要","scope":"已看第 18 至 24 帧，未听音轨","findings":[{"title":"检查转轴方向","start":18,"end":24,"text":"对照切点两侧的旋转方向与速度。"}]}}
~~~

~~~bash
python3 -m bvl review RUN --plan events.json --notes notes.json --name second-look
python3 -m bvl review-check second-look
~~~

- 同一份事件计划必须在检查和提交评语时都传入。报告中保存了 plan、每部影片的 notes 及其证据，可据此重建独立输入。省略计划或评语时只显示现有内容。
- 只读入口核对快照、每镜工程、规格、正式帧记录和原片。若有原片，会用 FFmpeg 及 ffprobe 验证摘要、解码、字幕和音轨。远端帧另查回传摘要。本地历史帧缺乏原始逐帧摘要，本次建立的指纹只能检测之后的变化。
- 依次选用有效正式帧、匹配的试帧和缺帧提示。正式帧计数不含试帧。若无原片，可回看关键帧，但不声称检查过运动与声音。相同路径的帧被替换、事件变化或工程不匹配时，旧评语不能套用。
- 归档项目可有本机特有的场景名。回看按项目数据、镜头规格与批次清单核实，不导入历史脚本，不开放模板白名单。正在渲染时证据可能变化，在稳定后重新核验。
- 技术验收报告仍是原来的 `quality.json`。此功能不自动批准、退回或拦截正式任务。低清预览编码和新视频生成不在回看命令内。

## 标准项目的扩展试帧

原有 `render RUN --proof` 仍只选较早中帧。以下是**确有试渲授权时**才使用的额外能力。渲染命令会启动 Blender，更新对应运行的试帧和状态；board 只重建该运行自己的分镜表。回看旧片用上面的 review。

~~~bash
python3 -m bvl render RUN --proof --keyframes --event tick:5 --event orbit:23
python3 -m bvl board RUN --keyframes --event tick:5 --event orbit:23
~~~

`--keyframes` 选择首、较早中、尾。`--event` 可重复。`--shot` 限制渲染范围时，事件只能指定该镜。非法镜头和越界编号在开始渲染前拒绝。试帧只写入试拍区域，不选择正式渲染设备，不混入最终序列。

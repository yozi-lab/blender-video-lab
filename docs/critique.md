# 从参考图到独立审图

适合已有明确参考的镜头。用现有 Python 和 FFmpeg，在本地读取 PNG。制作 Agent 选定参考、部位和容差，再由另一个上下文独立看图。测量程序只找局部明暗边界，无法判断物体身份或给写实程度打分。CLI 不调用外部模型，不运行审图者提供的代码。

## 建模前记录参考

每个阶段用一个新名称。以下为 `brief.json` 样例，路径相对于清单。坐标从左上角算起，x 向右，y 向下。每个点的 `ref` 和 `sample` 是参考、实渲的搜索框，格式为左、上、右、下占整图的比例。选一段不会被前景挡住的轮廓，两边留出余量，避免同时框到两条类似的边。

~~~json
{
  "title": "山线试拍",
  "builder": "builder-1",
  "stage": "model",
  "shots": {
    "approach": {
      "name": "入洞",
      "shot": "scene",
      "frame": 49,
      "goal": "旧石拱右侧留有山体，列车两处连接可辨",
      "reference": "reference/01-approach.png",
      "anchors": [
        {"id":"portal","axis":"y","edge":"fall","ref":[0.79,0.15,0.82,0.24],
         "sample":[0.74,0.16,0.79,0.35],"tolerance":0.03}
      ]
    }
  }
}
~~~

`stage` 取 model、surface、light。按目标选择稳定边缘，光照不同可能使边缘反转。沿 axis 从暗到亮用 rise，从亮到暗用 fall，两者都允许用 either。示例 0.03 是画面高度的 3%，只适用于这个目标。参考与试帧需要相同宽高比及一致的裁切方式。画面取景变化时记录原因和实际操作，成片相机锁定后不要靠切换机位掩盖结构问题。

~~~bash
python3 -m bvl critique alpine-model --analyze brief.json
python3 -m bvl critique alpine-model --plan frames.json
~~~

第一条在 `runs/critiques/alpine-model/reference.json` 保存目标、参考摘要和实测比例。第二条的 `frames.json` 在同样内容的每个镜头项里加上 `"source":"v1.blend"`、`"render":"trial/f049.png"`。已有试帧也能直接用第二条建立基线。参考没有明确边缘时先更换特征。已登记后不可更换目标、放宽容差或挪搜索框。

## 独立评审与返修

1. 只把命令返回的 `packet` 目录交给未参与本次建模、未读旧评语和制作过程的新审图 Agent。使用独立上下文。告知其只读 brief 和逐对打开其中的参考与实渲，逐帧写出观察、最重要的问题和可以复查的修法。优先写明具体位置占画宽或画高多少。程序只核对身份标记、证据和提交格式，上下文是否真正独立由调用方保证。
2. 按模板把 `card.json` 另存到包外。保留 evidence，将 reviewer 设为实际审图者标识，不能复用制作人或前轮审图者。每镜 observation 至少 8 个非空字符，issues 最多五条，没问题填空数组。每条用 `{"region":"石门","problem":"门顶被车顶挡住","fix":"保留轨距，先核机位与门顶净空","severity":"major"}`。严重程度可为 blocker、major、minor。独立审图完成后，可把评语中明确给出的实渲位置按点名写进同一镜头的 `"observed":{"portal":0.20}`。目测只能把矛盾测量退回待核，不能覆盖原数值改判通过。
3. 提交独立评语。命令自动汇合超差、无法确认的点和目视缺陷。检测信号太弱、紧贴搜索边缘、多峰难辨或与独立观察冲突时，不根据偏差盲调相机。先用原尺寸图、辅助角度或三维顶点投影复核。保留原始记录。
4. 制作 Agent 按 `repairs.json` 的 tasks 修改工程副本，同帧试渲。CLI 产生带依据摘要的 `candidate-template.json`，另存为 `candidate.json`，每镜填新 source、render 和具体 change。镜头键、原始目标、帧号、测量范围和容差自动沿用。提交后再交给新的独立审图者。复查页提供放大、滑动对照及逐镜问题。若仍需返修，按新返修单重复此流程。

~~~bash
python3 -m bvl critique alpine-model --submit review-1.json
python3 -m bvl critique alpine-model --candidate candidate.json
python3 -m bvl critique alpine-model --submit review-2.json
python3 -m bvl critique alpine-model --check
~~~

不带动作查询当前轮。review 等待独立审图，revise 保留待修项，matched 表示已登记点位和独立评语均无待修项。测量无需建模程序参与，但输入工程与图像的实际因果关系仍需由渲染日志或下述正式关卡核对。不可把试验页用作交付凭证。

## 强制三关独立审图

指定还原参考时，在建场前为白模、材质、灯光各做一份上面的 brief。取同一组名称前缀，每份的 stage 和观察目标应对应关卡。每关至少覆盖每个镜头一次。独立工程中镜头 ID 为 scene，切镜处要显式登记风险帧。

~~~bash
python3 -m bvl critique snow-model --analyze model.json
python3 -m bvl critique snow-surface --analyze surface.json
python3 -m bvl critique snow-light --analyze light.json
python3 -m bvl look-study snow-a --blend scene.blend --references snow --event 49 --event 115 --event 214
python3 -m bvl look-study snow-a --render
~~~

标准项目在 project.json 根写入 `"references":"snow"` 与 `"require_look":true`，运行 `plan` 和 `build`，然后用 `look RUN --render`。前缀最多 55 个字符。用 look_frames 或 --event 覆盖额外参考帧。登记时冻结三个分析结果与原图摘要，任何一关遗漏镜头、帧号不在取样范围或原图变化都会阻断。独立工程可同时用 [--clearance](clearance.md) 固定同一工程的运动检查。

每关试渲后读取返回的 `independent.packet` 及 `independent.name`。系统把本关原图和参考原图放进 blind 包。制作者只交出这个包。新上下文按前述规则另存评语，返回制作端执行以下命令。GATE_NAME 为本关实际返回的名称。

~~~bash
python3 -m bvl critique GATE_NAME --submit independent-card.json
python3 -m bvl look-study snow-a
python3 -m bvl look-study snow-a --submit grade.json
~~~

只有独立结果为 matched 才执行最后一条。制作者依然要逐张查看本关所有试帧，并单独填写评分卡。通过时自动存入本关独立审图回执，下一关重新试渲。系统校验本次运行内各关审图者标识不重复、与本关制作人不同。不同版本的人员隔离和上下文隔离仍由调度者保证。

待审、返修、换图、换工程、漏交或改写回执均不能放行。独立审图发现问题时直接显示 revise 与逐帧返修内容。标准项目用 `look RUN --repair`，独立工程修改副本后用新名称和原参考前缀重新登记。随关卡生成的 gate 组使用新版本重新审图，禁止在同组追加 --candidate。普通独立审图仍支持上面的多轮流程。没有登记参考的旧运行仍可选择 --critique，不补写历史通过记录。

## 绑定美术三关

以下只用于未声明 references 的既有流程。

需要接入[三关](look.md)时，直接用该关 `look/<阶段>/<镜头>/frame_NNNN.png` 和 `shots/<镜头>/scene.blend`。清单中的 shot 必须为运行中的镜头 ID，独立工程是 scene。每个镜头至少选一个参考帧。其他帧仍须按原规则逐张评审。返修后在新版本从白模重新开始。只有选定阶段 matched，才能将其绑定到同版同帧评分。

~~~bash
python3 -m bvl look RUN --submit grade.json --critique alpine-model
python3 -m bvl look-study STUDY --submit grade.json --critique alpine-model
~~~

按工程类型二选一，grade 使用原美术评分模板。新提交的关联记录会随评分一起复查，阶段、工程或图像不一致都会阻断。未绑定的旧记录保持原有行为。独立工程正式出片前仍需 `look-study STUDY --check FILE.blend`，动态预览、批准和成片检查照旧。

## 本机复核

~~~bash
python3 -m unittest discover -s tests -p 'test_critique*.py'
python3 -m unittest discover -s tests -p test_landmarks.py
python3 -m unittest discover -s tests -p test_look.py
~~~

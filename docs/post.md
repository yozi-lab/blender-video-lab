# 剪辑、配音、动作复查和返工

一次后期工作可以包含多个项目。每个项目选一个可信运行，默认使用三维工程的正式帧。后期页面使用原有 MP4、独立的声音文件和剪辑决定表，不提前输出另一部视频。没有完整原片时可以独立做运动检查。

每个项目可用 `"replacements": ["lake-a"]` 选择[已审核的候选画面](assist.md)。省略时沿用父版，显式传空数组可恢复原画。重复使用同段原片时，所有相交的剪辑段都须完整包含该候选。切回原片可直接对照。候选仅替换画面，剪辑表、动作检查和自动选段的依据仍为原三维素材，须人工复核候选的动作和接缝。候选被退回、更换或重新批准后，原后期版本需要重新建立和确认。

## 1. 建立版本

在项目根目录运行。RUN 是已有运行编号，项目 ID 则是 `project.json` 的 `id`。名称使用小写英文、数字、短横线或下划线。同名版本拒绝覆盖。

~~~bash
python3 -m bvl list
python3 -m bvl motion RUN --rules rules.json
python3 -m bvl post RUN --name cut-a --plan plan.json
python3 -m bvl post RUN --name cut-b --parent cut-a --plan changes.json
python3 -m bvl post-check cut-b
~~~

`motion` 用匹配的本机 Blender 以后台禁脚本模式打开已有工程，只求值，不保存或渲染。单独调用时，[规则文件](motion.md)以镜头 ID 开头。`post` 对每部片默认检查相机轨迹。要检查物体、接地或接触，请明确填写对象名与区间。未声明的关系标记未检，几何表面没有相交不能排除视觉遮挡、完整包裹或不合理受力。

`post` 会核验素材、扫描画面和选段，解码已有音频并在有声源时写 WAV，生成 `runs/post/名称/index.html` 与 `post.json`。`post-check` 复核原片、父版本、试听页和关联文件，返回每部作品的证据状态和操作版本号。验证不会自动批准。

## 2. 定义剪辑和保护区

下面这份计划用于项目 `clockwork` 的 48 帧原版。显式保留红针和黄铜长臂的衔接。行星仪末尾五帧的小白星逐渐被遮挡，此例尝试在遮挡前结束。

~~~json
{
  "clockwork": {
    "note": "对照末帧的星体轮廓",
    "motion": {
      "tick": {"objects": ["Pointer", "Rotor"], "ground": [{"object": "Lower foot"}]},
      "orbit": {"objects": ["Mercury"], "pairs": [{"a":"Sun","b":"Mercury","mode":"clear"}]}
    },
    "handoffs": [["tick", "orbit"]],
    "cut": {
      "events": [{"shot": "orbit", "frame": 23, "label": "小白星遮挡前"}],
      "clips": [
        {"shot":"tick", "in":1, "out":20},
        {"shot":"orbit", "in":1, "out":23}
      ]
    }
  }
}
~~~

另一种做法是设定目标时长，让程序逐帧从变化小的边缘找候选。例子保留雁群穿过山口的关键区域。没有目标时长和明确剪辑表时保留全部原始帧。

~~~json
{
  "first-light": {
    "cut": {
      "target_frames": 192,
      "protect": [{"shot":"inlet","in":97,"out":120}],
      "events": [{"shot":"inlet","frame":103,"label":"雁群过山口"}]
    }
  }
}
~~~

- `cut` 支持[低变化检测、自动收尾或显式片段表](cuts.md)。镜内入点与出点从 1 开始，含两端。可以拆开同一个镜头、重复使用、删镜、调整顺序或按段替换字幕。`handoffs` 是必须存在的相邻镜头对，反转或删掉会报错，不用它推断画面中的物体朝向。
- `motion.json` 记录原片时间码，异常会跳回原片。`timeline.json` 和 `captions.srt` 按新时间线编号。画面检测使用低分辨率灰度变化，低变化只表示值得复看，不能代替对留白和剧情节奏的判断。

## 3. 声音与试听

以下为配音变更文件示例。音频路径相对于这份 JSON 所在目录，仅传入本地有权使用的文件。先在浏览器选择“剪辑试听”，点击右侧配音句子可循环。再切“原片对照”核对同一源帧的原声。

~~~json
{
  "clockwork": {
    "voice_draft": true,
    "voices": [
      {"file":"line1.wav","start":1,"end":19,"text":"一秒。","gain_db":-3},
      {"file":"line2.wav","start":21,"end":40,"text":"一年。","gain_db":-3}
    ]
  }
}
~~~

- `voices` 的起止帧属于剪辑后全片。每句的 `text` 是审片提示，字幕由片段的 `subtitle` 单独决定。[声音模块](dubbing.md)按 48 kHz 样本定位，使用真实录音时长。窗口重叠、句子超长、全静音录音和峰值削波都拒绝。原底声随片段重排，语音前后平滑压低和恢复。无任何声源时不生成空音轨。
- 本地程序只处理已有录音，不会调用云端服务、克隆声音或把文字自动转成录音。新配音可以先独立录制，再导入。国语读音、角色表演及字幕对位需人工复听。
- `voice_draft: true` 标明录音需重做，禁止批准。要转为正式版本，另建子版本，显式设为 false，并提供新录音或明确清空 `voices: []`。不能单靠更名复用上一版的待重录文件。
- 浏览器按原视频时钟定位及切换片段，对混音时钟作近似校准。负载较高时可能短暂不同步。试听页不代表最终封装音画已经验收。

## 4. 最小返工与审批

每个项目的 `cut`、`motion`、`voices`、`voice_draft`、`handoffs`、`note` 按整个字段替换，未提供的字段沿用父版。更换原始运行也应沿用原项目 ID。单独修改一部片时可只指定这一部，未选中的项目保留在父版。未改的源素材与运动规则复用运动报告，未改的剪辑条件复用剪辑表。画面不重渲，配音和底声根据当前时间线重新校验。改入出点、顺序或帧率时必须重新指定配音帧窗或清空。每部片保存修改范围，不继承批准。

审批由本机 CLI 记录，页面不写入决定。用 `post-check` 得到对应作品的当前 token。退回需给出原因；运动检测有异常或证据不足，须在人工复核后写明例外。历史版本可单独回看。批准不等于执行导出。

~~~bash
python3 -m bvl post-decision cut-b --film clockwork --decision reject --note "复看切点" --token 当前标识
~~~

后续确实获准交付时才使用 `--decision approve`，再单独执行 `python3 -m bvl post-export cut-b --film clockwork`。**最后这条会创建新视频**。临时工作区只复制采用段，合成前检查源工程与正式批准，发布前重查原片、混音和决定版本。交付目标为 `runs/post/cut-b/exports/clockwork/`。拒绝覆盖，原有版本、工程及影片保持不变。

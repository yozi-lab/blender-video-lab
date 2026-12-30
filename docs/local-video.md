# 本机深度引导与时间核对

[BVL 本机适配器](../bvl/local_video.py)面向已安装 ComfyUI 和 Wan 2.1 VACE 1.3B 的电脑。它消费一段预先核验的深度控制素材。它不会安装节点、下载权重、启动服务、寻找另一台电脑或自动生成深度片。对普通成片做格式检查，也不能据此认定它是深度图。

## 先离线检查

可以在独立仓库根目录运行以下纯 Python 示例。调用 `plan` 不读取素材、不发 HTTP、不生成视频。结果中的 `workflow` 是 API 节点图，可用 `json.dumps` 检阅。若时序或尺寸不符合要求，`allowed` 为 false，`blockers` 给出原因，`workflow` 为空。通过此项只说明静态计划成立，没有授予执行权限。

```python
from bvl.local_video import plan

options = dict(frames=120, fps=24, width=832, height=480,
               prompt="同一段运动，保持取景和透视")
strict = plan(**options)
print(strict["timing"], strict["blockers"])
# 仅在核对结尾是下一区间的边界采样后才考虑该策略。
trial = plan(**options, endpoint="drop_boundary")
print(trial["timing"], trial["depth"])
```

深度素材的画幅应同模型输出宽高，宽、高均需为 16 的倍数。不要自动把 2:1 的画面改成 16:9。对现有运行只取获准的镜头及范围，保存工程摘要、机位、起止帧、单位、近远距离、深度映射和深度文件摘要。近白远黑，取样范围全镜固定。第 i 个深度采样（i 从 0 开始）对应原工程帧号 `first + i × 源 fps / 16`，可落在亚帧。指定片段如包含切点，先评估是否应分镜处理。控制素材不可擅自跨越获准区间。

## 一帧之差

模型以 16 fps 运行。按原始时间线的时长将深度采样数取为 `4 × max(1, round(4 × 源帧数 / 源帧率)) + 1`，恰好半数时取最近偶数。超过 81 个采样点时加入上下文窗口。24 fps 方案先以 RIFE 插值至 48 fps，再均匀选取 `3 × (模型采样数 - 1) / 2 + 1` 帧。

| 时间线 | 深度采样数 | 取舍前输出帧数 | 原因 |
| --- | ---: | ---: | --- |
| 山湖初晓，216 帧 / 24 fps | 145 | 217 | 9 秒处的边界样本比原片多一个 |
| 一秒与一年，tick，20 帧 / 16 fps | 21 | 21 | 右端点正好碰到下一镜，禁止借用下一镜的首帧 |
| 一秒与一年，orbit，28 帧 / 16 fps | 29 | 29 | 右端点超过第二镜末帧 |
| 通用 5 秒，120 帧 / 24 fps | 81 | 121 | 5 秒处多一个边界样本 |
| 121 帧 / 24 fps | 81 | 121 | 末帧的起始时刻恰好在 5 秒 |

`timing.output_frames` 记录取舍前的帧数，`selected_frames` 记录策略执行后的帧数，`last_depth_offset` 是最后一个深度采样相对首帧的原片帧偏移。严格模式要求帧数相同。仅当恰好多出一个右端点且明确选择 `drop_boundary` 时，节点图才取前 N 帧。该决定不会自动补齐缺失的深度输入。末端深度值仍需来自已授权范围，例如明确许可的边界姿态。无法取得边界采样时应重选区间。其他数量差异需重选区间或另行制定方案，不自动改变速度、补帧或丢帧。

## 执行条件与回传

- 本机接口固定为 `127.0.0.1:8188`。准备节点和权重的步骤由操作者另行决定。所需模型名固定在适配器中。输入 24 fps 时另需 RIFE，输出使用 ComfyUI 的 CreateVideo 与 SaveVideo 节点，要求支持 H.264 MP4，不携带生成音轨。
- 执行前应检查深度文件实际帧数、帧率与尺寸符合 `plan` 返回的 `depth`，并由操作者核对内容。默认的 `depth.mp4` 只是离线占位名。提交要求使用 `bvl-<SHA-256 前 16 位>.mp4`，审批时绑定完整摘要。命令层负责本次操作的授权和预算控制。
- `upload_depth` 仅接受已获准的单个普通文件，最大 256 MiB。只向固定回环地址提交，不覆盖同名文件，不重定向。即便文件预放入 ComfyUI 的 input 目录，`submit` 也会在排队前通过 `/view` 核对输入字节的完整摘要。接口不接受用户提供的图或任意服务器参数。输入文件名、摘要或回读能力不匹配时停止。
- `query` 只读取一次指定任务的历史记录。任务尚未进入历史时返回 `unknown`，不据此推断失败或重新排队。成功只返回本地输出的相对文件名，不自动下载、编码、导入或替换原片。回传仍需单独核验分辨率、帧率、总帧数、时间戳、色彩、画面质量与叙事一致性。
- 提交过程超时或断线不代表排队失败，先检查任务列表。不会调用全局中断，也不会替用户发起第二次请求。尺寸满足网格约束不代表显存足够。

## 证据与边界

节点和采样设计参考上游项目 [blender-wan-6gb](https://github.com/arasarkan/blender-wan-6gb/blob/b9474829297f81677589228d6ad30ccd71d3ce5a/make_video.py) 与 [Blender 亚帧映射](https://github.com/arasarkan/blender-wan-6gb/blob/b9474829297f81677589228d6ad30ccd71d3ce5a/blender/render_depth.py)。上游使用 WebM 中间文件，当前适配改用无声 MP4 并显式约束右端点。仅验证离线参数、节点结构、时间计算和模拟接口，没有运行模型、访问本机服务或验证服务端节点版本。可用 `python3 -B -m unittest discover -s tests -p test_local_video.py -v` 复核。

### 上游许可

MIT License

Copyright (c) 2026 aras arkan

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

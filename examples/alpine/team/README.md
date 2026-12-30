# 分工装配与原图复核

这是为特定对象名编写的进阶配方。试验只改变第 81 至 132 帧的洞内布景。在入口后方延伸 54 米拱顶，让远端开口在画面上变小。外景保留旧洞门位置。这个按镜头启用的布景用于测试空间感，不能据此推算统一场景里的实际隧道长度。

需要自备同坐标和对象名的列车工程、三幅雪景参考、对应旧版审图记录和本机 Blender。所有输出名称必须未使用。以下命令在仓库根执行。脚本保留未通过的独立评语，照常执行三关。

~~~bash
job=runs/gallery-trial
tag=gallery-test
base=runs/alpine/train.blend
python3 examples/alpine/team/references.py runs/alpine/spec.json "$job/targets" "$tag"
python3 examples/alpine/team/packages.py "$job/kits"
python3 -m bvl assembly build "$job/kits/shell/team.json" --base "$base" --name "$tag-a"
python3 -m bvl assembly build "$job/kits/ribbed/team.json" --from-run "$tag-a" --module bore --name "$tag-b"
python3 -m bvl assembly check "$tag-b"
blender -b --factory-startup --disable-autoexec "runs/assemblies/$tag-b/scene.blend" --python-exit-code 1 -P examples/alpine/team/light.py -- "$job/study.blend"
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P examples/alpine/verify.py -- "$base" "$job/study.blend" "$job/animation.json"
python3 -m bvl clearance "$tag" --blend "$job/study.blend" --plan "$job/kits/clearance.json"
python3 -m bvl look-study "$tag" --blend "$job/study.blend" --references "$tag" --clearance "$tag" --event 49 --event 80 --event 81 --event 107 --event 115 --event 133 --event 214
python3 -m bvl look-study "$tag" --render
~~~

- [packages.py](packages.py) 写出拱顶、布景时间窗、13 个灯体接口及追加的净空规则。[fittings.py](fittings.py) 独立提供 85 件步道、卡箍、管道及灯臂。第一次装配加入 14 件结构，第二次只重建结构，增加 12 道肋拱。实际分工可以先运行 [assembly split](../../../docs/assembly.md)，每人仅编辑获分配的 JSON。
- [light.py](light.py) 在新副本内复用原灯泡材质，并由 [dressing.py](dressing.py) 调整侵入步道的外景。输出为 960×480、8 采样试制工程。study.json 记录中心线投影值，不代表可见区域分割。
- [逐帧几何检查](../../../docs/clearance.md) 与 [原图复核](../../../docs/critique.md#强制三关独立审图) 各自给出结论。待审或返修时不要提交通过分数。出现有争议的遮挡时补侧视和投影。正式渲染前仍需对实际文件运行 look-study --check，沿用原审批。

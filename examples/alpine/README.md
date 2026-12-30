# 雪景桥梁返修

后续示例见[洞内分工装配与原图复核](team/README.md)。

这是针对特定对象名与坐标的代码示例。需自备独立打包工程与参考图。干净检出可直接运行几何测试，重建镜头需要具备相同对象命名和坐标的输入工程。

- `viaduct.py` 以米为单位生成桥墩、拱腹、券石与砌石外皮。净跨、拱顶和起拱线共用一组参数，整座桥有 13 跨。实际入镜数量随视角变化。
- `refine.py` 在副本里替换旧桥结构，保留上层护栏与钢轨，移动下缘和挂冰。调低照向砖墙与步道的补光，调整车厢灯罩和灯具。只向同目录下新名称保存。默认沿用原始分辨率。
- `weather.py` 补两端洞门压顶的砂浆支承，按动画中最大的可见投影限制近镜雪粒半径。每颗雪粒只缩放一次，不改变中心轨迹。
- `verify.py` 复查两份实际工程的 264 个整数帧，比较摄影机、焦距、车体和 24 个车轮的世界变换，核对拱圈、饰带与关键点投影。它不证明物理仿真正确，也不替代视觉检查。
- `preview.py` 为通过美术三关的独立工程制作 640×320、4 采样、24 fps 本地无声动态草稿。仅供检查时序、接缝和构图。原文件、审核依据和 264 张图片均有摘要。需要 Blender、FFmpeg 和 ffprobe。

在仓库根目录执行。命令里的名称均为示例，已使用的名称不能重复。先阅读[参考选取与分关评审](../../docs/look.md)和[独立审图](../../docs/critique.md)。

~~~bash
python3 -m unittest discover -s tests -p test_viaduct.py
python3 -m unittest discover -s tests -p test_alpine_preview.py
blender -b --factory-startup --disable-autoexec runs/alpine/candidate3.blend --python-exit-code 1 -P examples/alpine/refine.py -- runs/alpine/bridge.blend --study-width 1600
blender -b --factory-startup --disable-autoexec runs/alpine/bridge.blend --python-exit-code 1 -P examples/alpine/weather.py -- runs/alpine/new.blend
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P examples/alpine/verify.py -- runs/alpine/candidate3.blend runs/alpine/new.blend runs/alpine/check.json
python3 -m bvl look-study alpine-new --blend runs/alpine/new.blend --event 49 --event 80 --event 81 --event 107 --event 115 --event 133 --event 214
python3 -m bvl look-study alpine-new --render
~~~

按当前关卡查看原图、提交逐帧评价。退回时修改来源、另建新版本。白模关不显示只有体积、没有表面连接的纯雾域，以免把边界当成实体。材质和光照关保留雾域。远景缺少形体时，可在独立进程用方向光和射线查询核实真实几何。

三关通过后按以下方式检查同一份文件并生成本机草稿。Apple Silicon 可在最后一条命令末尾加 `--metal`。不改变正式渲染、远端投递或发布审批。

~~~bash
python3 -m bvl look-study alpine-new --check runs/alpine/new.blend
python3 examples/alpine/preview.py alpine-new runs/alpine/new.blend alpine-motion
~~~

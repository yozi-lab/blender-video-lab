# 两种布景的静态检查

[配置](project.json) 每个镜头只有一帧，用于检查资产、布光和机位。默认启用两步审批。已有资产库时，在独立仓库根目录可执行以下命令，不渲染。

~~~bash
python3 -m bvl assets check
python3 -m bvl assets catalog
python3 -m bvl plan examples/studio/project.json
~~~

- `packshot` 使用水瓶、木桌、棚灯 HDRI 和三块柔光源，焦距 56 mm，光圈 f/5.6。看瓶身反射和木纹比例。
- `nature` 使用路灯、林地 PBR、秋林 HDRI、草石和有方向的日光，焦距 55 mm，光圈 f/1.8。看支柱接地、灯具轮廓和远近分层。林间远景是全景环境图，草、石、地面和主体是真实几何。
- 两个镜头都声明了四周的 5% 默认构图安全区。第七项纯天空 HDRI 用于替换试验，默认不进入运行快照。

## 素材表

以下是配置引用的七个版本，需自行获取和登记。来自 Khronos glTF 示例库和 Poly Haven，所选素材均在来源处标为 CC0。下载页面和仓库其余部分的许可要各自确认。媒体与本地登记保存在 Git 忽略的 `assets/`，另一台创作机可自行复制该目录后重新校验。仅作为 Windows 渲染机时，无需复制资产库。

| 固定版本 | 上游来源 | 文件选择 |
| --- | --- | --- |
| `bottle@1` | [WaterBottle · Microsoft](https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/WaterBottle) | 原版 GLB，保留材质，登记近景 |
| `lantern@1` | [Lantern · Microsoft](https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/Lantern) | 原版 GLB，保留材质，登记近景 |
| `walnut@1` | [Wood Table 001](https://polyhaven.com/a/wood_table_001) | 1K JPG，diff、rough、nor_gl；编号是本地别名 |
| `forest@1` | [Forest Ground 04](https://polyhaven.com/a/forest_ground_04) | 1K JPG，diff、rough、nor_gl |
| `studio-light@1` | [Studio Small 09](https://polyhaven.com/a/studio_small_09) | 1K HDR |
| `autumn-woods@1` | [Autumn Forest 04](https://polyhaven.com/a/autumn_forest_04) | 2K HDR |
| `day-sky@1` | [Kloofendal 48d Partly Cloudy](https://polyhaven.com/a/kloofendal_48d_partly_cloudy_puresky) | 1K HDR，纯天空 |

模型均按[资产库说明](../../docs/assets.md)登记。水瓶在样例中设高 0.265 米，路灯设高 1.6 米，都是构图选择，不作实物测量依据。材质和 HDRI 参见 [Poly Haven 许可](https://polyhaven.com/license)。

## 独立建场和验证

只有需要新建隔离工程时才执行 `python3 -m bvl build examples/studio/project.json`。用 `python3 -m bvl inspection RUN` 查看重开报告，含打包图数、镜头参数、焦平面和逐边留白。若需要静态试图，`python3 -m bvl render RUN --proof` 只渲两张 PNG。RUN 要替换成新运行编号。不要用一键 run 处理这套静态样例。

`python3 -B -m unittest discover -s tests -p integration_studio.py -v` 在临时目录中启动 Blender 检验集合追加、资产快照独立性、几何高度、网格复用、机位与焦平面、越界拒绝。不会编码短片。

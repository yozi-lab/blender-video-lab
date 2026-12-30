# 用两种光检查一种材质

[快速开始](../README.md) · [PBR Skill](../.agents/skills/blender-pbr-materials/SKILL.md) · [素材登记](assets.md) · [三关复查](look.md)

固定相机和模型，只换灯位。中性棚灯适合看颜色和反射范围。掠射条灯会把沟槽、边缘和表面起伏照得更清楚。两张图都来自重开的 Blender 工程。

[查看双光位样本册](materials.html)　·　下载后可直接用浏览器打开本地 HTML。示例图片由 Blender 生成，材质配方和两个灯位的命令可在页面查阅。

## 第一组试样

在项目根目录执行，Windows 可将 `python3` 改为 `py -3`。需要 Blender 5.2+。材质试样不需要全局 AI 插件、模型账号、网络或外部 Python 包。

```sh
python3 -m bvl skills
python3 -m bvl material brass-test --preset brass --roughness 0.26
python3 -m bvl material brass-test --check
```

打开 `runs/materials/brass-test/`。`material.blend` 含一个独立的材质资产 `BVL_brass-test`、测试球和相机。`neutral.png` 与 `grazing.png` 是两张 720 × 540 的 CPU 实渲。`recipe.json` 记录配方，`inspection.json` 记录重开与纹理情况，`receipt.json` 绑定输出摘要。复查不启动 Blender。相同名字不会覆盖已有试样。

## 18 个预设

| 类别 | 可用名称 |
| --- | --- |
| 金属 | `gold`、`silver`、`copper`、`iron`、`aluminum`、`chrome`、`titanium`、`brass` |
| 固体与涂层 | `plastic`、`rubber`、`wood`、`concrete`、`paint`、`ceramic` |
| 透射与柔性材料 | `glass`、`water`、`skin`、`fabric` |

预设提供 Principled BSDF 参数起点。`wood` 不会自动长出年轮，`concrete` 不含现场扫描的孔隙，`water` 也不会生成流体模拟。参考[数值说明](../.agents/skills/blender-pbr-materials/references/pbr-values.md)，在目标物体上复查比例和高光。

```sh
python3 -m bvl material fresh --preset paint --color 0.05 0.38 0.42
python3 -m bvl material used --preset paint --color 0.05 0.38 0.42 --wear 0.42 --grime 0.17
python3 -m bvl material dark --preset rubber --dust 0.16
```

- `--color` 是三个 0 到 1 的 sRGB 数值，输入会转换成线性颜色。`--roughness` 取 0 到 1。两项只用于预设。
- `--wear`、`--grime`、`--dust`、`--rust` 强度均为 0 到 1。边缘磨损默认露出金属底材，优先用于有金属底的漆面。锈迹应有合理的材料与环境依据。
- 以原尺寸看接缝、高光断裂和磨损分布。球体上的曲率来自球体本身，不能证明换到车辆、钟表或建筑上就会自然。

## 使用自己的贴图

只使用有权处理的本地文件。下方是路径示例，请用真实来源和许可。一次登记固定一个版本，粗糙度、金属度、法线图都可以按需省略。

```sh
python3 -m bvl assets add oak@1 --base-color projects/oak/base.png --roughness projects/oak/rough.png --normal projects/oak/normal.png --name Oak --source self --license own --usage study
python3 -m bvl assets check oak@1
python3 -m bvl material oak-test --asset oak@1 --tile 2
python3 -m bvl material oak-test --check
```

登记底色用 sRGB，粗糙度、金属度和法线用 Non-Color。明确是 DirectX 负 Y 法线才加 `--dx-normal`，OpenGL 正 Y 不翻转。`--tile` 范围为 0.01 到 100。控制器校验资产、冻结文件，在新工程打包纹理，移开临时源目录后由独立进程重开检查。输出仍受原素材许可约束。

ORM 的红、绿、蓝分别存 AO、粗糙度、金属度。现有资产库接受分开的贴图。请先正确拆分，或按[进阶脚本说明](../.agents/skills/blender-pbr-materials/references/surface-detail.md)对可信副本运行构建脚本。不要把合并图当作普通粗糙度图。普通光滑度与粗糙度方向相反。

## 放回镜头

在目标工程的新副本中选择 **文件 → 追加 → material.blend → Material → BVL_试样名**。绑定到正确的材质槽，检查 UV、单位和法线。带磨损层时需要在目标网格重建曲率，参见[表面细节与贴花](../.agents/skills/blender-pbr-materials/references/surface-detail.md)。贴图场景也可直接在分镜里引用已登记的版本号。

材质球的 `--check` 只检查试样文件一致性。实际镜头继续使用 `look` 或 `look-study`，有指定参考时绑定[独立盲审](critique.md)。不会自动修改原镜头、批准成片或启动远程任务。

## 给 AI 的示例

> 使用 $blender-pbr-materials，在相同机位比较新漆和轻微磨损的青绿色金属外壳。各出中性光和掠射光试帧，指出露底、接缝和高光有什么差别。保留两份可编辑工程，不修改原镜头。

这套 Skill 适配自 [EL4CTEO/blender-skills](https://github.com/EL4CTEO/blender-skills/tree/d26a1324ab74b5e1b952b1f7d5e776231d3aae8e/skills/blender-pbr-materials)，包含其 [MIT 许可](../.agents/skills/blender-pbr-materials/LICENSE)。修改范围和分发边界见[发行说明](../NOTICE.md)。

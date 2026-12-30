# 本地资产库

在 Blender Video Lab 根目录管理本机已有且有权使用的模型、PBR 材质和环境光。登记时需要原始素材文件。项目与分镜只引用固定版本号，不含素材所在的机器路径。资产命令只访问本机。仅 `assets swatch` 会启动 Blender，其他登记、查询与核验命令不启动 Blender。

参见[可选素材来源和两个使用案例](../examples/studio/README.md)。素材与缩略图位于 Git 忽略的 `assets/` 目录，换机器时需要单独迁移或按来源重新登记。

## 登记素材

以下路径是示例。换成自己的普通文件，并按真实来源填写许可和允许用途。不在这些字段里写账号、签名下载链接或密钥。

~~~bash
python3 -m bvl assets add watch@1 --model /path/to/watch.glb \
  --name 腕表 --source 自制 --license own --usage 自有产品宣传 --unit m --detail close

python3 -m bvl assets add pine@2 --model /path/to/forest.blend --collection Pine \
  --name 松树 --source 自制 --license own --usage 自有项目 --unit m --detail medium

python3 -m bvl assets add stone@1 --base-color /path/to/color.png \
  --roughness /path/to/roughness.png --normal /path/to/normal.png \
  --name 路面 --source 自制 --license own --usage 自有项目 --detail close

python3 -m bvl assets add sunset@1 --hdri /path/to/sky.exr \
  --name 夕照 --source 自制 --license own --usage 自有项目 --detail wide
~~~

- 编号由小写字母或数字开头，余下可用小写字母、数字、短横线或下划线，共 1～32 个字符。版本范围 1～999999，无前导零。变更媒体或许可时登记新版本，例如 `watch@2`。同名同版拒绝覆盖，旧项目保留原引用。
- `--name`、`--source`、`--license`、`--usage` 是必填说明。软件检查是否填写，并将它们纳入版本摘要。用前仍要核对实际授权，尤其是公开传播和随工程分发源资产的权限。
- `--unit` 表示每个模型单位对应的长度，支持 `m`、`cm`、`mm`，默认 `m`。已经按米导出的 GLB 不要重复换算。`--detail` 标注最近适用景别，`close` 近景、`medium` 中景、`wide` 远景，默认中景。景别用于筛选，不能代替原尺寸检查。
- 文件路径不含 `..`，不经用户创建的符号链接。不同类型分别登记，材质与模型各用独立编号。

| 类型 | 文件与依赖 | 色彩约定 |
| --- | --- | --- |
| model | 自包含 GLB 2.0 或可信的 .blend 集合。GLB 检查结构及外链，JSON 区块上限 64 MiB。.blend 必须指定一个集合的准确名称。 | 按模型内材质设置 |
| pbr | 必填 `--base-color`，可补 `--roughness`、`--metallic` 和 `--normal`。支持 PNG、JPEG、TIFF、WebP。各通道分别提供，不自动拆分打包通道。 | 底色 sRGB，数据贴图 Non-Color |
| hdri | `--hdri` 接受 Radiance HDR 或 OpenEXR。输入须已采用相符的线性色彩空间。 | Linear Rec.709 |

## 查找与核验

~~~bash
python3 -m bvl assets list
python3 -m bvl assets list --query 腕表 --kind model --detail close
python3 -m bvl assets show stone@1
python3 -m bvl assets check watch@1 pine@2
python3 -m bvl assets check
~~~

`list` 只读登记信息，按名称、版本编号、来源、许可或用途检索，景别是精确筛选。`show` 先核验文件再返回完整登记。省略 `check` 的编号会检查整个库。检查包括版本、字段、文件名、文件头、字节数和 SHA-256。模型集合是否存在、贴图能否解码、形状和材质是否合适，应在 Blender 中另行验证。

## 离线浏览与复制引用

运行 `python3 -m bvl assets catalog`，按返回的 `page` 打开 `assets/catalog/index.html`。可按类型和关键字组合筛选，点击“复制 ID”得到固定版本号。浏览器不允许复制时，点击后会选中编号，按系统复制快捷键即可。页面本机运行，素材来源的 HTTPS 链接只在主动点击时打开。

预览图可放在 `assets/catalog/编号@版本.png`，例如 `assets/catalog/watch@1.png`。无预览图时优先显示该版本的底色贴图，其他情况显示文件格式。预览图仅用于检索，不影响登记摘要和镜头快照。

若已明确需要为材质或环境生成缩略图，可运行 `python3 -B -m bvl assets swatch stone@1 sunset@1`。这条命令会实际启动本机 Blender，使用 CPU Cycles、12 采样和降噪，为指定版本各渲染一张 560×315 的 RGB PNG。材质球展示贴图，镜面球和漫反射球展示同一环境的反射与光照。它只输出静态图，不渲染动画或打包工程。

命令会先核验整批输入。如果含模型、已有同名缩略图或不安全路径，先处理这些项目，再仅传入尚无缩略图的 PBR 和 HDRI 版本。模型可选用已有的静态展示图。目录刷新本身不会调用 Blender。

每次增加版本或缩略图后重新运行命令。程序先核验全库，再原子替换生成页。核验失败会保留旧页，旧页显示的是上次生成时的信息。

## 资产与运行的关系

每个版本在 `assets/编号@版本/` 下保存 `asset.json` 及按用途命名的文件，如 `model.glb`、`base_color.png`。登记记录包含每项依赖的大小和内容摘要，以及覆盖元数据、各项依赖的总摘要。登记成功后无需保留导入时的绝对路径，仍建议独立备份原件和授权凭证。

创建运行时只复制被引用的版本至 `runs/运行编号/assets/`。同一素材用在多个镜头时只复制一次。运行按自己的快照核验，后续注册新版本或移走外部素材不会改写已冻结的版本。若副本损坏，核对该运行对应版本的真实来源，不要通过改摘要绕过核验。Windows 侧仍应只接收已验证的自包含工程与批次清单。

离线测试分别用 `python3 -B -m unittest discover -s tests -p test_assets.py -v`、`test_catalog.py` 和 `test_swatch.py`，只使用临时夹具和模拟调用，不渲染。

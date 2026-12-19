# 嘉立创打板前检查工具 jlc-preflight

面向国内大学生和研究生的 Gerber 下单前检查工具。将课程作业、电赛或毕设的压缩包拖入网页，即可查看板子预览、检查图层与板框、核对钻孔和线宽，并对 BOM 与坐标文件做交叉检查。报告以 0–100 分呈现，区分必改项和警告，并为每条问题说明原因、修改方式和验证步骤。

v1.4.1 在保留自动拼板（邮票孔/V-cut）、焊接找位号、丝印压焊盘粗检、贴片方向风险清单和下单包的基础上，升级了裸板查看器。网页和 CLI 都在本地运行，报告舞台展示用户数据生成的裸板 Gerber 预览，也支持添加用户自己的板子照片或 EDA 3D 截图作为实物图。照片只在浏览器本地处理，不会上传；找位号和问题位置只在 Gerber 预览中高亮。拼板结果必须在嘉立创预览确认，V-cut 需要满足直线贯穿切割规则，异形板按包围盒处理。

**隐私优先：文件不上传任何服务器。** 网页版是一个单文件 HTML，断网双击就能用；CLI 版使用 Python 标准库，无第三方依赖。

> 非嘉立创官方工具，最终以嘉立创工程审核为准。

## 更新记录

- **v1.4.1**：支持 KiCad `.kicad_pcb` 近似导入、KiCad/Altium 规则导出、BOM LCSC 校验与清理导出、钢网信息卡、PWA 离线壳和不含设计文件的分享摘要链接。EasyEDA JSON 本版暂不导入。
- **v1.3.0**：增加嘉立创、华秋、PCBWay 与自定义规则档案，CLI 支持 `--profile`，网页可本地保存及导入导出 JSON。新增报价事实卡（尺寸、面积、层数、孔数、SMT/THT）和表面处理/板厚选择。DFM/DFA 新增项目均为 advisory，参考值以厂商当前能力和工程审核为准。
- **v1.3.0 DFM/DFA 深度**：增加阻焊桥 sliver、锐角/酸陷阱近似、Via-in-pad、G85 槽孔与内部切口、板边金属化孔提示，以及器件碰撞、CPL 重叠、锡膏开口比例、立碑风险、Fiducial 和极性丝印提示。真实网络、阻焊膨胀和封装 courtyard 仍需 EDA 与厂商工程审核。

- **v1.3.0**：裸板查看器支持绿/蓝/红/黑/白/紫阻焊颜色、ENIG/HASL/OSP 表面处理色调、顶/底面镜像和板边厚度提示；可按图层单独隔离。新增点击两点测量尺（mm/mil、dx/dy、焊盘/钻孔中心吸附、Esc 取消）、钻孔图表（孔径/数量/金属化/非金属化/槽孔）、全屏舞台和问题编号标记与逐条导览。检测到的文件可以在角色表中改为顶/底铜、阻焊、丝印、钢网、板框、钻孔或忽略，改动后会重新检查和渲染；CLI 支持 `--layer-role 文件名=角色` 覆盖。自动化检查链接会输出查看器状态，方便无头测试。查看器仍是近似 Gerber 几何渲染，需在嘉立创预览复核。
- **v1.1.0**：加入保守几何 DRC、CPL 方向修正建议、工艺边/工具孔/光学点/连接桥拼板选项、参考阻抗计算器和 Gerber 版本 diff。方向建议来自社区经验表，原 CPL 不会改写。
- **v0.9.0**：网页视觉设计与报告层级更新；保留原有检查、预览、拼板、找位号和下单包功能。

## 它查什么

| 类别 | 检查项 |
|---|---|
| 文件结构 | 子文件夹嵌套、同名重复、无关文件混入 |
| KiCad 源板导入（v1.4） | CLI `check board.kicad_pcb` 与网页拖放直接解析板框、常见封装焊盘、位号/值、走线、过孔和区域轮廓，并映射到现有近似几何检查 |
| 图层 | 顶/底层铜箔、内层数、阻焊、丝印、钢网、板框是否齐全；同一层多个文件；按文件名 + Gerber X2 属性识别（立创EDA / KiCad / Altium 命名都认） |
| 格式 | mm/inch 单位是否统一、坐标格式、X2 属性缺失提示 |
| 尺寸 | 按板框坐标推算板子尺寸；<3mm、超大板、铜箔超出板框 |
| 工艺 | 最细走线估算（最小圆形光圈）vs 线宽下限；铜箔到板边距离估算（建议 ≥0.2mm） |
| 板框 | 轮廓闭合粗检（端点未连接提示） |
| 钻孔 | 孔数、最小/最大孔径、槽孔；<0.15mm 必改、<0.2mm 警告（立创EDA下单包无独立钻孔文件时降级为提示）；钻孔到板边距离估算（建议 ≥0.3mm） |
| BOM | 位号/数量/封装/立创编号列；缺编号清单、数量与位号个数不一致、位号重复（CSV/XLSX，中英文表头） |
| CPL 坐标 | 位号/坐标/角度/层四要素；顶底层分布；缺角度；坐标跑出板框提醒（常见原点/单位错误） |
| BOM×CPL | 两边位号互查：坐标有 BOM 没有（必改）、BOM 有坐标没有（警告） |
| DFM 粗检 | 顶/底层丝印与铜箔焊盘的保守几何重叠提示，位置在预览标记 |
| 几何 DRC（advisory） | 同层走线/焊盘间距、阻焊桥 sliver、环宽、孔边到铜、锐角/酸陷阱、Via-in-pad、槽孔/内部切口、板边金属化孔；显示位置和采样披露，不影响分数 |
| DFA（advisory） | 器件碰撞/近距、CPL 坐标重叠、锡膏面积比例、立碑不对称、Fiducial 数量、极性丝印提示；需在 SMT 预览复核，不影响分数 |
| 规则档案 | 嘉立创、华秋、PCBWay、自定义限值。网页本地保存，支持 JSON 导入导出；CLI 用 `--profile` |
| 报价事实卡 | 尺寸、面积、层数、孔数、最小孔、SMT/THT 计数与表面处理/板厚本地选项，可复制摘要；不是实时报价 |
| SMT 方向建议 | SOT-23/SOT-223、QFN/QFP、SOIC、USB、LED、二极管、电解、晶振等经验角度和置信度 |
| 工程工具 | 工艺边、3.2mm NPTH 工具孔、1mm 铜光学点/2mm 阻焊窗、邮票孔连接桥；参考叠层阻抗和版本 diff |
| 实用工具 | 自动拼板、焊接找位号、按值+封装分组的焊接清单、极性/IC 方向风险 |
| 裸板查看器（v1.4） | 阻焊颜色与 ENIG/HASL/OSP 色调、顶/底面镜像、图层隔离、点击两点测量（mm/mil 与 dx/dy）、孔径图表、全屏查看、问题编号定位与逐条导览 |
| 图层角色 | 检测文件的角色表可改为顶/底铜、内层、顶/底丝印、顶/底阻焊、顶/底钢网、板框、钻孔或忽略，修改后重新检查；CLI 用 `--layer-role 文件名=角色` 覆盖 |
| 学生下单提示 | 免费打样尺寸/层数范围、优惠券提醒、SMT/手焊建议、5 片打样备件提示；缺立创编号给出立创商城搜索参考 |
| v1.4 规则与分享 | 下载 KiCad `.kicad_dru`、Altium 中文规则摘要、清理合并 BOM CSV、钢网层/开口/钢框信息卡；PWA 仅缓存应用壳，分享 hash 只含分数和问题摘要 |

评分：100 分起，必改项每项 −15，警告每项 −5。≥90 优秀可直接下单，75–89 基本可下单，60–74 建议修改，<60 先修问题。

检查完还会生成**嘉立创下单参数清单**：层数、板子尺寸、最小孔径、最小线宽（估算）、建议板厚、铜厚、表面处理、阻焊/丝印颜色、是否拼板、SMT 资料是否齐全——照着下单页逐项选即可（网页版一键复制，CLI 直接打印 / `--json` 输出）。报告附带 5 片 / 10 片的粗略费用区间和省钱建议，明确标注「估算，以嘉立创下单页实时报价为准」，不提供精确报价。

网页版还提供「整理下载下单包」。它在浏览器本地生成一个 zip，把原始 Gerber 归档、BOM、CPL 分别用清楚的中文文件名保存，并附上 `下单说明.txt`（检查清单、免费打样范围提示和问题摘要）。浏览器只生成下载文件，不会上传或改写原始设计。每次检查的分数、问题标题和时间可以选择保存在本机，用于下一次显示「对比上次」；不会保存 Gerber、BOM 或 CPL 内容，可随时清除历史。

## 免费打样范围提示

报告会单独检查板框推算的长宽和层数是否落在免费打样的尺寸范围内：FR-4、1–6 层，长和宽都不超过 100mm。超出时会显示超出的毫米数，并提示缩小到 10cm 内。它只代表尺寸/层数范围，**不承诺免费**。嘉立创规则可能变化，表面处理、优惠券类型和账户条件要在下单页确认。

按[嘉立创官网帮助页](https://www.jlc.com/portal/server_guide_65083.html)（2026-12-17 核对，以官网最新规则为准），每月有 2 张免费打样券，券有效期 30 天，免费券分 OSP 券与沉金券（沉金每月限免1次、沉金面积≤整板20%）。上月付费 PCB 订单少于 ¥20 时仅能使用 EDA 专用券，设计需为原生立创EDA；满足条件时才可能使用通用券。领取入口为 [嘉立创优惠券](https://www.jlc.com/coupons)。

费用卡会并列显示 5 片和 10 片两个场景。≤10×10cm 的 5 片特价按约 ¥20 量级作粗略锚点，较大板按面积给出区间（约 ¥330–350/㎡量级并可能加约 ¥20 工程费）。SMT 只提示会有开钢网、贴装点数等费用，避免虚构精确数字。页面同时建议缩小到 ≤10×10cm 争取免费券、使用每月优惠券，比较 OSP 与沉金，并提醒拼板可能影响免费券资格。所有金额均为估算，以嘉立创下单页实时报价为准。

## 适合课程、电赛和毕设

- 先看「必改」，修完后重新导出并再次检查，分数不会代替工程审核。
- 5 片是否够用取决于焊接熟练度和调试风险。通常预留 1 片焊接失败、1 片调试损坏，再决定数量。
- 贴片数量多，或有 QFN、BGA、0402，优先考虑 SMT；少量 0805、插件器件且手上有工具时手焊更省事。SMT 需要 BOM、坐标文件和立创编号，缺编号会变成手动选料。
- 网页上的「复制群摘要」可以直接粘贴到微信群或 QQ 群，清单支持打印和复制。

网页内置「新手看这里」词汇表和导出指南。立创EDA 路径为「文件 → 导出 → Gerber」以及「导出 → 坐标文件」，KiCad 使用「文件 → 绘制」，Altium 使用 Gerber/NC Drill 和 Pick and Place 导出。指南也列出只导 Gerber 未导钻孔、BOM 缺立创编号、CPL 原点或旋转角不一致等常见失误。

## 快速开始

### 网页版（推荐，零安装）

在线演示（GitHub Pages，`docs/index.html`）：https://zitai030302-tech.github.io/jlc-preflight/

也可以把仓库里的 `docs/index.html` 下载下来双击打开，断网可用。把 Gerber `.zip` 拖进去即可；BOM / 坐标 CSV 可以一起拖。没文件想先看效果，点「试试示例：好板 / 坏板」——示例板是合成几何数据，用于展示检查流程，不代表任何真实设计。可把 jpg/png/webp 板子照片或 EDA 3D 截图与 Gerber、BOM、CPL 一起拖入，也可在报告舞台点「添加板子照片」单独添加。照片不离开浏览器，可在实物图视图中适配显示、缩放/平移、旋转 90°、移除或更换；问题不会映射到未对齐的照片，找位号请在 Gerber 预览中使用。没有 Gerber 时可先存照片，页面会提示再拖入 Gerber。Gerber 预览支持滚轮缩放、拖拽平移、开关顶层/底层/丝印/钻孔/板框图层。v1.4 可选择阻焊颜色和 ENIG/HASL/OSP，切换底面时会水平镜像并标注「底面（镜像）」，边缘显示轻微厚度提示。点「测量」后在板上点两点可读 mm/mil、dx/dy，Esc 取消，靠近焊盘或钻孔中心会吸附；问题编号标记与问题列表互相定位，可用「上一个/下一个问题」导览。钻孔图表按刀具列出直径、数量和金属化/非金属化/槽孔类型，点全屏或按 F 放大舞台。检测到的文件角色可在表格中调整，修改后重新检查和预览。小于 0.15mm 的问题孔会红圈脉冲标出，缺板框时板边是红色虚线。检查完点「导出报告海报 PNG」保存 1080×1350 分享图，有用户照片时使用该照片，没有照片或使用示例时只导出分数、指标和问题清单的干净版式，或点「整理下载下单包」得到本地 zip。

### 命令行版

需要 Python 3.10+，零第三方依赖：

```bash
python -m jlc_preflight check your-board.zip
python -m jlc_preflight check your-board.zip --bom bom.csv --cpl cpl.csv
python -m jlc_preflight check ./gerber-folder --html report.html
python -m jlc_preflight check your-board.zip --layer-role F_Cu.gtl=顶层铜 --layer-role Edge_Cuts.gko=板框
python -m jlc_preflight panel your-board.zip --panel 2x2 --panel-gap 2 --panel-style mousebite -o panel.zip
python -m jlc_preflight panel your-board.zip --panel 2x2 --panel-rails --panel-tool-holes --panel-fiducials -o panel-rails.zip
python -m jlc_preflight impedance --stackup 4layer_1.6mm --width 0.2 --target 50
python -m jlc_preflight diff old.zip new.zip --json
python -m jlc_preflight check your-board.zip --json   # 适合脚本/CI，有必改项时退出码为 1
python -m jlc_preflight check your-board.zip --bom bom.csv --cpl cpl.csv --pack order-package.zip
python -m jlc_preflight check board.kicad_pcb
python -m jlc_preflight rules --format kicad -o jlc-preflight.kicad_dru
python -m jlc_preflight rules --format altium -o jlc-preflight-altium-rules.txt
python -m jlc_preflight bom bom.csv -o BOM_清理合并.csv
```

`--pack` 会把原始 Gerber、BOM、CPL 和带检查摘要的 `下单说明.txt` 整理到一个 zip。它使用 Python 标准库生成，文件仍只在本机处理。BOM 缺少立创编号时，报告中的「搜索参考」链接仅打开立创商城按值和封装搜索，不会抓取商品信息。

包内文件名带 `bom` / `cpl`（或「物料」「坐标」）的 CSV 会自动识别，不用手动传参。

`.kicad_pcb` 直接导入是受限的 S-expression 子集。板框的直线、矩形和圆弧会参与近似几何，圆弧按端点近似，封装只读取常见 `at`、层、焊盘尺寸/钻孔和 reference/value，走线、过孔和 zone 多边形会转为内部 Gerber-like 图元。文本绘制、复杂图形、真实网络、填充优先级和全部 KiCad 语法不会完整复现。报告会标注“近似导入，建议仍导出Gerber复核”，最终仍应导出 Gerber 在 CAM 与嘉立创预览复核。

EasyEDA JSON 在 v1.4 暂不导入，因为不同版本导出结构差异较大，继续使用 EasyEDA 的 Gerber、BOM 和 CPL 导出流程。

钢网信息卡中的层面、开口数量和建议钢框尺寸均为近似计算。细间距时只给出半蚀刻提示，不会生成虚假的钢网制造参数。PWA 的 service worker 只在 HTTP(S) 页面注册，双击 `file://` 仍按普通离线 HTML 使用。

### 先拿样例试试

```bash
python examples/make_sample.py examples
python -m jlc_preflight check examples/sample_good.zip \
    --bom examples/sample_good_bom.csv --cpl examples/sample_good_cpl.csv   # 100 分
python -m jlc_preflight check examples/sample_broken.zip \
    --bom examples/sample_broken_bom.csv --cpl examples/sample_broken_cpl.csv # 25 分，缺板框/孔太小/BOM对不上
```

样例是合成数据（`examples/make_sample.py` 生成），不含任何真实设计。示例只用于展示检查、Gerber 裸板预览和报告流程，不代表任何真实板子。

KiCad 子集导入样例位于 `examples/sample_minimal.kicad_pcb`，可用 `python examples/make_kicad_sample.py` 重新生成。它是手写合成板，只覆盖本版解析器支持的基础图形。

## 工艺阈值来源

阈值按嘉立创公开工艺能力设置，来源：[嘉立创工艺能力页](https://www.jlc.com/portal/vtechnology.html)

- 层数 1–64 层
- 最小线宽/线距（1oz）：2 层板 0.10/0.10mm，多层板 0.09/0.09mm，BGA 局部 3mil
- 钻孔 0.15–6.3mm（2 层/多层）；0.1mm 微孔仅限 2–12 层且板厚 ≤1mm
- 最小过孔 0.15mm 内径 / 0.25mm 外径
- 最小板尺寸 3×3mm；最大约 560×460mm（HDI）
- 丝印线宽 ≥0.15mm、字高 ≥1mm（当前只做丝印压焊盘保守粗检，线宽/字高仍未自动测量）

注意：最细走线是按铜箔层最小圆形光圈的**估算**，区域填充、矩形光圈画的线测不到；板子尺寸按坐标范围推算，含线宽近似；**板子预览是近似 Gerber 几何渲染**（弧线按端点连线、光圈宏按外形框近似、元素超过约 6 万个时抽样；照片视图只是用户图片展示，不参与几何对齐）。v1.4 的阻焊颜色、表面处理色调、丝印避让和底面镜像用于阅读，不能替代 CAM 成品图；问题标记位置来自可定位的检查项，无法定位的项目不会伪造坐标。钻孔图表依赖 Excellon 文件中的刀具段和电镀标记，缺少标记时会如实显示未知或按文件名推断。测量吸附和板边尺寸使用解析后的坐标，异形板和弧线仍是近似值。**铜到边/孔到边按板框包围盒估算**（异形板为近似值）。几何 DRC 使用约 1mm 网格、0.5mm 搜索半径和去重后的候选对，边缘距离不超过 0.001mm 的相接图形会合并为同一连通分量，间距统计排除这些分量。候选对超过 200 万时才会采样并披露原因，阻焊/锐角/Via-in-pad/槽孔检查还受 250000 个网格索引条目、200000 个候选对和 60000 个浏览器图元上限约束，超过上限会抽样并在信息项披露。0.5mm 半径内没有独立图形对时返回未测状态。铺铜区域与走线的设计间隙单独跳过；阻焊桥仅用开窗包络近似，锐角/酸陷阱不含网络信息，铜箔窄颈只复用间距子集，Via-in-pad 依钢网/阻焊中心近似，槽孔/内部切口及板边金属化孔按包围盒推断。DFA 封装碰撞使用标称尺寸，采用 2mm 空间网格和 200000 个候选对上限，超过上限会抽样并披露。所有新 DRC/DFA 项目都是 advisory，不扣分。实际价格、SMT 贴装费和优惠券以嘉立创下单页实时报价及工程审核为准。它是下单前的快速体检，不替代 EDA DRC、阻抗计算器和嘉立创工程审核。

贴片方向 CSV 是社区经验表，不是嘉立创官方数据。角度建议和置信度只用于建立核对清单，必须在嘉立创 SMT 预览逐个确认，工具不会直接旋转或覆盖原 CPL。

阻抗卡使用 IPC-2141 风格微带线和边耦合差分近似，叠层中的介质厚度、Er 和铜厚都是公开常见参考值。它支持 50Ω 单端和 90/100Ω 差分的线宽反推，不能代替嘉立创阻抗计算器、实际压合叠层或下单页确认。

版本 diff 只在本机读取两个 ZIP 的元数据，比较层数、板框尺寸、钻孔数量和孔径分布，并按位号比较 BOM/CPL 的增删和值变化。它不做 Gerber 像素或完整拓扑差异判定，图形变化仍需在 EDA 或 CAM 预览中复核。

拼板限制也要提前说清楚：矩形板按板框尺寸阵列，异形板使用包围盒，邮票孔桥和 V-cut 线只是生成建议，嘉立创可能收拼板费且免费打样券通常不适用。V-cut 必须满足板厂的直线贯穿切割规则。生成 ZIP 后务必在嘉立创预览确认。

阻焊开窗只按可解析几何的包络近似检查阻焊桥 sliver，不代表真实阻焊扩展、网络关系或最终 CAM 结果。不同 EDA 导出的阻焊扩展和宏差异很大，结果只作 advisory 提示，请在 EDA 与嘉立创预览确认焊盘开窗。

## 常见问题

**文件会上传吗？**
不会。网页版是单个 HTML 文件，解压和检查都在浏览器本地完成；CLI 版纯本地 Python。断网也能用，这也是它和在线 DFM 工具最大的区别——打板文件不用传给任何第三方。

**和嘉立创官方 DFM / 工程审核有什么区别？**
官方 DFM 做的是生产级几何检查（线距、环宽、阻抗等），本工具不替代它。本工具查的是下单前最容易翻车的“打包与对齐”问题：文件齐不齐、层认没认对、钻孔孔径合不合规、BOM 和坐标文件位号对不对得上。先用它快速过一遍，再上传嘉立创走官方审核。

**支持哪些 EDA 导出的文件？**
立创EDA（EasyEDA/LCEDA，含下单包的 FlyingProbeTesting.json 识别）、KiCad（`*-F_Cu.gtl`、`*-Edge_Cuts.gm1`、`.pos` 坐标文件）、Altium（`.GTL/.GBL/.GKO` 等扩展名、Pick Place 报告）都认，图层识别优先用 Gerber X2 属性（%TF.FileFunction），没有 X2 时按文件名推断。BOM/CPL 支持中英文表头、CSV/XLSX（网页版暂只支持 CSV）、GBK 编码。CPL 坐标超出板框时会给出提醒，这通常是导出时原点或单位选错，修正后应重新导出 BOM/CPL 并再次检查。

**为什么我的板子分数低，但嘉立创审核通过了？**
评分是启发式的：必改 −15、警告 −5。底层无器件时缺底层钢网、立创EDA下单包无独立钻孔文件这类情况会扣分但不影响生产，报告里都写了原因。必改项为空就可以下单。

**最细走线是怎么估算的？**
取铜箔层里最小的圆形光圈直径。它测不到区域填充和矩形光圈画的线，线距也测不了，所以只作下限预警，不作工艺结论。

## 路线图

- [x] 裸板 Gerber 几何预览、可见铺铜、焊盘/丝印和问题标注
- [x] 铜到边 / 孔到边 / 板框闭合粗检 + 下单参数清单（此前版本）
- [x] 学生导出指南、新手词汇、免费打样范围和可复制群摘要（此前版本）
- [x] 本地下单包 zip、缺立创编号搜索参考、CPL 越界提醒、上次报告对比（此前版本）
- [ ] 丝印线宽/字高估算、阻焊开窗与焊盘对齐抽查
- [x] 自动拼板 Gerber/钻孔生成（矩形板；异形板按包围盒）
- [x] 焊接找位号、焊接清单与极性/IC 方向风险提示
- [x] 丝印压焊盘保守粗检（不参与评分扣分）
- [ ] 过孔内径/外径配对检查（钻孔 × 铜箔焊盘）
- [ ] KiCad / Altium 插件式一键导出+检查
- [ ] 英文 UI

## 开发

```bash
python -m unittest discover -s tests -v
```

建议的 GitHub topics：`pcb` `gerber` `jlcpcb` `eda` `dfm` `preflight` `kicad` `easyeda` `smt` `bom`

## English

**jlc-preflight v1.4.1** is a local-first pre-order checker for JLCPCB （嘉立创） PCB orders.
Drop in your Gerber zip (plus optional BOM / pick-and-place CSV) and get a rendered
a Gerber bare-board preview (with problem holes circled in red) and an optional user-provided board photo plus a 0–100 report card: layer
completeness, board outline, drill sizes, minimum trace width estimate,
copper/drill-to-edge clearance estimates, BOM↔CPL designator cross-checks, and a
copyable JLC order-parameter checklist and rough price ranges with explicit disclaimer, with thresholds from JLC's published
process capabilities. Everything runs locally — a single-file web page
(`docs/index.html`, works offline) or a zero-dependency Python CLI
(`python -m jlc_preflight check board.zip`). Your design files never leave your machine.
Not an official JLC tool; final review is JLC's engineering check.

The v1.4 viewer adds selectable solder-mask colors and ENIG/HASL/OSP tone hints,
mirrored bottom view, layer isolation, a two-point mm/mil ruler with center
snapping, an Excellon drill chart, fullscreen mode, numbered issue markers and
guided issue navigation. Gerber rendering and drill metadata remain approximate
and should be verified in the JLC preview.

## License

MIT

# 嘉立创打板前检查工具 jlc-preflight

面向国内大学生和研究生的 Gerber 下单前检查工具。将课程作业、电赛或毕设的压缩包拖入网页，即可查看板子预览、检查图层与板框、核对钻孔和线宽，并对 BOM 与坐标文件做交叉检查。报告以 0–100 分呈现，区分必改项和警告，并为每条问题说明原因、修改方式和验证步骤。

v1.1.0 保留自动拼板（邮票孔/V-cut）、焊接找位号、丝印压焊盘粗检、贴片方向风险清单和下单包等功能。网页和 CLI 都在本地运行，报告舞台展示用户数据生成的裸板 Gerber 预览，也支持添加用户自己的板子照片或 EDA 3D 截图作为实物图。照片只在浏览器本地处理，不会上传；找位号和问题位置只在 Gerber 预览中高亮。拼板结果必须在嘉立创预览确认，V-cut 需要满足直线贯穿切割规则，异形板按包围盒处理。

**隐私优先：文件不上传任何服务器。** 网页版是一个单文件 HTML，断网双击就能用；CLI 版使用 Python 标准库，无第三方依赖。

> 非嘉立创官方工具，最终以嘉立创工程审核为准。

## 更新记录

- **v1.1.0**：加入保守几何 DRC、CPL 方向修正建议、工艺边/工具孔/光学点/连接桥拼板选项、参考阻抗计算器和 Gerber 版本 diff。方向建议来自社区经验表，原 CPL 不会改写。
- **v0.9.0**：网页视觉设计与报告层级更新；保留原有检查、预览、拼板、找位号和下单包功能。

## 它查什么

| 类别 | 检查项 |
|---|---|
| 文件结构 | 子文件夹嵌套、同名重复、无关文件混入 |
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
| 几何 DRC（advisory） | 同层走线/焊盘间距、焊盘环宽、孔边到铜的近似实测，显示位置和采样披露；不影响分数 |
| SMT 方向建议 | SOT-23/SOT-223、QFN/QFP、SOIC、USB、LED、二极管、电解、晶振等经验角度和置信度 |
| 工程工具 | 工艺边、3.2mm NPTH 工具孔、1mm 铜光学点/2mm 阻焊窗、邮票孔连接桥；参考叠层阻抗和版本 diff |
| 实用工具 | 自动拼板、焊接找位号、按值+封装分组的焊接清单、极性/IC 方向风险 |
| 学生下单提示 | 免费打样尺寸/层数范围、优惠券提醒、SMT/手焊建议、5 片打样备件提示；缺立创编号给出立创商城搜索参考 |

评分：100 分起，必改项每项 −15，警告每项 −5。≥90 优秀可直接下单，75–89 基本可下单，60–74 建议修改，<60 先修问题。

检查完还会生成**嘉立创下单参数清单**：层数、板子尺寸、最小孔径、最小线宽（估算）、建议板厚、铜厚、表面处理、阻焊/丝印颜色、是否拼板、SMT 资料是否齐全——照着下单页逐项选即可（网页版一键复制，CLI 直接打印 / `--json` 输出）。报告附带 5 片 / 10 片的粗略费用区间和省钱建议，明确标注「估算，以嘉立创下单页实时报价为准」，不提供精确报价。

网页版还提供「整理下载下单包」。它在浏览器本地生成一个 zip，把原始 Gerber 归档、BOM、CPL 分别用清楚的中文文件名保存，并附上 `下单说明.txt`（检查清单、免费打样范围提示和问题摘要）。浏览器只生成下载文件，不会上传或改写原始设计。每次检查的分数、问题标题和时间可以选择保存在本机，用于下一次显示「对比上次」；不会保存 Gerber、BOM 或 CPL 内容，可随时清除历史。

## 免费打样范围提示

报告会单独检查板框推算的长宽和层数是否落在免费打样的尺寸范围内：FR-4、1–6 层，长和宽都不超过 100mm。超出时会显示超出的毫米数，并提示缩小到 10cm 内。它只代表尺寸/层数范围，**不承诺免费**。嘉立创规则可能变化，表面处理、优惠券类型和账户条件要在下单页确认。

按[嘉立创官网帮助页](https://www.jlc.com/portal/server_guide_65083.html)（2026-12-17 核对，以官网最新规则为准），每月有 2 张免费打样券，券有效期 30 天，免费券表面处理为 OSP。上月付费 PCB 订单少于 ¥20 时仅能使用 EDA 专用券，设计需为原生立创EDA；满足条件时才可能使用通用券。领取入口为 [嘉立创优惠券](https://www.jlc.com/coupons)。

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

也可以把仓库里的 `docs/index.html` 下载下来双击打开，断网可用。把 Gerber `.zip` 拖进去即可；BOM / 坐标 CSV 可以一起拖。没文件想先看效果，点「试试示例：好板 / 坏板」——示例板是合成几何数据，用于展示检查流程，不代表任何真实设计。可把 jpg/png/webp 板子照片或 EDA 3D 截图与 Gerber、BOM、CPL 一起拖入，也可在报告舞台点「添加板子照片」单独添加。照片不离开浏览器，可在实物图视图中适配显示、缩放/平移、旋转 90°、移除或更换；问题不会映射到未对齐的照片，找位号请在 Gerber 预览中使用。没有 Gerber 时可先存照片，页面会提示再拖入 Gerber。Gerber 预览支持滚轮缩放、拖拽平移、开关顶层/底层/丝印/钻孔/板框图层；小于 0.15mm 的问题孔会红圈脉冲标出，缺板框时板边是红色虚线。检查完点「导出报告海报 PNG」保存 1080×1350 分享图，有用户照片时使用该照片，没有照片或使用示例时只导出分数、指标和问题清单的干净版式，或点「整理下载下单包」得到本地 zip。

### 命令行版

需要 Python 3.10+，零第三方依赖：

```bash
python -m jlc_preflight check your-board.zip
python -m jlc_preflight check your-board.zip --bom bom.csv --cpl cpl.csv
python -m jlc_preflight check ./gerber-folder --html report.html
python -m jlc_preflight panel your-board.zip --panel 2x2 --panel-gap 2 --panel-style mousebite -o panel.zip
python -m jlc_preflight panel your-board.zip --panel 2x2 --panel-rails --panel-tool-holes --panel-fiducials -o panel-rails.zip
python -m jlc_preflight impedance --stackup 4layer_1.6mm --width 0.2 --target 50
python -m jlc_preflight diff old.zip new.zip --json
python -m jlc_preflight check your-board.zip --json   # 适合脚本/CI，有必改项时退出码为 1
python -m jlc_preflight check your-board.zip --bom bom.csv --cpl cpl.csv --pack order-package.zip
```

`--pack` 会把原始 Gerber、BOM、CPL 和带检查摘要的 `下单说明.txt` 整理到一个 zip。它使用 Python 标准库生成，文件仍只在本机处理。BOM 缺少立创编号时，报告中的「搜索参考」链接仅打开立创商城按值和封装搜索，不会抓取商品信息。

包内文件名带 `bom` / `cpl`（或「物料」「坐标」）的 CSV 会自动识别，不用手动传参。

### 先拿样例试试

```bash
python examples/make_sample.py examples
python -m jlc_preflight check examples/sample_good.zip \
    --bom examples/sample_good_bom.csv --cpl examples/sample_good_cpl.csv   # 100 分
python -m jlc_preflight check examples/sample_broken.zip \
    --bom examples/sample_broken_bom.csv --cpl examples/sample_broken_cpl.csv # 25 分，缺板框/孔太小/BOM对不上
```

样例是合成数据（`examples/make_sample.py` 生成），不含任何真实设计。示例只用于展示检查、Gerber 裸板预览和报告流程，不代表任何真实板子。

## 工艺阈值来源

阈值按嘉立创公开工艺能力设置，来源：[嘉立创工艺能力页](https://www.jlc.com/portal/vtechnology.html)

- 层数 1–64 层
- 最小线宽/线距（1oz）：2 层板 0.10/0.10mm，多层板 0.09/0.09mm，BGA 局部 3mil
- 钻孔 0.15–6.3mm（2 层/多层）；0.1mm 微孔仅限 2–12 层且板厚 ≤1mm
- 最小过孔 0.15mm 内径 / 0.25mm 外径
- 最小板尺寸 3×3mm；最大约 560×460mm（HDI）
- 丝印线宽 ≥0.15mm、字高 ≥1mm（当前只做丝印压焊盘保守粗检，线宽/字高仍未自动测量）

注意：最细走线是按铜箔层最小圆形光圈的**估算**，区域填充、矩形光圈画的线测不到；板子尺寸按坐标范围推算，含线宽近似；**板子预览是近似 Gerber 几何渲染**（弧线按端点连线、光圈宏按外形框近似、元素超过约 6 万个时抽样；照片视图只是用户图片展示，不参与几何对齐），**铜到边/孔到边按板框包围盒估算**（异形板为近似值）。几何 DRC 使用约 1mm 网格、0.5mm 搜索半径和去重后的候选对，边缘距离不超过 0.001mm 的相接图形会合并为同一连通分量，间距统计排除这些分量。候选对超过 200 万时才会采样并披露原因，0.5mm 半径内没有独立图形对时返回未测状态。铺铜区域与走线的设计间隙单独跳过，阻焊桥 sliver 当前不做。所有新 DRC 项目都是 advisory，不扣分。实际价格、SMT 贴装费和优惠券以嘉立创下单页实时报价及工程审核为准。它是下单前的快速体检，不替代 EDA DRC、阻抗计算器和嘉立创工程审核。

贴片方向 CSV 是社区经验表，不是嘉立创官方数据。角度建议和置信度只用于建立核对清单，必须在嘉立创 SMT 预览逐个确认，工具不会直接旋转或覆盖原 CPL。

阻抗卡使用 IPC-2141 风格微带线和边耦合差分近似，叠层中的介质厚度、Er 和铜厚都是公开常见参考值。它支持 50Ω 单端和 90/100Ω 差分的线宽反推，不能代替嘉立创阻抗计算器、实际压合叠层或下单页确认。

版本 diff 只在本机读取两个 ZIP 的元数据，比较层数、板框尺寸、钻孔数量和孔径分布，并按位号比较 BOM/CPL 的增删和值变化。它不做 Gerber 像素或完整拓扑差异判定，图形变化仍需在 EDA 或 CAM 预览中复核。

拼板限制也要提前说清楚：矩形板按板框尺寸阵列，异形板使用包围盒，邮票孔桥和 V-cut 线只是生成建议，嘉立创可能收拼板费且免费打样券通常不适用。V-cut 必须满足板厂的直线贯穿切割规则。生成 ZIP 后务必在嘉立创预览确认。

阻焊开窗没有纳入自动结论。不同 EDA 导出的阻焊扩展和宏差异很大，当前版本选择不输出容易误报的“通过/失败”，请在 EDA 与嘉立创预览确认焊盘开窗。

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

**jlc-preflight v1.1.0** is a local-first pre-order checker for JLCPCB （嘉立创） PCB orders.
Drop in your Gerber zip (plus optional BOM / pick-and-place CSV) and get a rendered
a Gerber bare-board preview (with problem holes circled in red) and an optional user-provided board photo plus a 0–100 report card: layer
completeness, board outline, drill sizes, minimum trace width estimate,
copper/drill-to-edge clearance estimates, BOM↔CPL designator cross-checks, and a
copyable JLC order-parameter checklist and rough price ranges with explicit disclaimer, with thresholds from JLC's published
process capabilities. Everything runs locally — a single-file web page
(`docs/index.html`, works offline) or a zero-dependency Python CLI
(`python -m jlc_preflight check board.zip`). Your design files never leave your machine.
Not an official JLC tool; final review is JLC's engineering check.

## License

MIT

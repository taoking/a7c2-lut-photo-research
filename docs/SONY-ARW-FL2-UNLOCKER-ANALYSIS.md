# sony-arw-fl2-unlocker 源码分析与借鉴建议

后续更新：本页保留11月2日固定提交的历史审阅；新版已增加RAW／JPEG网页渲染，751K参考项目也已更名。当前进度及本轮实际核对范围见[11月13日报告](UPSTREAM-ANALYSIS-2026-11-13.md)，不要把下文旧版网页能力描述当作最新状态。

日期：2026-11-02。分析对象为 [fwindpeak/sony-arw-fl2-unlocker](https://github.com/fwindpeak/sony-arw-fl2-unlocker)，完整克隆后固定在 `9145c3ea34714f18fc8f61506c6139d213b6e387`（最新提交日期2026-10-26）。本项目比较基线为 `6c7011dd12c1d3530a55f5657d6872c70de9a6c1` 加本轮开始时已有的未提交工作区。

**结论：适合作为机外RAW研究线索和测试素材来源，不宜直接接入当前机内安装链。最值得进一步审阅的是其引用的 `751K/sony-a7m5-looks` 渲染与标定研究。** 本轮不修改运行代码、固定依赖、Astia25%槽1目标包或J5验收状态。

## 1. 它实际做什么

这里的“解锁”是修改电脑上的ARW文件，使后期软件读取替换后的Creative Look参数；没有USB通信、相机固件安装、机身菜单解锁或恢复流程。

| 路径 | 固定提交中的实现 | 不能据此推导的能力 |
| --- | --- | --- |
| Python ARW工具 | 解密SR2SubIFD，导出3110字节外观块；将FL2/FL3写进原BW/Sepia槽；修改默认外观、可选机型字符串和默认白平衡增益；输出ARW | 不增加机身外观，不使相机生成新的风格JPEG；替换两槽，不是保留12种外观的扩容 |
| React网页 | 在浏览器内存中执行同类ARW修改、展示内嵌JPEG、下载ARW或ZIP | 展示的是原内嵌JPEG，代码没有重新显影RAW；不能拿缩略图验收注入后的色彩 |
| 当前CUBE导出器 | 解码随仓库附带的751K Camera Raw XMP RGBTable，再做ST灰阶反查和33³重采样 | 当前版本不再从前述3110字节BIN生成CUBE；它是另一条输入链 |
| RapidRAW包 | 预设JSON引用CUBE，安装器向本机应用目录复制文件 | 不参与相机写入；交付目录另有缺失，见下文 |
| Agent Skill安装器 | 将脚本/预设安装到Agent目录 | 只是包装方式，不提高解析可靠性或色彩验证等级；本轮未安装 |

源码：[ARW处理](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/9145c3ea34714f18fc8f61506c6139d213b6e387/scripts/camouf_arw.py)、[网页调用](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/9145c3ea34714f18fc8f61506c6139d213b6e387/web/src/App.jsx)、[预览提取](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/9145c3ea34714f18fc8f61506c6139d213b6e387/web/src/core/previewExtractor.js)、[CUBE导出器](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/9145c3ea34714f18fc8f61506c6139d213b6e387/export_lut_cube.py)。

正常路径是：寻找SR2位置→XOR解密→复制外观块并重定位指针→可选改白平衡/默认外观→重新加密→写出新文件。保持文件长度和原位偏移的思路有用，但实现中没有完整验证RAW像素区、全部目录/指针和非目标字节保持不变。

“3110字节真3D-LUT”应谨慎理解：其读取的是带114项IFD条目、曲线/矩阵/参数的外观块，不是标准规则RGB网格。751K的[结构化读取器](https://github.com/751K/sony-a7m5-looks/blob/1f444be955e0a85812a63c05cca469b5dac70238/sonylook/arw_looks.py)通过`0x74c0`外观目录和`0x7770`名称读取参数；其[管线研究](https://github.com/751K/sony-a7m5-looks/blob/1f444be955e0a85812a63c05cca469b5dac70238/docs/pipeline.md)另列独立3DLut阶段，默认关闭、构建链仍未完成。**ARW携带外观参数、机外可离散成CUBE、机内支持任意CUBE执行，是三个不同命题。**

## 2. 本轮确认的问题

以下“复现”均使用自制字节数组或仓库公开预设，不是用户照片，不是相机实验。它证明实现接受/修改了哪些输入，不证明真实照片出现相同故障的概率。

### A. 文件保留与解析问题：不宜直接批量处理唯一原片

| 问题 | 源码与本轮证据 | 对接时的处理原则 |
| --- | --- | --- |
| 找不到目录也使用固定位置 | `find_sr2_subifd`失败返回65826/35526，密钥始终为`0x44332211`。200000字节、无TIFF头也无SR2目录的自制文件仍被写出，`inspect`打印成功，长度不变 | 真正遍历TIFF目录，读取`0x7221`密钥；缺失、截断、歧义直接拒绝 |
| 目标槽位固定 | 写入29306、32416，假设3110字节和固定名称位置；没有核对实际外观目录、目标原值或机型/格式兼容清单 | 按目录和字段结构定位；精确来源、原值及目标作用域校验 |
| 缺预设静默降级为改名 | Python指定不存在的FL2/FL3文件时，复制16866处旧FL并命名为FL2/FL3；合成解密后确认这就是旧FL重定位副本 | 缺失或错误长度/摘要的预设拒绝，不能以名称替代内容 |
| 重定位混淆数值与指针 | 只要IFD值落入原地址范围就重定位，不检查`type × count > 4`。自制内联LONG数值100020被改成95152 | 区分内联标量/外置值，核验全部类型、长度和地址范围 |
| 白平衡全文件扫描 | 默认所谓“-400K”实际是R×0.932、B×1.072，未按当前色温和机型模型换算。扫描整个原文件，连类型999的伪条目也会改写SR2以外的指定字节 | 不自动改WB；修改必须基于已解析字段、明确作用域和可复核含义 |
| 重复处理继续偏色 | 自制WB的R/B从2000/2000变为1864/2144，再变为1737/2298 | 识别处理来源和已处理状态；不能把重跑视为幂等操作 |
| 输出可覆盖输入 | `process_file`直接以`wb`打开目标，不拒绝同一路径/既有目标。合成同路径文件被覆盖 | 新输出、路径别名拒绝、临时写入/独立读回；原片不可覆盖 |
| 检查器不能承担验收 | 主要凭槽位名和单个矩阵值判断；小型无效文件虽报告无法定位，`inspect`CLI仍退出0 | 状态与退出码一致；独立验证结构、作用域、原片和目标摘要 |

关键位置：[定位与兜底，第91行](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/9145c3ea34714f18fc8f61506c6139d213b6e387/scripts/camouf_arw.py#L91)、[重定位，第283行](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/9145c3ea34714f18fc8f61506c6139d213b6e387/scripts/camouf_arw.py#L283)、[WB扫描，第316行](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/9145c3ea34714f18fc8f61506c6139d213b6e387/scripts/camouf_arw.py#L316)、[注入与缺失降级，第358行](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/9145c3ea34714f18fc8f61506c6139d213b6e387/scripts/camouf_arw.py#L358)、[写文件，第404行](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/9145c3ea34714f18fc8f61506c6139d213b6e387/scripts/camouf_arw.py#L404)。

此外，机型处理只搜索`ILCE-7CM2`字符串，没有同步解析SonyModelID等相关字段，不能把改变字符串当作传感器标定迁移。默认`balanced`预设已经改变矩阵，`factory`模式仍默认执行WB补偿；所以“原厂”“标定完全不变”与默认行为不一致。网页与Python的同一factory/关闭WB合成案例字节一致，但舍入方式不同：WB输入R=1125时，Python得到1048，JavaScript得到1049，不能宣称所有输入逐字节相同。

### B. CUBE的“零白平衡误差”不是准确性证明

当前导出器有两步关键处理：

1. 只取ST表中性轴的R通道，建立一维反查；对任意输入RGB三个通道分别应用。完整ST含跨通道矩阵和非线性色彩映射，一维灰阶反查不等于完整三维逆变换。
2. 对所有灰轴网格点，先求目标外观RGB均值，再强制`R = G = B`，最后测这三者的差值。“零误差”是赋值方式保证的，不是相对Sony原始输出的独立误差。

本轮直接解码12份64³ XMP，检查24份33³ CUBE，并从公开XMP逐字节重建了`Sony_FL2.cube`，确认讨论的是仓库实际产物。数值检查：

| 检查 | 实际结果 | 含义 |
| --- | --- | --- |
| Sepia在输入灰阶0.5对应的源表灰轴采样 | RGB约`(0.595394, 0.467200, 0.428767)` | 源表有明显褐色倾向 |
| 导出的Sepia CUBE同一灰阶节点 | RGB=`(0.497120, 0.497120, 0.497120)` | 原有着色被强制抹去；不足以称为100%还原 |
| `Sony_STANDARD.cube`相对恒等RGB网格 | 全33³网格通道平均绝对差0.126473，最大通道差0.619398 | 若将其解释为“ST输入→ST输出”，并不成立；不能直接当我们的ST域桥接 |

最后一项只是**全立方体数学检查**，不是照片平均误差，也不是某种真实RAW输入下的质量结论。其意义是阻止把该CUBE随意贴上本项目所需的ST输入标签。灰轴强制中性还可能使有意偏暖/冷的风格失真；本轮没有进行连续性或真实观感评估。

原始XMP的输入是经过Camera Raw编码后的坐标，751K通过宿主标定构造逆编码，再求外观输出；这份导出器新增的灰轴反查并未继承完整输入关系。[导出器第165行](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/9145c3ea34714f18fc8f61506c6139d213b6e387/export_lut_cube.py#L165)与[原始Camera Raw构建器](https://github.com/751K/sony-a7m5-looks/blob/1f444be955e0a85812a63c05cca469b5dac70238/camera_raw/acr_look.py)支持这一判断。

### C. 交付与验证缺口

- README仍给出`python scripts/export_lut_cube.py presets/ -o luts/ --size 33`，但当前脚本要求XMP目录。本轮等价命令退出1，找不到ST基准。显式传入`presets/camera_raw/`的目录转换成功。`scripts/`副本默认还会寻找不存在的`scripts/presets/camera_raw/`；单XMP输入的ST回退也依赖脚本目录或作者的临时路径。
- ARW工具可只依赖Python标准库，当前CUBE导出明确导入NumPy，因此“零依赖”不适用于全部功能。
- RapidRAW安装器寻找`rapidraw/luts/`，固定提交只有根目录`luts/`，直接安装会复制0份LUT；尚需生成/补齐包。另一个转换脚本依赖外部临时克隆路径并会同步用户应用目录，本轮未执行这类脚本。
- 105份受跟踪文件中未见自动测试套件或真实ARW验收样本；13次提交，查询时GitHub Releases和全状态Issues列表均为空。唯一工作流负责网页构建/部署，没有色彩、格式兼容或原片保留测试。空Issue列表不表示没有问题。
- 网页本地处理架构可借鉴；源代码处理链未见照片上传调用。但未进行浏览器网络审计、内存上限测试或大批量测试，不能沿用“绝对隐私安全”“20毫秒”等保证。处理仍会读取整张RAW，并保留输出和ZIP所需内存。

来源：[RapidRAW安装器](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/9145c3ea34714f18fc8f61506c6139d213b6e387/rapidraw/install_to_rapidraw.py#L16)、[项目README](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/9145c3ea34714f18fc8f61506c6139d213b6e387/README.md)、[网页依赖](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/9145c3ea34714f18fc8f61506c6139d213b6e387/web/package.json)。

## 3. 对我们开发的具体意义

| 我们的工作 | 可借鉴之处 | 判断 |
| --- | --- | --- |
| 当前J5：Astia25%槽1执行器、写前核对、恢复准备 | 该项目没有设备事务/恢复实现 | **不能缩短这些关键缺口；继续现有主线** |
| N2机外参考及拟合 | XMP来源、明确输入域、独立渲染参考可扩展素材接入 | 值得研究；不能直接导入其CUBE并宣称Sony ST兼容 |
| J7摄影验收 | ARW可携带外观参数；可研究把照片参数与机内目标/实际JPEG作独立比对 | 有价值的新增证据渠道，待确认A7C II与自定义槽实际序列化行为 |
| 色彩模型与误差定位 | 751K按矩阵、曲线、色度、褪色、空间处理分阶段建模 | 可帮助判断误差来自输入桥接、单表表达能力还是摄影/显影设置 |
| 用户体验 | 本地文件选择、批处理、槽位状态、输出下载 | 后续可用；当前不是J5阻塞，不为此改做网页项目 |
| 任意3D LUT机内照片直出 | ARW参数移植和机外64³表没有提供机内执行/完整JPEG消费证据 | **不推进M3/M4，不改变现有验证边界** |

本项目原生拟合输出为`5×9×9×3 = 1215`字节、每系数`[-64,63]`的受限修正表；目标项目的3110字节IFD块及64³/33³ RGB表既不是同一格式，也不是同一执行阶段。[本地原生实现](../lutphoto/_vendor/sonylooks/native.py)和[DCP参考约定](DCP-REFERENCE-OFFLINE.md)必须保留。Astia完整强度未达当前门槛、25%版通过暂定模型的已有结论，不会因出现另一种LUT文件而改变。

### 建议的借鉴顺序

**优先级1：保留当前J5执行路径，补充摄影验收设计。** 继续已选Astia25%真实包的实际执行器、阶段读回与恢复审阅。摄影标准中明确区分机内JPEG、Sony Edit导出、其他软件显影与原内嵌预览，冻结白平衡、曝光、褪色/清晰度和色彩空间；复用[现有摄影工作表](PHOTO-ACCEPTANCE-CHECKLIST.md)，不新增通用框架。

**优先级2：若单独开展RAW研究，先做有界只读提取。** 借鉴751K的真实目录链：IFD0→DNGPrivateData→SR2位置/长度/密钥→`0x74c0`外观目录→`0x7770`名称和类型化参数。增加长度、条目数、重复/重叠指针、外置值范围和预算检查；输出只保留去身份的字段摘要/哈希。先在合成数据和经授权的照片副本上验证，不移植当前解锁器的写入逻辑。

**优先级3：审阅并复现751K参考渲染，作为机外对照。** 对A7C II选定格式/样本先验证解析和Sony Edit配对；固定Edit版本、外观参数、输入域与来源，不使用A7M5的标定冒充本人机身。用灰阶、肤色、饱和色和高光的独立样本定位误差，再决定是否扩展当前单表模型。该工作可帮助之后的模型研究，但不应成为当前单槽首次验证的新前置工程。

**暂不做：** 全套ARW注入集成、默认WB修正、替换已选Astia包、直接使用未校准的CUBE、迁移相机写入边界或宣称多机型支持。本轮只给出建议，没有实施这些功能。

## 4. 为什么751K更值得继续看，以及它的边界

本轮追溯的固定来源为`751K/sony-a7m5-looks@1f444be955e0a85812a63c05cca469b5dac70238`。它将Creative Look拆为多个颜色阶段，区分宿主输入编码和输出色域，并提供结构化ARW读取、渲染实现、合成色卡及比较方法；比“复制块后检查名字”更适合建立可复核的颜色模型。

它的README报告了有限样本的Sony Edit对照，并明确机型、软件版本、空间处理和未验证外观的范围；部分模拟器验证脚本和证据文件不在公开仓库。本轮只读源码/文档，没有重跑真实Edit、完整RAW解码或作者的模拟器检查。其A7M5结果不代表A7C II机内JPEG，尤其Sony Edit与相机默认褪色可能不同；仍需我们自己的配对验证。[来源与覆盖范围](https://github.com/751K/sony-a7m5-looks/blob/1f444be955e0a85812a63c05cca469b5dac70238/README.md)、[管线与未公开证据说明](https://github.com/751K/sony-a7m5-looks/blob/1f444be955e0a85812a63c05cca469b5dac70238/docs/pipeline.md)。

两仓库代码声明MIT；751K另外明确配置文件中Sony外观参数、Adobe矩阵等第三方数据不由其MIT授权。后续若复用，应保留两级来源、版权和固定摘要，单独审阅素材使用范围；本轮没有将BIN、XMP、DCP、CUBE或其衍生文件加入本项目公开目录。[目标许可](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/9145c3ea34714f18fc8f61506c6139d213b6e387/LICENSE)、[751K许可说明](https://github.com/751K/sony-a7m5-looks/blob/1f444be955e0a85812a63c05cca469b5dac70238/README.md#license)。

## 5. 本轮检查与交付

本机复核材料在忽略目录`research/output/arw-unlocker-analysis-20261102/`，含合成输入、审计脚本、结果JSON和公开来源快照；不包含用户照片或相机材料。公开仓库只新增本报告并追加`plan.md`记录。目标项目保留为仓库外独立克隆。

环境：Python 3.14.6、NumPy 2.5.4（复用本项目已有环境），Node v26.10.0。以下`UNLOCKER`指本轮独立克隆路径，不是相机目录。

| 实际命令/检查 | 结果 |
| --- | --- |
| `git clone https://github.com/fwindpeak/sony-arw-fl2-unlocker.git <独立目录>`，随后`git rev-parse HEAD` | 成功，固定9145c3e完整提交；未checkout或修改本项目现有分支 |
| `python3 -B -`（内联AST与重复源码摘要检查） | 8份Python源码语法通过；两份Python入口、两份导出器及三份JS核心分别字节一致 |
| `node --check web/src/core/camoufArw.js`、`node --check web/src/core/previewExtractor.js` | 均退出0 |
| `.venv/bin/python -B research/output/arw-unlocker-analysis-20261102/audit.py "$UNLOCKER"` | 退出0；复现上述解析、WB、指针、覆盖、退出码问题；检查12份XMP、24份CUBE；FL2 CUBE逐字节重建一致 |
| `.venv/bin/python -B -`（只执行已审阅的独立SR2解密函数作比较） | 4种密钥×6种长度共24组，与751K实现一致；不等于真实ARW解析/渲染通过 |
| 审计脚本内调用README导出命令，输出改为新临时目录 | 预期复现失败，退出1：找不到ST基准 |
| 审计脚本内调用根导出器，显式XMP目录和`--size 5` | 退出0，24份小网格输出，避免覆盖仓库资产 |
| 目标克隆`web/`内`npm ci --ignore-scripts --no-audit --no-fund` | 退出0，安装40个包；仅该克隆的忽略目录，没有改全局环境或本项目依赖 |
| 目标克隆`web/`内`npm run build` | 退出0，Vite 8.3.4生产构建通过；未启动网页或做浏览器端验收 |
| 目标克隆`web/`内`npm run lint` | 退出0，10条警告：9条未使用变量/导入、1条React Hook依赖遗漏；未修改目标源码 |
| `python3 -B -`（文档链接/格式/公开路径及原工作区摘要核对）、`git diff --check` | 通过；本轮开始已有371份公开文件，除追加的plan外370份保持原字节；新报告独立检查 |
| 目标克隆`git status --short`及`git diff --check` | 均无输出，受跟踪内容未变；依赖与构建产物在忽略目录 |

未运行Skill或RapidRAW安装器，未处理真实ARW、启动Sony Edit或访问USB；没有相机写入/恢复/色彩实拍结论，也未重复运行无关的本项目全量测试。未提交或推送。

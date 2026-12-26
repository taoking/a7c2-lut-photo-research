# J5：单槽导入的离线准备

更新2026-11-01。**J5仍未通过；本文记录最初离线准备，当时没有真实机身目标包。后续包已完成，见下段；没有相机操作或实际恢复。** 用户要求休息期间推进电脑端工作，并指定先查找上游的富士、理光风格。成果、输入选择和设备前置分开记录；接续入口为[HANDOFF](../research/HANDOFF.md)。

后续已完成[DCP参考接入](DCP-REFERENCE-OFFLINE.md)：可用显式模型/曝光转换DCP外观并重新拟合。Astia/GR正片完整强度未达本次拟合门槛，25%/10%混合版本通过暂定模型检查；用户随后已选Astia 25%、自定义槽1、显示名Astia25%，[真实目标/逆向包](J5-SELECTED-SLOT.md)也已生成并独立重验。下文“尚未接入”保留首次素材调查的当时状态，最新实现和剩余路线以上述新报告及HANDOFF为准，完整A7Look仍未接入。

## 本次已经关闭的缺口

1. 发现并修正真实规模设置投影无法装入单槽包的问题。`slotbundle`保存RAM/保存态各自before/target/inverse六份投影，含reset和容量；官方2.01模板需要4,686,954字节，超过原4MiB限制。仅该固定文件改为8MiB；通用JSON仍4MiB，整包仍512MiB，150文件清单、锁、原值和完整重建比较保持。
2. 使用完整官方原厂AP/CP、官方设置模板和68份官方资源，配合明确标记的自制诊断风格，实际通过生产固定来源策略、单槽包保存及独立重开、设置方案/逆向、两类worker临时编译和ELF/ABI检查。没有覆盖固定哈希或使用测试策略替换生产策略。
3. `settingsplan classify`新增已有RAM/保存快照的原值/目标值/已知混合分类。它复用冻结包、九项描述符及原保留检查；未知值、字段缺失、reset/属性/容量变化、未选字段或保护CP变化继续拒绝。分类没有设备接口，不生成续写方案、不推进相机状态。
4. 查明上游18个原DCP和15组DCP/A7Look配对素材，已下载独立素材包并校验，见下节；没有把测试风格或上游默认槽号当作用户选择。

本机新证据目录为`research/output/j5-offline-preparation-20261101/`。`official-template-integration.private.json`记录模板整合结果，**不是本人机身材料验证**。模板测试的槽1/名称仅供测试，临时包、目标程序、资源和模块已删除；没有可交给相机运行的本次目标包。官方输入指纹及元数据前后不变。程序64个窗口，编译文件22,496字节；名称模块22,280字节。模块加载虚拟范围分别296,240/825,736字节，文件小于64KiB不能证明实际加载器的内存与生命周期兼容。

J4材料仍在原管理员目录，本次普通用户上下文对目录及回执`stat`得到PermissionError。没有修改权限、打开sudo终端、重跑J3/J4入口，不能据此说材料丢失。待具体风格/格式路线确定后，一次准备新的电脑文件操作，保留原材料和旧回执。

## 已找到的上游富士、理光风格

本次查询直接上游QAQLeonard仓库，固定所读main为[`ef7db116`](https://github.com/QAQLeonard/a7c2-fl23-research/tree/ef7db116e13e37be91e9af20360dc9bba8d64a9b)。[默认六款源码](https://github.com/QAQLeonard/a7c2-fl23-research/blob/ef7db116e13e37be91e9af20360dc9bba8d64a9b/src/desktopapp/presets.py)列Classic Negative、Classic Chrome、Nostalgic Negative、Astia、GR正片和GR负片；这些槽1–6只是上游默认配置，本项目仍只选一个槽。

| 素材组 | 已核实的风格 |
| --- | --- |
| 富士11款 | Astia、Bleach Bypass、Classic Chrome、Classic Negative、Eterna、Nostalgic Negative、Pro Neg Hi、Pro Neg Std、Provia、Reala Ace、Velvia |
| 理光彩色4款 | GR Positive Film、GR Negative Film、GR Standard、GR Vivid |
| 理光黑白3款 | Hard Monotone、Monotone、Soft Monotone：原DCP包有，3.0.3配对库因独立预测误差未达其黑白收录标准而排除 |

依据：[18款清单](https://github.com/QAQLeonard/a7c2-fl23-research/blob/ef7db116e13e37be91e9af20360dc9bba8d64a9b/docs/profiles/manifest.json)、[配对库规则](https://github.com/QAQLeonard/a7c2-fl23-research/blob/ef7db116e13e37be91e9af20360dc9bba8d64a9b/dev/desktop/profilepack.py)及实际下载包内catalog。上游的预测误差不是本机实拍证据，15组的`physical_color_accuracy_verified`均为false。

已保存到忽略目录`research/materials/upstream-looks-20261101/`，仅下载素材，没有下载或运行安装器：

| 发布素材 | 实测大小 | SHA-256 |
| --- | --- | --- |
| [v2.1原DCP包](https://github.com/QAQLeonard/a7c2-fl23-research/releases/download/v2.1/a7c2-dcp-profiles-2026-10-18.zip) | 3,119,249字节 | `ac713845da8b9b1ec543ebee9693896c0ea54d4ec743f5790226a3477a9f4e3b` |
| [3.0.3独立外观与DCP包](https://github.com/QAQLeonard/a7c2-fl23-research/releases/download/v3.0.3/A7C2-Looks-and-DCP-3.0.3.zip) | 10,715,778字节 | `262adab37aef426e13bd25b3bbbb1d90e180acacb2e3ee3fa79011f2f91559a4` |

两个包均匹配GitHub Release记录的大小/摘要；v2.1包18个原DCP逐个匹配随包manifest；3.0.3的15组配对DCP逐字节匹配各自A7Look内嵌DCP，均为ILCE-7CM2/2.01，1215字节表的编码范围检查通过。检查器只读取ZIP/JSON/base64，没有执行上游Python或二进制。原DCP包与3.0.3配对文件并非同一组字节，不用同名或风格名替代内容指纹。

**尚不能直接导入这些A7Look。** 本地当前只接入CUBE→1215字节原生表。实际15个A7Look都另含`a7c2-native-photo-relative/1`的曲线、矩阵和色度增量；只抽取同长度色表会丢失共同拟合的其他阶段，不能声称保留该风格。DCP也不是CUBE，不能改后缀或伪造candidate通过检查。上游[格式说明](https://github.com/QAQLeonard/a7c2-fl23-research/blob/ef7db116e13e37be91e9af20360dc9bba8d64a9b/docs/zh-CN/lut-formats.md)确认两种来源及照片ST输入的区别。

接续先对**一种**风格审阅本地接入路线：固定v2.1 DCP参考渲染→明确域的CUBE/本地重新拟合，或另行完整审阅A7Look多阶段实现；两者不能混成已兼容。没有更换现有v2.1锁、安装器或程序身份规则。为了先利用已有上游同版本单槽记录，可优先比较Astia和GR Positive Film；这只是候选审阅顺序，不是用户选择或本机安全/色彩推荐。[v2.1发布证据](https://github.com/QAQLeonard/a7c2-fl23-research/releases/tag/v2.1)仅覆盖作者一台Windows机身的对应导入，本项目Mac首装和恢复仍未证。

保留QAQLeonard、门萨特里顿/MTriton、爸总林先森及原素材署名。旧包包含CC BY-NC-SA/Adobe元数据，所读main的[许可说明](https://github.com/QAQLeonard/a7c2-fl23-research/blob/ef7db116e13e37be91e9af20360dc9bba8d64a9b/docs/zh-CN/notices.md)另声明作者授权的MIT素材范围；本次保留两版原文和来源，不重标许可、不公开再分发素材。

## 固定v2.1执行路径审阅

本次核验原归档和26个审计成员，并按worker及backup-loader锁补查共22个不同成员。以下行号为固定`7e54d60b`源文件；只读源码，没有运行归档Python。它们是后续实际执行器的对接依据，**当前本地仍没有完整写入执行器**。

| 动作 | 固定来源及本地入口 | 接入条件/缺口 |
| --- | --- | --- |
| 连接、认证、退出 | 本地`captureprobe/capturefull/captureowned`已有一次采集实测 | 可复用独占、同端口、精确J1四端点和健康退出；`captureprotocol`仅固定读取，不能直接让它接任意写请求 |
| 程序/名称编译 | `nativebuild.py`；本地`programworker/nameworker/workercontracts` | 已有绑定与临时编译；尚缺真实作业的受控产物保存、部署和调用证据 |
| 单次模块调用 | `devicesession.py:105–139` | 检查临时文件和preload冲突→记录意图→上传stage/读回→request/读回→持久记录调用意图→写libJit触发→保存报告→核验→核对内容后清理；任一未知停止，不能照搬一个try/finally盲删 |
| 独立AP/CP角色比对 | `app.py:81–96`、`transport.py:208–210`、`sony.py:1038–1051` | AP用readBackup；CP另用`0x603/0x40`及`key,1`，不能拿AP读取冒充CP。旧cp_read白名单只含旧FL23两项；本项目四个保护单元的完整受限读取尚需对接/审阅和实测 |
| 九项设置写入/保存 | `devicejob.py:145–179`、`devicesession.py:93–102` | 对照快照独立读每项原值→仅实际变化项写入及读回→有必要才saveBackup(02cf)→重取RAM/保存态并核对保留范围；保存前防止持久化其他未保存配方 |
| 名称/程序顺序 | `devicejob.py:191–203`；本地`settingsplan._chain` | 名称1依赖源AP，完整68资源读回后再程序1及完整AP/CP读回；设置必须在目标程序状态处理 |
| WBI与冷启动 | `devicejob.py:180–190,247–278` | runtime/boot身份、后端`*wbi4`、模式2/0及固定WBI资产须单独绑定和审阅；不能只搬旧FL23模块或根据亮屏判断。冷启动需本人完成并核对新boot身份 |
| 恢复/清理 | `devicejob.py:281–452`，`names.c:117–217` | 正常逆向为设置→程序2→完整源读回→名称2→68原资源读回→重载/冷启动；名称3仅在目标AP及拍摄验收后处理备份。名称2有固定源哈希校验的重建分支，但不是任意未知状态可恢复的保证 |

设置直接读写、临时部署/触发/删除的请求/响应分类、整体预算及持久事件记录仍需接入实际SDK；目前不生成设备启动器。不能把`customhost`误认为设备控制器：它只检查主机编译器与ELF。也不能用`customjournal.simulate`的记录代替真实调用记录。

## 恢复判定与现场收口

下表是审阅要求，不是可以执行的恢复命令。每次均需同一受控会话中取得机身身份、完整程序/68资源/快照、原始报告及有顺序的持久事件；本地文件分类本身不证明来源、新鲜度、稳定性或是否已经执行。

| 观察到的组合 | 可审阅的下一步 |
| --- | --- |
| 源程序＋原资源＋源设置 | 仅证明所列范围匹配源；还要检查临时状态、会话结果和退出，不能自动认定从未写入 |
| 源程序＋目标资源＋源设置 | 对应仅名称完成的可能中间态；核实名称结果/完整读回后，另授权名称逆向，不运行program模式2 |
| 目标程序＋目标资源＋源/目标设置 | 分别记录设置未处理或已处理；恢复前严格核对原/目标及保留范围，按已审顺序还原设置、程序和名称 |
| 目标程序＋目标资源＋已知混合设置 | `classify`可离线说明值均来自本包；仍需独立属性、重复稳定观察及明确恢复方案，不提供resume或自动save |
| 源程序＋目标资源＋源设置，且已完成程序逆向 | 只有对应调用/完整源读回证据才能作为名称逆向的下一阶段，不能仅靠组合猜测操作历史 |
| 全部原值且完成逆向读回 | 仍需重载准备、正常退出、本人冷启动和新拍/回放；不能提前记J8通过 |
| 部分程序、未知资源/设置、失联、失败或无报告 | 保留现场，停止；不重放libJit、不强制重启、不自动清理、写回或从上游恢复代码推定可救援 |

`settingsplan classify`复用已有私人包，仅读取显式提供的文件：

```sh
.venv/bin/python -S -B -m lutphoto.settingsplan classify \
  --archive research/materials/upstream-v2.1-audit/a7c2-tools-2.1.zip \
  --directory "/path/to/private-bundles/slot-001" \
  --ram "/path/to/private-observations/ram.bin" \
  --saved "/path/to/private-observations/saved.bin" \
  --ram-roles 0 1 --saved-roles 0 1 \
  --output "/path/to/private-reports/classified.private.json"
```

返回`SOURCE_VALUES`、`TARGET_VALUES`、`KNOWN_MIXTURE`或`SOURCE_AND_TARGET_IDENTICAL`；原值等于目标值时不推断曾写入。输出只含有限分类；详细报告保存在新私人文件。报告内原有forward/reverse是冻结包方案，不是混合态的“剩余操作”；`resume_allowed/recovery_authorized/restore_verified`始终false。外部快照没有同次采集认证，其他运行组仍只统计差异，原`check --stage`继续严格拒绝部分状态。

写前安排一次完整受控核验：当前机身及原厂源状态、四态及独立角色、68资源、所有审阅范围备份和独立介质副本、模块/请求/目标/逆向绑定、可用空间/持续供电/时间余量、已审失败出口。默认备份一份，再单独核验用户指定的独立介质；同一磁盘两目录不算。未取得连接/管理员认证的事实不代填，不重复询问已经沿用的持续供电声明。

摄影准备复用[单槽摄影工作表](PHOTO-ACCEPTANCE-CHECKLIST.md)：先拍原ST、固定曝光/白平衡/光源，训练/留出/独立场景分开，包含灰阶、高光、暗部、肤色、绿植及天空；拟合阈值在看验收结果前确定。J7分别检查预览、新JPEG、回放、冷启动以及其余槽和功能。当前没有用户参考照片、实测响应、正式阈值或真实拍摄结果，不将诊断图和上游比较图填成这些项目。

## 实际测试与交接

| 命令 | 本次结果 |
| --- | --- |
| `.venv/bin/python -B -m unittest research.tests.test_slotbundle research.tests.test_settingsplan -q` | 46项通过；新大投影测试先复现旧限制拒绝，再修正通过 |
| `.venv/bin/python -B -m unittest research.tests.test_settingsclassification research.tests.test_settingsplan -q` | 29项通过 |
| `.venv/bin/python -B research/output/j5-offline-preparation-20261101/check_official_template.py` | 退出0；上述官方模板整合和真实编译通过，目标代码未执行，临时产物删除 |
| `.venv/bin/python -B -m unittest discover -s research/tests -q` | 1226项通过，95.043秒 |
| `.venv/bin/python -B -m unittest discover -s tests -q` | 39项通过，0.050秒 |
| `.venv/bin/python -B -m unittest discover -s .upstream/a7c2_fl23_preview/tests -q` | 8项通过，0.002秒；三组共1273项 |
| `.venv/bin/python -B -m unittest research.tests.test_settingsclassification -q` | 全量后分类stdout及零变化夹具最后调整，8项再次通过，4.809秒 |
| `.venv/bin/python -S -B -m lutphoto.settingsplan classify --help`、`.venv/bin/python -S -B -m lutphoto.slotbundle --help` | 均退出0；分类文档参数与实际CLI一致 |
| `.venv/bin/python -B -`（只读文档检查） | 6份本次文档、128个本地链接/锚点、代码围栏和个人绝对路径检查通过；摘要存入本次私人证据目录 |
| `git diff --check` | 退出0 |

没有提交或推送；保留所有此前未提交改动。以上是最初准备的结果；后续已完成DCP参考接入、用户唯一选择和真实机身目标/逆向包。当前仍缺完整实际执行器及写前角色/源/独立介质核验与摄影标准，见[已选单槽交付](J5-SELECTED-SLOT.md)。**现在仍无需连接相机。**

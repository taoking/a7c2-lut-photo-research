# 验证记录与边界

本页保留来源仓库 [MDHan/a7c2-fl23-macos](https://github.com/MDHan/a7c2-fl23-macos) 的固定提交与前身脚本验证记录，不代表新增 LUT 研究已通过相机验证。机内 LUT 照片直出尚未实现；当前研究验证见 [轮次记录](../research/ROUNDS.md)。

## 2026-12-26 至 27 日 本机离线复核

本轮在 Mac 上以 Python 3.12.13 执行。工作树基于 `lut-photo/main` 的 `4a21ccb`，含尚未提交的本地实现。复制 454 份未忽略的仓库文件到临时目录，另带已校验的固定测试依赖 `.upstream`。不复制 `PRIVATE`、私人工作记录、机身材料或旧虚拟环境。270 份非 Markdown 文件按相对路径映射到文件 SHA-256，键排序后以无多余空白的 JSON 编码，汇总 SHA-256 为 `e715a5ccf551a71ea268ed1fbd31f9adc46b83de4b95f2b139b26cf575c0d390`。归档和回归日志均留在本机。

| 复核 | 结果 |
|---|---|
| `.venv/bin/python -B -m macfl23 check` | 固定源码和资产检查通过 |
| `.venv/bin/python -B -m unittest discover -s research/tests -q` | 临时副本通过 1416 项。未带上游 v2.1 ZIP，两个依赖该归档的测试类另跑 |
| `.venv/bin/python -B -m unittest research.tests.test_program_lab research.tests.test_names_lab -q` | 本机带固定归档执行 19 项通过，其中 13 项属于上面两类，另外 6 项已经计入 |
| `.venv/bin/python -B -m unittest discover -s tests -q` | 39 项通过 |
| `.venv/bin/python -B -m unittest discover -s .upstream/a7c2_fl23_preview/tests -q` | 8 项通过 |

三套共 **1476 项**，研究 1429 项、Mac 39 项、固定上游 8 项。各套件独立运行。第一次在变化中的工作目录执行时出现一次模块新旧混用和五次权限用例失败。改用固定代码副本，五个负例显式设置临时测试目录为 0755，避免 umask 077 使负例变成合法私人目录。五项在 umask 022 和 077 下分别通过。生产权限检查保持原样。

- [加密副本](J5-SELECTED-SLOT.md#本地加密归档与重读)使用自制 74 份材料、150 份载荷和模拟收尾记录。系统 Apple Archive 实际加密、解密与重验通过，错误密码、截断、记录改动、软链接、已有路径和模拟介质切换均被拒绝。未制作用户真实恢复副本。
- [三组首拍](ASTIA25-FIRST-PHOTO.md#三组首拍的批量检查)自动测试包括预登记、CUBE 错配、重复文件、ISO 漂移、方向相反、渲染期间原片修改。另用已冻结的 25% CUBE 和 12 张自制竖拍 JPEG 生成三份参考图并测量六个区域。首批合成 JPEG 有相同字节，被正确拒绝。换用不同样本后完成。真实选择文件、候选、色表及参考 CUBE 摘要与原记录一致。
- [独立作业回执](../lutphoto/jobreceipt.py)等 30 项定向检查通过。新进程可重读两次模拟交付并核对前次回执，拒绝另一份同配置的有效作业。重读期间交付记录消失时停止。17 个模拟场景结果与[历史报告](../research/job-simulation-2026-11-30.json)一致。
- 本机 C 测试观察器 17、程序 23、名称 22 个场景与之前各自的 Mac 场景结果一致。观察器测试驱动 `driver.c` 摘要与早期 Mac 报告不同，当前来源与[修正后的测试来源](../research/arm-lab-linux-fixed.json)一致。没有重跑 Linux 容器。场景数不另加到单元测试总数中。

仅在电脑内盘执行。无设备操作或外接盘写入。现场独立介质、真实单槽宿主、写前源与机身、预览、实拍、物理冷启动及恢复均未在本轮验证。

## 2026-11-30 macOS 恢复介质比对

- 最终运行 `.venv/bin/python -B -m unittest research.tests.test_restore_media research.tests.test_restore_copy -q`，11 项通过。介质比对加入前的 1459 项全量记录见下节，本增量未另行重跑全量。
- 对正在使用的 Mac 执行只读检测，系统快照和工作目录所在数据卷归属同一整盘，工具拒绝作为独立副本。未枚举外接盘。
- [介质比对选项](J5-SELECTED-SLOT.md#macos-介质比对)的自制数据覆盖 APFS 多卷与多物理存储、同盘分区、磁盘映像、系统快照设备号别名、不同整盘和读取后拓扑变化。通过路径需在报告中分别记录内容和系统报告的整盘分离。用户独立物理介质上的完整通过实例仍待取得。

## 2026-11-30 恢复副本内容核验

用同一批自制源材料完成 74 份材料的采集记录和 150 份载荷的单槽包，在临时目录创建实际文件副本。原件路径和独立保存的三个指纹两种入口均通过。删除结束快照、读取 9 字节后注入 I/O 错误、换入另一份有效包、给不同机身来源的快照包配上它自己的有效摘要、修改可信指纹及将原件当副本等场景均被拒绝。[现场命令与证据边界](J5-SELECTED-SLOT.md#副本上的只读检查)

| 本轮测试命令 | 结果 |
|---|---|
| `.venv/bin/python -B -m unittest discover -s research/tests -q` | 1412 项通过 |
| `.venv/bin/python -B -m unittest discover -s tests -q` | 39 项通过 |
| `.venv/bin/python -B -m unittest discover -s .upstream/a7c2_fl23_preview/tests -q` | 8 项通过 |
| `.venv/bin/python -B -m unittest research.tests.test_restore_copy research.tests.test_capturefullinspect research.tests.test_slotbundle research.tests.test_capturecamera research.tests.test_jobreceipt -q` | 最终改动后 65 项定向测试通过，已包含在对应套件内 |

三套离线测试合计 1459 项。本轮未读取管理员专用的本人原始材料或实际外接副本，没有相机操作。全量离线结果不改变 J5 验收状态。

## 2026-11-30 跨进程清理与交付

| 离线命令 | 实际结果 |
|---|---|
| `.venv/bin/python -B -m unittest research.tests.test_jobdelivery research.tests.test_jobrun research.tests.test_jobreceipt -q` | 28 项通过，含 6 项外层交付测试。独立进程验证私有锁竞争、进程退出时留下双链接文件、清理失败和未完成交付的拒绝行为。 |
| `.venv/bin/python -B -m unittest research.tests.test_capturesignals research.tests.test_captureowned research.tests.test_capturefull -q` | 76 项通过，覆盖既有信号处理及采集生命周期。 |
| `.venv/bin/python -B -m research.simulate_job --scenario all` | 17 个场景的公开结果与[已存报告](../research/job-simulation-2026-11-30.json)逐字段相同。 |

本次针对进程异常退出、实际 SIGTERM 和文件系统调用失败，使用测试目录内的共享锁；未测试掉电持久性、Mac 全局设备锁或相机连接。相机安装、冷启动、恢复与实拍仍待验证。未重跑全量套件。

## 2026-11-30 Mac 会话边界与跨作业端口复核

[会话审阅](../research/HANDOFF.md)对照既有采集流程和单槽作业的预算、锁、连接、证据关闭及信号恢复。定向回归在电脑端执行：

```sh
.venv/bin/python -B -m unittest research.tests.test_jobrun research.tests.test_jobreceipt research.tests.test_capturefull research.tests.test_captureowned -q
.venv/bin/python -B -m research.simulate_job --scenario all
```

74 项定向测试通过。后续核验拒绝内存结果、混配的目录和回执、错误的路线、换总线或换端口路径。普通设备返回位置缺失或不一致时，该次作业不能形成成功退出记录。合成冷启动只记录调用方声明和启动标识比对。17 个模拟结果与[已存报告](../research/job-simulation-2026-11-30.json)逐字段一致。未重跑全量套件或进行设备操作。

## 2026-11-30 单槽回执和首拍对照

| 离线复核 | 本轮结果 |
|---|---|
| `.venv/bin/python -B -m research.simulate_job --scenario all` | [17 个模拟结果](../research/job-simulation-2026-11-30.json)符合预期，其中 10 个故障在预定阶段停止。安装与恢复之后分别用新会话重读回执并核验目标或源。 |
| `.venv/bin/python -B -m unittest research.tests.test_jobreceipt research.tests.test_jobrun research.tests.test_photo_patch_review -q` | 22 项通过。包含新 Python 进程重读、证据目录关闭失败、记录被改动、合成认证中断及竖拍区域坐标。 |
| [首拍表中的全尺寸转换与区域测量](ASTIA25-FIRST-PHOTO.md) | 用冻结的 Astia25% CUBE 和自制 2560 × 1920 JPEG 实际执行两个命令。EXIF 竖拍方向展开为 1920 × 2560，五份图像摘要均写入报告。 |

本轮使用自制应答与照片。没有连接相机、执行物理冷启动或判断真实照片风格。全量离线套件沿用 11 月 14 日的历史记录，本轮执行上表定向检查。

## 2026-11-13完整作业离线模拟

`python -B -m research.simulate_job`复用内部完整调度、协议、读回及存储，对自制SDK执行17个正常/故障场景。`python -B -m unittest research.tests.test_jobrun -v`覆盖完整路线与退出边界。没有USB、真实认证、ARM代码或QEMU执行；新启动ID由夹具提供，不算冷启动验证。完整范围、预算及剩余缺口见[模拟报告](UPDATE-SIMULATION-2026-11-13.md)，公共结果见[JSON](../research/job-simulation-2026-11-13.json)。本节不改变下面的实机证据或J5状态。

## 2026-11-13原生观察器测试

后续`python -B -m research.arm_lab --backend host`在Mac ARM64执行C主体，17个自制文件/故障场景通过生产解析器检查；原probe系统调用仅在临时副本替换，原始相机ELF未加载。Linux/Docker入口及ARM64 CI配置已写入。此前新增`--check`一次报告全部前提问题，31项相关测试通过；预检ready不表示执行通过。用户随后安装固定Zig并报告编译失败，本次复现后将测试适配器的`assert`改为不受`NDEBUG`影响的检查，保留`-O2 -Wall -Wextra -Werror`。21项定向回归通过，包含真实Zig静态ARM64 Linux编译、禁用断言时17个Mac场景与非法路径停止检查。随后用户在本机终端完成Docker执行，[Linux报告](../research/arm-lab-linux-fixed.json)为passed、Linux/aarch64，17个场景与既有Mac报告逐项一致，固定来源及全部测试源码摘要与当前本地源码匹配。核验基于用户执行后落盘的报告，本任务未再次启动容器。没有运行原始相机ELF、QEMU或接触相机，J5仍未通过；本次未重跑全量套件。来源、转换边界、实际结果和运行命令见[原生测试报告](ARM-LINUX-LAB-2026-11-13.md)。

## 2026-11-13程序worker测试

本轮全量离线回归：研究1383＋Mac适配39＋固定上游8＝1430项通过；固定资产检查及文档链接检查通过。此为11月13日回归记录，未运行远程CI；程序worker Linux结果已于11月14日另行核验。

新增固定v2.1程序C主体＋自制文件适配器，23个场景在Mac通过，Linux静态编译通过，31项实验室定向回归通过。完整文件内容、inode、正反写序和报告分别核验；11月14日已核验用户本机Docker报告，Linux/aarch64的23场景与Mac逐字段一致，当前源码来源及完整自制文件摘要匹配；原报告保留，本次未重跑容器或全量测试。没有相机操作，未扩大J5验收范围。[测试说明](PROGRAM-LINUX-LAB-2026-11-13.md)。

## 2026-11-14名称worker测试

固定名称C主体连接自制文件适配器，22场景在Mac及Docker ARM64 Linux执行通过，两种资源布局共68份文件及备份/暂存摘要逐项核对；6种正常报告接受、16种故障拒绝。40项定向回归通过。真实link/rename/fsync只发生在临时普通文件，挂载与身份仍模拟；不作为J5或实际恢复证据。[测试说明](NAMES-LINUX-LAB-2026-11-14.md)。

## 实机证据来源

2026-10-18，前身机身专用脚本在一台 Sony ILCE-7CM2、原版 2.01 和 MacBook Air M4 上完成：

- 正常存储接口权限检查、动态相机磁盘识别、普通卸载和 libusb 接管。
- 两次服务认证、型号与机身身份匹配、同一 USB 物理端口绑定。
- 原始 AP/CP、当前及保存设置的两份备份，共8个文件/份；两份均在同一台Mac，不能视为物理容灾。
- 原始程序指纹、候选全文件哈希及反向还原核验。
- 机内预检查，实际安装40个固定窗口，完整程序读回、保存参数核验、WBI处理。
- 冷启动后完整程序、保存参数和6处运行区域核验；退出服务后普通USB返回。
- 使用者确认 FL2/FL3 菜单出现，ST/FL2/FL3 新照片拍摄与回放正常。

公开仓库仅记录以上结论，不收录该机身原始数据或含个人信息的日志。

## 实际遇到的问题

1. sudo 仍报权限不足：通过确认相机磁盘、普通卸载及临时驱动接管解决。
2. 机内预检查完成后再次进入安装时磁盘尚未稳定：正式写入前停止。人工核对无写入后，加入磁盘稳定等待，单次受限续接后完成安装。
3. 安装主体完成后等待普通USB身份超时：人工复核程序、参数保存和WBI证据后，冷启动并完成验证。

通用化代码不会移植当时绑定具体机身、目录、失败文件哈希的续接开关；未知结果仍停止。只有当前调用中、操作主体正常返回且服务退出成功后的普通USB等待超时，才允许独立记录 `*_usb_unconfirmed`。

## 本仓库 verify 实机测试

2026-10-18 09:30（Asia/Shanghai），在同一台 MacBook Air M4 与已安装补丁的 A7C II 上，实际运行本仓库提交 `b2fc5edd86cda9cb77f60bc5304a391f51111cb0` 的 `verify --cold-start-confirmed`。使用前身脚本已有的机身工作目录；本轮没有重新执行 prepare、安装或恢复。

结果为 `verified_after_cold_start`：

- 影像传输（MSC）下的磁盘识别、普通卸载和 USB 接管成功。
- 服务认证、机身身份核对及物理 USB 端口绑定成功。
- AP/CP 完整程序读回哈希与目标候选一致。
- 保存的 CP 参数和 AP 绑定符合预期。
- 临时 runtime 诊断模块执行成功，6处运行区域的内存与磁盘内容都符合候选。
- 服务停止正常，普通 MSC 身份返回，退出报告无错误。

随后在电脑上重新核验此次生成的完整读回文件和 runtime 结果。公开摘要见 [hardware-validation.json](hardware-validation.json)，不包含机身身份、原始设置、程序字节、个人路径或私人日志。

本次只上传/清理临时运行状态诊断模块，没有再次修改固件程序、保存设置或处理 WBI。它验证了通用版的 verify 路径和现有工作目录兼容性，**不证明通用版首次备份、安装、恢复或故障分支已实机通过**。

## 本仓库离线测试与剩余边界

通用化重构使用固定上游源码/资产，不改补丁窗口。自动测试覆盖动态磁盘枚举、USB生命周期、超时/中断停止、阶段控制、归档校验和合成备份流程；上游附带的离线测试另行执行。

2026-10-18 本地验证：30 项 Mac 适配测试、8 项上游离线测试全部通过，固定版本下载及逐文件/资产校验通过。默认单份备份和可选额外副本分别有测试；这些测试不访问真实USB。

终端简体提示适配后，本地重新通过 33 项 Mac 适配测试和 8 项上游离线测试。新增检查覆盖实际读回提示、失败退出码不变，以及动态路径和身份标识不被转换；固定上游文件哈希核验通过。转换仅用于终端显示，原始诊断记录保留原文，本次没有操作相机。

**本仓库尚未再次向机身固件/设置写入，也没有第二台机身验证。** 通用版默认单份备份创建、首次安装和恢复仍只有离线测试；不能将前身脚本的安装实测归为本仓库这些路径的实测。

尚未验证：Intel Mac、其他 Apple Silicon 组合、恢复原版的真实操作、断电/断线救援、全套视频与照片模式、长期稳定性、与其他型号官方FL2/FL3的严格色彩一致性。离线测试通过不能替代这些实机验证。

## 中断安装专项诊断的验证边界

新增 `diagnose` 命令尚未真机验证；本次只通过离线测试。当前 39 项 Mac 测试和 8 项上游测试通过。诊断测试覆盖命令限制、参数保存/固件及 WBI 模块拒绝、程序不匹配时不运行 runtime、诊断失败/USB 返回超时不修改原 `state.json`、真实差异不伪装成功，以及公开摘要不输出身份、路径或原始值。离线测试不能证明所有设备状态下均无风险，也没有验证中断后的真实收尾或恢复。

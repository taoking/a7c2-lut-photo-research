# 更新模拟方案与本地执行器进展

2026-11-13。接续[上游分析](UPSTREAM-ANALYSIS-2026-11-13.md)与[J5启动/预算](J5-RELOAD-BUDGET.md)。仅处理公开源码和自制数据；没有连接相机、读取私人备份或运行旧工作包。Astia25%／槽1、固定源哈希和程序偏移保持。

## 结论

**当前最方便的方案是本仓库的SDK流程模拟；下一层选择独立ARM64 Linux虚拟机中的原生测试程序／QEMU user-mode。完整Sony板级QEMU应作为后续研究。** 前两层能分别发现调度和目标指令/ABI问题；均不能认证相机冷启动、WBI硬件效果、LCD/EVF、照片或救砖。

本轮已把原有`jobrun`草稿接入完整SDK模拟，新增一条可重复运行的命令。不是另写一套“模拟安装逻辑”：实际调用内部调度器、通道、报告解析器、读回比较器和证据存储，只在SDK响应边界使用自制数据。认证、目标ARM代码、物理USB与硬件仍不在此模型内。

## 已落地：一条命令模拟更新

在仓库根目录、现有Python环境执行：

```sh
.venv/bin/python -B -m research.simulate_job
.venv/bin/python -B -m research.simulate_job --scenario roundtrip
.venv/bin/python -B -m research.simulate_job --scenario faults
```

`--scenario`还支持`install`、`restore`、`undo_before_program`及默认`all`。不接收固件、工作包、设备或USB路径；只生成临时自制材料，结束后删除。标准输出是公共JSON摘要，遇到非预期结果会失败，不把异常包装成通过。本轮结果见[job-simulation-2026-11-13.json](../research/job-simulation-2026-11-13.json)。

| 自制场景 | 实际请求数 | 保守上界 | 检查内容 |
| --- | ---: | ---: | --- |
| 安装 | 1576 | 1576 | 名称→设置→程序→启动准备→完整读回→退出 |
| 完整目标恢复 | 1432 | 1432 | 设置→程序逆向→名称逆向→启动准备→退出 |
| 已知程序未写阶段逆向 | 1360 | 1360 | 完整已知中间态，设置及名称逆向，不执行程序写入 |
| 新连接目标核验 | 398 | 398 | 新启动ID、完整文件/设置、AP范围、退出 |
| 新连接源核验 | 398 | 398 | 同上，预期源状态 |

上述最大路径使用三项设置变化、需要WBI且触发文件保留至清理的自制输入；是SDK分帧请求数，不含认证与STOP控制传输。`roundtrip`把模拟磁盘和设置在四个新会话间传递，顺序为安装→目标核验→恢复→源核验。新启动ID及“冷启动确认”由测试夹具提供，不是物理证据。

默认共17个场景：3条独立完整路线、4个连续往返会话，以及10处worker触发回复丢失。故障覆盖入口观察、程序/名称预检查、名称写入、两次设置观察、程序写入、启动准备、WBI及末次观察；全部保持未知、留存临时证据，不重触发、不自动逆向、不退出。单元测试另覆盖设置写入/保存、清理、主机日志/证据/关闭失败、错误输入、旧会话、原预算、新连接条件和精确STOP PIPE。

## 本地代码修正

- 完整外层日志实测超过默认512条；现在在任何I/O前要求至少768条可用事件额度，模拟使用1024条Store。worker和设置保持独立日志。
- 专用预算在新通道认证前分配并绑定完整计划；后续通道共享同一对象、计数、载荷额度和截止时间。默认`MAX_REQUESTS=512`不变，不能把旧会话升级成整套作业。
- 固定1200秒包含30秒退出预留；现在SDK材料读写的单次超时也被材料剩余窗口约束。退出预留不是相机吞吐量测量，也不会使未知作业获得退出或重试许可。
- 删除未执行的草稿语句；主体结束和服务退出前重新验证电脑端证据。新连接要求匹配的前序路线、同包/身份、成功退出和已关闭证据。
- `exit.private.json`在关闭前落盘，其`evidence_closed=false`。只有成功关闭后的返回值才标为true；未来外层所有者须另存独立关闭回执，不能直接把磁盘上的预关闭记录当完整凭证。

代码入口：[jobrun](../lutphoto/jobrun.py)、[jobcapacity](../lutphoto/jobcapacity.py)、[模拟SDK](../research/tests/job_sdk_fixture.py)、[场景命令](../research/simulate_job.py)、[完整流程测试](../research/tests/test_jobrun.py)。模拟夹具不是生产设备后端，生产模块没有反向导入测试模块。

**J5仍未通过。** 本轮验证内部完整作业主体、SDK边界及退出逻辑，不提供新设备CLI。真实入口仍缺认证前预算到宿主所有者的完整接线、独立关闭回执消费、现场同机/源材料/独立备份条件和实际时间确认。部分写入、通信中断和未知状态不能由已知阶段逆向接口处理；摄影标准与J6–J8实测保持待办。

## QEMU能做什么

QEMU明确区分ARM CPU和板级机器模型。`virt`是通用虚拟平台；原设备固件通常不能直接在另一种板上启动。已查官方ARM机器清单未列Sony C2/CXD90057，因此不能给出“载入appFw.so／固件包即可开机”的命令。[Q1]

| 方案 | 适合当前项目的用途 | 主要缺口 | 建议 |
| --- | --- | --- | --- |
| 本地SDK模拟 | 顺序、预算、全文件读回、未知停止、服务退出、跨会话状态 | 不执行ARM，不模拟真实认证/USB/硬件 | 已提供，日常回归优先 |
| ARM64 Linux VM＋原生测试程序／QEMU user-mode | 模块ABI、实际ARM指令、Linux系统调用、报告布局、受控文件错误 | 需专用加载测试程序；没有Sony驱动/进程/设备 | 下一步优先 |
| QEMU system＋上游Sony模型 | 原内核/App的部分启动、菜单导出、软件MMIO、文件后端 | 板级外设、AP/CP协作、NAND及真实启动链未完整覆盖 | 收齐可复现模型后再做 |
| Unicorn／Qiling | 少量ARM函数、表读取、内存访问跟踪、系统调用钩子 | Unicorn不带OS；Qiling仍需补Sony调用和驱动模型 | 定位单函数问题时使用 |
| Renode | 已知寄存器和外设的可控建模、故障注入 | 仍需实现Sony平台和外设，不能免去逆向成本 | 暂不作为最短路径 |

QEMU user-mode支持Linux/BSD宿主体系，转译系统调用；macOS上的Linux ELF应放入Linux客体运行，不能仅凭同为ARM64直接在macOS执行。Apple Silicon的Linux虚拟机可原生运行兼容的AArch64测试程序；要求固定CPU或指令模拟时再用user-mode。共享库模块还需受控加载器、入口和环境，不能直接把`libJit.so`当普通可执行文件运行。[Q2]

macOS上，Lima适合脚本化Linux环境，UTM适合图形管理；两者主要解决开发环境便利性，不能补上Sony硬件。QEMU的HVF加速适用于其支持的虚拟化组合；复现特定旧ARM CPU/机器行为应单独评估TCG。Cortex-A9层尤其不能因宿主为ARM64而直接假定兼容。[Q3][L1][U1]

Unicorn官方将其定位为CPU模拟器，不处理整机；Qiling扩展跨OS/加载与调用环境，仍不等于Sony系统。Renode的外设模型可用C#或简单Python实现，但平台地址、寄存器和中断行为必须已有可靠依据。以上优先级是针对本仓库缺口的工程判断。[N1][G1][R1]

## 上游已有VM证据，哪些可以复用

固定审阅`QAQLeonard/a7c2-tools@e86ff3de980cdf38a1282637e7e94ce3b0f956ec`，不是将dev整体迁入本地：

1. 开发文档报告分层VM检查：四核Cortex-A9执行CP初始化，另在原厂Linux中检查API文件更新、完整CP、名称及图标读回、只读挂载和OFF保存。作者明确区分内存/文件模型与实机运行；本轮没有复现实验。[A1]
2. `dev/firmware/verify_native.py`提供原updater代码的user-mode入口，要求原始updater、策略库、候选、公钥、明文和独立workspace，Linux需要交叉工具链及`qemu-aarch64`。适合研究更新包验证链，不等同本地J5 USB单槽流程。[A2]
3. `dev/ssh/test_firmware_vm.py`依赖外部analysis目录的`menu_live`、`start-menu.py`、`qemu-menu-probe.py`及单独生成initramfs；这些实验室入口不在本次递归仓库清单中。不能仅克隆公开仓库就承诺一键启动完整相机VM。它声明原Sony内核、客体loopback及软件服务，不证明物理Wi-Fi或自动冷启动。[A3]

当前机器为macOS ARM64；本轮PATH未找到`qemu-system-aarch64`、`qemu-system-arm`、`qemu-aarch64`、`qemu-img`和`limactl`，项目Python也未安装Unicorn。发现Docker CLI但未检查/启动其守护进程。没有安装虚拟机软件、下载固件或执行QEMU，因此结果JSON保持`qemu_executed=false`、`target_code_executed=false`。

## 后续最小落地范围

下一项建议只做**一个独立ARM64 Linux测试环境和一个模块测试程序**：使用自制小文件和显式系统调用替身，执行实际生成的ARM模块，覆盖报告ABI、短写/失败及完整字节读回。先与现有宿主C测试交叉比较，再考虑需要原库的updater验证；不先重建整机图形界面。

文件更新阶段可采用只读基础镜像＋每次独立qcow2覆盖层。QEMU的`-snapshot`将磁盘改动放入临时层，VM快照还涉及CPU/RAM/设备状态；二者用途不同，USB等设备的快照支持也有局限。所谓冷启动测试应重新创建客体进程和RAM、保留指定磁盘更新结果，而非恢复内存快照。[Q4]

这样的测试能回答“已建模的文件变更是否可重复、异常是否停止”；不能回答真实NAND掉电原子性、Sony WBI缓存、BootROM恢复或画面效果。最后这些仍需各自独立证据，不把虚拟机恢复快照当成相机恢复能力。

## 来源

本轮实际验证：

- `.venv/bin/python -B -m unittest discover -s research/tests -q`：1352项通过，含新增15项完整作业测试。
- `.venv/bin/python -B -m unittest discover -s tests -q`：39项通过。
- `.venv/bin/python -B -m unittest discover -s .upstream/a7c2_fl23_preview/tests -q`：8项通过。以上合计1399项，不重复计入先前专项运行。
- `.venv/bin/python -B -m macfl23 check`：源码与资产完整，无相机连接。
- `.venv/bin/python -B -m research.simulate_job`及`--help`：17个预期结果及帮助检查通过；公共JSON保留模拟边界。

以下为本轮实际读取的公开官方文档与固定上游源码：

- [Q1：QEMU ARM机器选择](https://www.qemu.org/docs/master/system/target-arm.html)
- [Q2：QEMU user-mode支持与系统调用](https://www.qemu.org/docs/master/user/main.html)
- [Q3：QEMU系统模拟与加速器](https://www.qemu.org/docs/master/system/introduction.html)
- [Q4：QEMU镜像和快照](https://www.qemu.org/docs/master/system/images.html)
- [L1：Lima虚拟机类型](https://lima-vm.io/docs/config/vmtype/)
- [U1：UTM管理入口](https://docs.getutm.app/basics/basics/)
- [N1：Unicorn CPU模拟范围](https://www.unicorn-engine.org/docs/beyond_qemu)
- [G1：Qiling支持范围](https://qiling.io/)
- [R1：Renode外设建模](https://renode.readthedocs.io/en/latest/advanced/writing-peripherals.html)
- [A1：上游固定开发文档](https://github.com/QAQLeonard/a7c2-tools/blob/e86ff3de980cdf38a1282637e7e94ce3b0f956ec/docs/zh-CN/development.md)
- [A2：上游原生验证入口](https://github.com/QAQLeonard/a7c2-tools/blob/e86ff3de980cdf38a1282637e7e94ce3b0f956ec/dev/firmware/verify_native.py)
- [A3：上游固件VM实验入口](https://github.com/QAQLeonard/a7c2-tools/blob/e86ff3de980cdf38a1282637e7e94ce3b0f956ec/dev/ssh/test_firmware_vm.py)

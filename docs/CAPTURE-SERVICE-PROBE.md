# 有限服务读取：单份快照或接口观察

当前设备结果和下一动作统一见[HANDOFF](../research/HANDOFF.md)；2026-10-28已有一次单份快照、身份、退出及独立交付全部通过的正例，J2验收通过。完整74材料仍未取得，下一步为[J3接入](J3-COLLECTION-REVIEW.md)。[认证边界工作包](AUTH-BOUNDARY-REVIEW.md)包含结果`/3`诊断及其一次实测证据，已经使用，禁止重跑。第67/69/71/77/79轮已用命令同样禁止重跑，第72轮停用。

[服务接口观察模式](J1-SERVICE-INTERFACE.md)已取得真实四端点布局，J1通过；[服务START候选](J2-SERVICE-START.md)完成两侧认证，[读取边界诊断](J2-READ-BOUNDARY.md)定位version=3拒绝，[版本3候选](J2-RAM-VERSION3.md)取得2390264字节数据但身份解析/退出失败。最新[身份与退出实测](J2-IDENTITY-STOP.md)同次取得2390264字节、身份重验及同端口返回通过，PROBE_COMPLETE、120事件链、采集/摘要均退出0。该入口已用，禁止重跑。下述完整顺序为默认单份快照模式，接口观察的提前停止位置见CLI说明。

## 范围与供电声明

入口仅接受本人ILCE-7CM2、声明索尼官方原厂2.01；管理员认证在本机完成。按本人持续保持高电量及USB供电的约定，后续准备使用`--maintained-power`，不再询问或输入电量。它记录为`declared.power.mode=maintained-high-battery-usb`、`battery_percent=null`、`automatically_measured=false`，不是设备测量或虚构百分比。

API也可显式传入`maintained_power=True`并省略`battery_percent`。原`--battery-percent`仍支持50–100整数，二者互斥且必须选择一种，省略、真假值冒充整数、混用均在设备前拒绝。旧完整采集及安装器当前契约不变；后续接完整采集时再接入明确供电声明，不能为复用旧入口硬填电量。

本入口不读取AP/CP，因此`program_fingerprints_verified`始终false，不能凭版本或供电声明导入LUT或开启写入。完整采集的固定完整程序指纹门槛保留。

执行顺序：

1. 设备访问前核对固定归档/密钥、宿主环境、新私有作业及独立回执。
2. 取得全局排他锁，确认唯一设备与稳定磁盘，正常卸载并接管接口。
3. 有时限地读取标准USB型号；型号不是唯一机身身份，不发送旧MSC型号/序列查询。
4. 普通侧首次START后完成全部认证，关闭句柄，在同一物理端口等待服务设备，再完成服务侧START及认证。
5. 只读取一份RAM设置快照，验证两个BK4镜像的校验和与结构边界，仅从第一份四字节属性取得身份摘要；不据此认可所有设置的独占存储范围。原快照属于私人资料。
6. 健康状态下最多发送一次停止服务、关闭服务句柄，被动确认普通USB在原端口稳定重现；没有第三句柄、重新认证或返回序列查询。
7. 关闭作业、释放租约、恢复信号处理，保存独立回执并输出简短结果。

不读取完整程序、保存态快照或68份资源，不加载机内模块、写程序、保存设置或处理WBI。服务认证改变临时连接状态。全程120秒合作式期限、协议调用最多5秒、单段等待20秒；SDK/文件系统管理可能阻塞，取消不强杀。

## 首次START的有限兼容

普通设备的第一个START，以及**J1精确四端点服务布局上的第一个START**，仅当**错误来自实际SDK控制调用，类型恰为SDK USBError、backend_error_code精确整数-9、errno精确整数32**时，记录暂定PIPE并继续原认证。每侧控制请求只发送一次，没有重试、清端点、复位或重置unknown标志。errno缺失、浮点码、其他异常/子类、其他错误码均拒绝。服务侧两端点旧路径仍严格拒绝PIPE，依据和单次认证实测范围见[专门说明](J2-SERVICE-START.md)。

这不是成功ACK：回执对应侧`normal_start`或`service_start`的`control_status=PIPE`，日志写`NORMAL_START_PIPE`或`SERVICE_START_PIPE`，没有该侧的START ACK。只有随后三轮挑战/证明以及最终认证响应均通过，才确认该侧authenticated并解除暂定状态；失败、超时、取消、日志失败仍停止，未完成认证的PIPE保持结果未知。

描述符/就绪检查在START控制异常捕获范围之外。认证读写以及不满足上述限定的START仍严格失败停止。完整响应内容拒绝且会话健康时，仍允许原有的一次停止；任何结果都不会自动串接全材料采集。STOP另有下述独立规则。

诊断将两侧的START boundary分为PRECHECK、CONTROL、POSTCHECK、COMPLETE，另以NOT_ATTEMPTED、UNKNOWN、ACK、PIPE记录控制结果。失败项`start_boundary`在NORMAL_START或SERVICE_START阶段填写；`last_host_operation`仍只是最近记录的宿主操作。CONTROL也只是SDK调用边界，不证明USB内部状态阶段或故障根因。

来源与局限见[第78轮](../research/LUT链路调查记录-第七十八轮.md)。相关固定研究脚本的START处理只作为行为参考，不把其作者测试视为本项目2.01真机证据。

## STOP与只读身份的边界

专用身份路径检查双镜像、校验和、表/指针/长度及扫描预算，只复制第一镜像身份属性。它允许读取范围重叠，不证明独占写范围；通用设置解析保持严格拒绝。已经用现有真实文件独立比对身份，原回执未改，详见[候选说明](J2-IDENTITY-STOP.md)。

有限probe的健康会话在STOP前核对完整描述符，STOP后只检查本地期限/取消，不查询即将消失的服务描述符。仅精确J1布局且快照身份已验证时，实际SDK控制调用的精确USBError(-9/32)可记为暂定PIPE；其他错误继续停止。关闭服务句柄后，只在同端口普通USB唯一稳定返回时以NORMAL_RETURN确认退出；PIPE没有STOP ACK，缺返回证据就保持未知。不新增请求/重试或延长等待，完整采集退出逻辑不改。若相机再次显示连接模式选择，本人需在返回观察期间选择MSC。

## CLI与结果版本

查看帮助不加载SDK或访问USB：

```sh
.venv/bin/python -S -B -m lutphoto.captureprobe --help
```

以下为真实参数说明，实际运行前仍需新建并审阅一次性准备。父目录须存在、属于运行者且为私有目录；作业和外部回执须全新：

```sh
sudo .venv/bin/python -u -B -m lutphoto.captureprobe \
  --archive research/materials/upstream-v2.1-audit/a7c2-tools-2.1.zip \
  --directory /path/to/private/probe-002 \
  --receipt /path/to/private/probe-002-terminal.private.json \
  --model ILCE-7CM2 --firmware 2.01 --maintained-power
```

没有`--resources`、后端替换、强制、重试或续跑选项。默认最多一份快照，不是完整内部备份。标准USB型号和服务快照身份不能独立证明物理图像角色、新鲜度或返回机身身份。

显式增加`--service-interface-only`时，普通认证及关闭普通句柄后，在同端口等待服务设备，打开句柄并读取首次描述符，只保存受限数字字段及原检查比较结果，然后完成本地关闭。服务侧不claim、不认证、不读快照、不发送STOP；不能保证回普通USB状态。此模式始终保留`NEEDS_REVIEW`和退出1，不能按下表的快照完成条件判定成功；J1独立验收见[观察说明](J1-SERVICE-INTERFACE.md)。

| 输出 | 意义 |
| --- | --- |
| 0 / `PROBE_COMPLETE` | 快照身份已解析、停止确认、同端口普通USB重现及本地交付完成；仅此有限范围 |
| 1 / `NEEDS_REVIEW` | 读取、认证、停止、返回或本地收尾不完整；保留记录，不重跑 |
| 1 / `REFUSED_BEFORE_DEVICE` | 声明、来源、环境或输出前置拒绝 |
| 1 / `PROBE_OR_DELIVERY_UNCONFIRMED` | 运行或回执保存/关闭未确认，可能有空或部分回执 |
| 1 / `OUTPUT_UNCONFIRMED` | 终端输出不完整，已有回执不代表CLI成功 |
| 2 / `INVALID_ARGUMENTS` | 参数不匹配，没有进入来源/设备处理 |

新私有回执schema为`a7c2-service-probe-result/7`，stdout为`a7c2-service-probe-cli-result/7`。保留`declared.power`、`normal_start`、失败项`start_boundary`及`authentication`；`/4`的接口观察、`/5`的`service_start`、`/6`的受限读取失败`material`继续保留。`/7`新增`service_stop`策略/控制状态/边界/确认依据及错误项`stop_boundary`，区分CONTROL_ACK与NORMAL_RETURN。诊断不包含认证或设置原文，stdout仍不输出身份、路径或材料摘要；返回机身身份、完整程序指纹、完整备份及恢复/写入/续跑标志仍为false。

版本3候选不改变`/6`回执结构。只在精确J1布局完成服务认证后，允许唯一首个RAM请求的响应version为0或3；其余版本、非零micon/offset、错误功能号/序号仍拒绝，长度/预算/内容/退出检查不改。原完整采集默认仍要求零版本；新受限兼容不授权更大范围采集。

旧`/1`–`/6`回执和私有读取器保持原字节，不能改schema追认兼容成功。当前另建`/7`独立读取器和冻结清单，新增STOP事实/事件一致性核对。旧`captureevidence inspect`继续拒绝probe结果，当前没有通用probe证据图检查器。回执或摘要不是签名/硬件证明，仍需按范围核对原调用、日志和快照。

R3现已通过；完整采集的服务优先候选已完成离线验证，已有真实文件核对也已通过，等待新的完整范围现场选择，随后才安排R4全材料和有界复读。完整备份、LUT导入/恢复和真实JPEG颜色仍在D4–D6验收。

> 历史交接快照：保留旧轮次与当时状态，不作为当前执行指令。最新状态只看 [HANDOFF](HANDOFF.md)。

# LUT 照片开发：当前交接

更新：2026-10-29。先读根AGENTS、README、[总计划](../plan.md)与本文件。按[推进复盘](../docs/PROJECT-PROGRESS-REVIEW-2026-10-26.md)连续完成当前节点内的必要实现、检查、准备和收尾；不再增加研究轮次。

## 当前节点与结果

**J3「完整材料采集成功」已通过，当前为J4「真实材料检验成功」。** 唯一节点清单见[总计划](../plan.md)。2026-10-29修正候选取得74份，采集/2 CAPTURE_COMPLETE及独立检查/2 CONSISTENT_SERVICE_CAPTURE_RECORDS均退出0；完整AP/CP指纹、四快照身份/首末作用域、程序/资源复读、首末守卫、917事件链及完整操作图通过。服务停止与同端口普通MSC返回确认，STOP为PIPE/COMPLETE、NORMAL_RETURN；未知状态false，四项本地清理true。

本人已确认“已完成； 屏幕msc, 重选过，存取灯熄灭”。收尾186来源、2操作文件、269旧文件一致；最终结果为`research/output/j3-telemetry-alias-20261029/device-outcome.private.json`，位置ENDED_CAPTURE_COMPLETE，device_attempt_executed=true、node_accepted=true。未确认拔线、冷启动、新拍；完整恢复备份/写入仍未验证。**该operator、启动器、生成器/准备测试禁止重跑或刷新冻结值。** 本次单次授权已结束，没有新的相机操作、导入或恢复授权。

下一步连续推进J4电脑文件检验：已有74份及基础独立检查，仍需完成真实设置与程序描述符/资源绑定、角色依据及后续消费者兼容性审阅。通用BK4仍严格拒绝共享范围，旧settingsbinding投影上限4096也低于真实6553项；不直接调用旧模拟流程或通过删除保护放行。先用固定公开程序/模板复核，把本次文件的必要检查合并，不再为诊断重采。D4只在J4通过后关闭。

J4已有文件统一检验已结束：`research/output/j4-material-review-20261029/outcome.private.json`，189来源、281旧文件收尾一致，本人确认“已结束”；位置ENDED_MATERIAL_CONTENT_CHECKED_COMPATIBILITY_PENDING，入口已用禁止重跑。74份指纹、完整程序/62行、四态作用域与形状、408次名称资源内存逆向通过。仍有54个槽位字段的旧数组reset误判、6553项超过4096旧上限、四态2098552字节超过2MiB旧上限的问题。官方backup.ko reset分支已确认数组默认值仅一个元素，按此规则官方模板两镜像全表零重叠；正在完成消费者离线修正与整合测试。独立物理芯片角色证明仍未证，不把位置约定直接升级为物理证明。详见[J4报告](../docs/J4-MATERIAL-REVIEW.md)。

以下保留J3首次失败及限定修正过程，最终状态以上述验收为准。

## 最新J3实测结果

2026-10-29本人明确授权一次J3，185来源、2操作文件、233旧文件及已有文件核对成功结果一致后，只打开单次终端一次。采集退出1/NEEDS_REVIEW，独立检查退出1/NEEDS_REVIEW；73份材料存在并全部指纹重验通过，完整AP/CP固定指纹核验true，初始两份快照身份重验通过。822事件链一致，失败阶段CHECK_SNAPSHOT；按既定顺序为末次RAM快照核对，原摘要未区分原因；随后已有文件分析已排除身份/结构问题，具体差异见下文。

服务停止确认、同端口普通USB返回true，STOP为PIPE/COMPLETE、确认依据NORMAL_RETURN，protocol_outcome_unknown=false，四项本地清理true。本人确认“已结束，重选过msc;最后当前是msc模式，指示灯熄灭；”。未确认拔线、冷启动、新拍。收尾185来源、2操作文件、233旧文件仍一致；结果在`research/output/j3-full-capture-20261028/device-outcome.private.json`，位置`ENDED_NEEDS_REVIEW`、`device_attempt_executed=true`、`node_accepted=false`。

**J3未通过；本次旧operator、启动器、准备测试均已用，禁止重跑或刷新冻结值。** 旧单次授权已执行完；下述修正候选为另外已获授权的新单次。不补采末次保存态、不重读相机、不修改原回执。

已有电脑文件分析已结束：`research/output/j3-snapshot-review-20261029/outcome.private.json`，本人答复“已完成”。三份文件指纹、身份匹配和只读结构均通过；前后RAM只有两个所选属性变化：第一镜像`02cf0b6c`（attr=192、长度/最大值13）仅推定reset变化，`02cf0b6e`（attr=64、长度/最大值4）仅当前值变化；后者是原有动态例外。未输出数据值或身份，原回执不变；20来源、253旧私人文件收尾一致。该只读入口现为`ENDED_FILE_COMPARISON_COMPLETE`，已用禁止重跑。

当时缺口是精确地址证据：需要确认`02cf0b6c`变化位置是否全部属于`02cf0b6e`已排除的4字节当前值，以及其余所选数据/reset是否完全保留。固定v2.1解析器依据`attr & 0x74`推定reset，0x80数组位未实现专门解码；不能由相邻编号直接推断共享地址，也不能直接忽略整个reset。该项现已完成，实际结论见下文；没有操作相机。

共享位置候选已完成离线实现：官方模板的reset区655005..655018包含动态当前值655008..655012；模板中可复现原比较拒绝，限定4字节处理后独立比较一致。`capturescope /2`绑定精确结构/位置并拒绝额外所选别名，通用BK4与写入规则不变；`capturefull`/独立检查升/2，拒绝旧/1回执。1245项公开回归通过；新只读文件核对4+5项检查通过。实际机身数据随后核对通过，证明见下文。

新文件核对已完成：`research/output/j3-alias-review-20261029/outcome.private.json`，本人确认“已完成”。三份原文件指纹/身份/独立候选一致；reset和动态当前值的变化都落在同样的两个物理字节655008、655009，其他所选当前值/reset无变化；布局未变，限定处理后RAM首末一致，初始RAM/保存态作用域也一致。原回执不改，20来源/260旧文件收尾一致，位置ENDED_ALIAS_PROOF_CONFIRMED。该只读入口已用禁止重跑。

**下一动作：日志已通过，等待本人实际收尾观察，随后验收J3。** 本人已选择“执行修正后的 J3 一次：已直连 MSC，仍为原厂 2.01”。 新包`research/output/j3-telemetry-alias-20261029/`冻结186来源、2操作文件，保留269旧文件；启动门槛绑定上述真实共享字节证明的精确指纹。13项准备检查通过（含共享动态变化＋独立子读取器完成、其他reset变化停止）；资产/CLI帮助/启动器语法通过。派发前位置READY_NOT_DISPATCHED、新日志不存在；186来源、2操作文件、269旧文件及真实共享字节证明指纹再次一致后，仅打开新单次终端一次，打开命令退出0。现为TERMINAL_OPENED_AWAITING_RESULT，实际设备执行/结果待日志确认；不得重开窗口、重跑operator/准备或补发命令。仍是固定74材料及有界复读/健康退出，不写程序、保存设置、加载模块或处理WBI；持续供电声明沿用。完成后按74份/首末守卫/退出/独立交付验收J3，再直接推进J4。

## 最新J2实测结果

180来源、3操作文件、208旧私人文件派发前及收尾均核对一致，单次终端只打开一次。结果`/7`为PROBE_COMPLETE，采集退出0、独立摘要退出0，无错误，四项本地清理true。普通及服务认证、快照验证、服务停止确认、普通USB返回均true；protocol_outcome_unknown=false。

独立读取器确认1份2390264字节材料，文件指纹和身份重验均true，120事件链一致。SERVICE_STOP控制状态为PIPE、边界COMPLETE，确认依据为NORMAL_RETURN；不将PIPE记为ACK。正常返回等待16次轮询后found，最后被动观察确认同端口唯一稳定普通设备。未打开第三句柄或重查返回身份；通用操作图/硬件证明、完整程序指纹、完整备份、恢复与写入标志仍false。

本人反馈：“已完成，重选过msc; 当前msc模式中，指示灯熄灭”。记录终端完成、重新选过MSC、灯灭和MSC界面；未确认拔线、冷启动或新拍。结果位于`research/output/j2-identity-stop-20261028/device-outcome.private.json`，位置记录`ENDED_PROBE_COMPLETE`、`device_attempt_executed=true`、`node_accepted=true`。**该operator、启动器、生成器和准备测试均已用，禁止再运行或刷新冻结值。** 已有文件身份复核入口也已用；没有补发设备命令。

以上满足J2有限快照验收、关闭R3；完整材料仍需J3/J4。旧失败记录不升级。J2收尾时已核对其执行源码一致；此后J3实现另建冻结清单，不刷新J2已用证据。

## 版本3候选及已有文件检查（历史）

178来源、3操作文件、176旧文件派发前及收尾均核对一致，单次终端只打开一次。普通及服务认证成功，READ_RAM_SNAPSHOT有ACK；独立读取确认1份2390264字节材料，指纹匹配。DECODE_SERVICE_IDENTITY为ValueError；随后按健康路径尝试一次SERVICE_STOP，返回USBError(-9/32)，不重试、不补STOP或枚举。采集退出1/NEEDS_REVIEW、摘要退出0、78事件链一致、四项本地清理true；protocol_outcome_unknown=true，快照未验收、身份未解析、普通返回未观察。

本人实际反馈为终端已结束、指示灯熄灭，屏幕停留“选择连接模式”界面；不能把该画面当作普通USB身份验证。未确认拔线、冷启动或新拍。结果位于`research/output/j2-header-v3-20261028/device-outcome.private.json`，位置记录为`ENDED_NEEDS_REVIEW`、`device_attempt_executed=true`、`node_accepted=false`。**该operator、启动器、生成器和准备测试均已用，禁止再运行或刷新冻结值。**

只读已有文件分析已在本人终端执行并结束：`research/output/j2-snapshot-review-20261028/inspection.private.log`。文件指纹再次一致；两个BK4候选位于0和970752，大小968981及1419512，校验和均正确。两者均被当前`OVERLAPPING_STORAGE`规则拒绝，导致无有效镜像、身份解析未进入。尚不能断言共享存储合法或完整格式通过。下一步核对固定上游与具体重叠结构；不输出属性值/身份、不改原始文件、不访问相机。检查脚本4项离线验证通过，冻结179来源，正文仅留在原管理员目录。

补充布局核对已完成：`research/output/j2-snapshot-layout-20261028/inspection.private.log`，6项离线测试、180来源收尾一致。两个镜像分别有4348/26处非相同范围重叠，示例涉及推定reset区；第一镜像存在4字节身份字段。新专用身份路径验证镜像/校验和/全部表指针边界，只复制第一镜像目标字段，不判断所有属性独占写范围；通用设置解析继续严格拒绝重叠。

已有真实文件身份复核已完成：`research/output/j2-identity-stop-20261028/existing-identity-validation.private.log`，181来源与3操作文件收尾一致。identity_decoded=true、independent_property_match=true、original_fingerprint_matches=true；general_settings_parsed=false、original_receipt_changed=false、device_operations=false、node_accepted=false。没有输出身份值，不升级旧NEEDS_REVIEW，不把这次电脑文件复核当成新相机运行。

## 读取边界诊断结果（历史）

派发前177来源、3操作文件、160旧文件及新日志不存在核对一致，单次终端只打开一次。两侧START为PIPE/COMPLETE、两侧认证成功，SDK完整返回首个12字节包头，在READ_RAM_SNAPSHOT的FEED/HEADER_PROFILE处抛出ValueError。真实字段为size=2390264、pfunc=64、sequence=1、version=3、micon=0、offset=0、response=0；实际拒绝项是version，不是claim或该次SDK读取。

采集退出1/NEEDS_REVIEW、独立摘要退出0、76事件链一致、1个0字节文件、四项本地清理true；正文未读出，快照未验证、身份未解析，协议结果未知，未执行STOP或普通USB返回。本人明确补充“正常结束”的意思是灯熄灭正常、屏幕显示影像；不再重复询问这次收尾。未确认拔线、冷启动或新拍。

177来源、3操作文件及160旧文件收尾一致。结果位于`research/output/j2-read-boundary-20261027/device-outcome.private.json`，位置记录为`ENDED_NEEDS_REVIEW`、`device_attempt_executed=true`、`node_accepted=false`。**该operator、启动器、生成器和准备测试禁止再运行或刷新冻结值。** 此后源码变化只冻结到新候选。

## 服务START候选结果（历史）

派发前176来源、3操作文件、144旧私人文件及新日志不存在再次核对通过，只打开服务START候选终端一次。普通START和服务START均为PIPE/COMPLETE，普通及服务认证均成功，SERVICE_VERIFY有ACK。随后READ_RAM_SNAPSHOT记录ValueError、protocol_outcome_unknown=true；未执行STOP或普通USB返回。

采集退出1/NEEDS_REVIEW、独立摘要退出0、76事件链一致，材料文件1但snapshot_bytes=0、快照未验证、身份未解析。四项本地清理true不代表服务退出。现有回执没有读取内部边界或真实包头；错误项CLAIM_INTERFACE只表示最近宿主操作，不能认定claim失败，也不能由空文件推断包头检查失败。

本人回复“已结束，结束存取回到了正常界面……状态正常”，可记录终端结束、结束存取和正常界面；未单独明确7号灯是否灭，未确认拔线、冷启动、新拍或回放。不补写这些事实，不重新枚举、补STOP或重跑。

176来源及3操作文件收尾核对一致。结果位于`research/output/j2-service-start-20261027/device-outcome.private.json`，位置记录为`ENDED_NEEDS_REVIEW`、`device_attempt_executed=true`、`node_accepted=false`。**本候选operator、启动器、生成器和准备测试已用，禁止再运行或刷新冻结值。** 后续源码变化只冻结到新候选。

## 第一次J2尝试（历史）

本人明确选择一次J2并确认当时直连MSC、原厂2.01后，175来源、3操作文件、126旧文件及新日志不存在再次核对通过，只打开新终端一次。端点选择后的KERNEL_ACTIVE、CLAIM_INTERFACE与SERVICE_ARRIVAL均ACK，证明已通过服务接口接管；之后SERVICE_START为USBError(-9/32)。错误中的CLAIM_INTERFACE仅表示最近宿主操作，不能据此认定claim失败；旧回执没有START内部边界，仍不能断言错误必定来自控制调用。

采集退出1/NEEDS_REVIEW、protocol_outcome_unknown=true；服务认证、快照、STOP和普通USB返回均未完成。独立摘要退出0，72事件链一致、材料文件0，四项本地清理true；无通用操作图或硬件证明。本人确认进程结束、灯灭、屏幕显示影像，“相当于断开连接”。没有确认拔线，也没有重新枚举、补STOP、复位或重跑。

175来源和3操作文件在收尾核对一致；实际结果保存在`research/output/j2-first-snapshot-20261027/device-outcome.private.json`，原尝试为`ENDED_NEEDS_REVIEW`、`device_attempt_executed=true`、`node_accepted=false`。**原J2 operator、启动器、生成器及准备测试已用，禁止再次运行或刷新冻结值。**

## J1的实际证据与现场观察

本人明确选择一次接口观察，并确认直连MSC、官方原厂2.01。派发前174份来源、3份操作文件、112份旧私人文件一致且新日志不存在；只在本机终端打开新入口一次，管理员认证由本人完成。

- 普通START为PIPE/COMPLETE，普通认证成功；服务在同端口等待4次轮询后found。
- 服务打开、首次描述符读取和观察完成均有ACK。真实字段为Sony `054c:0336`、接口0/alt0、类255/子类0/协议0；依序四个bulk端点：`0x81 IN`、`0x02 OUT`、`0x83 IN`、`0x04 OUT`。
- 旧检查的“总数恰好2”和“唯一一进一出”为false，其余比较通过。实际结构为两组bulk，不是此前假设的额外interrupt。旧失败没有字段，不能断言两次描述符完全相同。
- 观察模式退出1/NEEDS_REVIEW符合设计；错误列表为空，四项本地清理true。独立读取器退出0，67条事件链与回执一致，材料文件0；没有运行通用操作图检查或提供硬件签名证明。
- 服务侧没有claim、认证、快照、STOP或普通返回观察。`protocol_outcome_unknown=false`不能代表服务退出；不将整体phase改成PROBE_COMPLETE。
- 本人确认进程完成、7号存取灯灭、照片菜单页面，“相当于MSC连接断开”。没有确认USB线拔除，不猜测当前枚举身份；冷启动、新拍、回放仍未验证。

上述满足J1受限信息验收，详见[J1报告](../docs/J1-SERVICE-INTERFACE.md)。收尾时174来源及3操作文件再次一致，随后J2源码变化另建冻结；没有补发设备命令。

持续高电量及USB供电声明`--maintained-power`沿用，不再询问电量；百分比null、自动测量false。最新收尾本人已明确当前MSC，但未来设备操作仍需当次现场条件，不能从旧菜单观察推定。密码只在本机终端输入，不猜测或更改权限设置。

## J2已验证范围与J3下一步

[J2候选说明](../docs/J2-FIRST-SNAPSHOT.md)：固定v2.1归档及9个认证来源成员核对通过。Generic驱动默认取每方向第一个bulk端点；认证/数据包使用默认通道，上游终端读写显式使用第二组。只在自制后端执行端点选择方法并检查调用AST，未访问USB。

有限probe现精确接受J1实测的完整、有序四端点结构，选择`0x81/0x02`；未知多组、重排、增删或字段改变仍拒绝。保留整份描述符的每次I/O前后检查，第二组改变也会停止。完整采集host及旧安装器继续使用原规则；没有改认证报文、固定哈希或程序指纹，也不自动选择第二组试错。J1观察比较旧规则的行为保持不变。

服务START固定来源对照确认：上游同一个start方法用于两侧，在GenericUsbException后继续认证。本项目仅在J1精确布局的首次服务START、实际SDK控制调用发生精确USBError(-9/32)时记录暂定PIPE，随后须完整服务认证才能解除pending。描述符前后检查、其他异常及后续认证仍严格拒绝，无重发/复位/延长预算；STOP使用下述独立规则。最新一次已走通完整服务认证，不追认旧错误内部位置或稳定性。

固定协议审阅核对17份来源，5个合成包头比较曾证明version/micon/offset检查差异；最新实测已明确只有version=3违反旧规则。包头版本不是固件版本，不能据此推定机身固件或正文格式。新候选只在精确J1布局服务认证完成后，允许唯一首个RAM请求的version=3；原0仍接受，其他版本、micon/offset、功能号/序号、长度/预算/内容/退出规则保持。原完整采集不启用该规则，详见[限定兼容说明](../docs/J2-RAM-VERSION3.md)。

版本3候选为已用`ENDED_NEEDS_REVIEW`，`/6`回执和原材料保持。身份及退出候选现为已用`ENDED_PROBE_COMPLETE`，180来源冻结、208旧文件保留；上述已有文件复核是另一个已用入口。`/7`增加STOP控制状态/边界/确认依据，独立读取器交叉核对事实和事件，不把PIPE写成ACK。

新STOP规则只在健康会话、快照身份已验证、精确J1布局及实际SDK控制调用精确USBError(-9/32)时暂定；缺同端口唯一稳定普通返回则保持未知。STOP前检查完整描述符，之后不查询消失中的服务接口，只检查本地期限/取消再关闭并被动观察。旧布局、未验证快照、其他错误、换端口/多设备、取消或记录失败仍拒绝；不新增请求/重试/期限，完整采集退出逻辑不改。旧错误没有内部位置，不能追认其控制成功。

J3已完成[接入审阅及候选初版](../docs/J3-COLLECTION-REVIEW.md)：新增`capturescope`、`capturefull`、`capturefullinspect`，复用J2接口/认证/退出及既有有界读取；固定74材料、341请求、14首末守卫，完整AP/CP指纹在采集内即时核验，首末身份/作用域及完整复读保留。新响应规则只对固定白名单接受0/3，其他类别尚未实测，非零micon/offset及其他版本仍停止。旧完整入口及其MSC身份/旧响应契约保持，不能运行旧命令或给probe直接加资源参数。

J3最终研究1189项、Mac39项、固定上游8项，共1236项公开回归通过；相关专项47项及独立摘要/宿主操作阶段补充后9项通过。新一次性准备在`research/output/j3-full-capture-20261028/`，185来源、2操作文件冻结、10项准备检查通过，保留233份旧私人文件；派发前位置状态为`READY_NOT_DISPATCHED`、相机日志不存在。已有文件成功结果已冻结到operator；该次已经结束，当前状态见上方“最新J3实测结果”，不再运行准备。

2026-10-29已有真实文件作用域核对完成：本人确认“已结束”，结果`existing-scope-validation.private.log`为原文件指纹/身份/独立作用域一致均true，两镜像选中属性6553/4项，2390264字节。20来源收尾一致，未输出属性值；full_settings_parsed、write_ranges_verified、device_operations、node_accepted仍false。结果及本人观察保存在`existing-scope-outcome.private.json`。该只读入口已用禁止重跑，输入冻结清单不刷新；新J3相机operator已绑定这一成功结果的精确指纹，并重新通过10项准备测试。

本次J3范围及当次直连MSC/原厂2.01已由本人确认且已执行完。本次范围为固定74材料、程序/资源复读、四快照身份/作用域、14首末守卫、健康时一次退出与同端口普通返回；不写程序、保存设置、加载模块或处理WBI。供电声明沿用。J3新完整流程和其他请求类别的响应仍尚未真机验证，不将J2或电脑文件通过当成完整采集成功。

后续J4仍独立核对完整材料来源/角色及指纹；不能将同端口返回说成返回身份重查，也不能将只读共享范围兼容当成写入范围已证。

## 私人记录与禁止重跑

J1实际结果在`research/output/j1-service-interface-20261027/device-outcome.private.json`；位置记录为`ENDED_NEEDS_REVIEW`、`device_attempt_executed=true`、`node_accepted=true`。原日志、操作文件、174来源冻结清单及准备测试保留。**不得运行J1 operator、启动器、生成器或准备测试；不得刷新已用冻结值。** 当前J2源码不再匹配J1来源清单属于预期，已用证据不变。

上次认证边界位置`research/output/auth-boundary-20261026/`仍为已用NEEDS_REVIEW：普通认证通过，服务等待9次、打开和描述符ACK，随后旧接口检查ValueError；76事件链一致但没有描述符原值。收尾本人确认灯灭/标准界面；隔约5小时补读电脑记录时相机未连接，随后重新连接。补读只访问旧文件，不属于新的设备检测。

上次电脑读取器初版遗漏3个probe操作名而失败；独立v2修正后退出0，原失败和设备记录均保留。这不是第二次相机失败。旧173来源冻结清单不更新；详见[认证历史报告](../docs/AUTH-BOUNDARY-REVIEW.md)。

第67/69/71/77/79轮已用准备继续禁止重跑，第72轮暂停。第79轮NORMAL_VERIFY／USBError(-1/5)、UNKNOWN、0快照的[历史记录](LUT链路调查记录-第七十九轮.md)及提交`6c7011d`保持原义；此后普通认证成功不证明偶发USBError已经修复。管理员原作业和回执只读保留，不上传身份、原始材料、私人日志或操作文件。

## 验证与发布

版本3候选派发前1190项公开回归、27项准备检查通过，实际取得非空文件、78事件链一致；旧认证/接口/读取边界尝试及其验证数见[总计划J2工作包](../plan.md)。身份及退出候选派发前1204项公开回归、31项准备检查、2项已有文件复核测试通过；最新同次实测PROBE_COMPLETE、120事件链、身份及退出闭环通过，J2已验收。验证命令见总计划；收尾文档改动只做链接/公开范围/格式检查，不重跑已用入口或准备。未提交或推送。

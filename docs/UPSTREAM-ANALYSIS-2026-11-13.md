# 上游进度与本地接续分析（2026-11-13）

**结论：上游已从旧版单表／多阶段导入扩展到3.10静态外观与完整原生拟合，但正式Release仍为v3.0.3。当前应吸收有明确反例的流程修复，并建立新格式的离线识别边界；不将整套dev运行时替换进既有Astia25%单槽包。** 本地仍处于J5，尚未完成导入、实拍和实际恢复。

本次核对GitHub分支、发布、提交、公开源码及相关讨论。日期按北京时间／新加坡时间（UTC+8）。[机器可读快照](../research/upstream-status-2026-11-13.json)仅用于研究追溯，不是新依赖锁。相机、备份、旧一次性脚本和私人工作包均未操作；已有未提交开发保留。

## 1. 最新版本与相关项目

| 项目 | 本次核实的版本／提交 | 进展与本地意义 |
| --- | --- | --- |
| [QAQLeonard/a7c2-tools](https://github.com/QAQLeonard/a7c2-tools) | 原`a7c2-fl23-research`地址重定向到新名 | 仍是A7C II直接上游；不能把改名当作新的独立项目 |
| [正式Release v3.0.3](https://github.com/QAQLeonard/a7c2-tools/releases/tag/v3.0.3) | `782785641ca9f8b984940c7274b48706219e0da4`，10月23日12:59:59发布 | 最新公开Release未变；不将已准备的3.10包称为已发布正式版 |
| [main](https://github.com/QAQLeonard/a7c2-tools/tree/68a08af8e55da76714a9127fed7f18bcdf0979d4) | `68a08af8e55da76714a9127fed7f18bcdf0979d4`，11月11日 | 相对11月2日报告的main仅多1提交，改双语README及两份logo；该增量未改运行源码 |
| [dev](https://github.com/QAQLeonard/a7c2-tools/tree/e86ff3de980cdf38a1282637e7e94ce3b0f956ec) | `e86ff3de980cdf38a1282637e7e94ce3b0f956ec`，11月11日 | 相对旧dev `084a130f`多23个提交；集成3.10开发内容，见下一节 |
| [Hearts-Ace/sony-r5-colorlab](https://github.com/Hearts-Ace/sony-r5-colorlab/tree/06c35577255eddef641c695d179b0e6f699ffe62) | `06c35577255eddef641c695d179b0e6f699ffe62`，11月9日 | 独立色彩训练仓库；Mac Metal/MPS与Windows AMD ROCm流程、Hybrid响应和十二款导出；A7C II dev已借鉴数值流程，但使用C2自身标定 |
| [Hearts-Ace/sony-a7r5-custom-firmware](https://github.com/Hearts-Ace/sony-a7r5-custom-firmware/tree/d33aa69a239b3c4726ced8b52d548c1bbd5d7b48) | `d33aa69a239b3c4726ced8b52d548c1bbd5d7b48`，11月11日；4.59 | 自定义外观、声音、拍摄比例及六槽修复研究；README明确实体安装、启动、LCD和成片待验。目标为R5原厂4.00，不可移植偏移／响应到C2 |
| [injectiver/a7cr-creative-look-tools](https://github.com/injectiver/a7cr-creative-look-tools/tree/48f3cb6cb02a1ad1da29f12d7ca97bdad1cb310f) | `48f3cb6cb02a1ad1da29f12d7ca97bdad1cb310f`，10月21日；0.1.0-research | A7CR单机、Mac研究接口、离线DCP和照片分析；公开CLI没有通用install，六槽完整冷启动及实际回滚未记录完成。可参考证据分层，不复用设备代码 |
| [lzh2016zzz/a7cr-fl23-research](https://github.com/lzh2016zzz/a7cr-fl23-research/commit/43ba74441c8f10459ade41e84a379ad8005e6ef4) | `43ba74441c8f10459ade41e84a379ad8005e6ef4`，10月16日 | 仍为已知FL2/FL3研究基线，未见新的默认分支提交 |
| [YuuLuo/a7c2-service-preload](https://github.com/YuuLuo/a7c2-service-preload/commit/1619f938663a36d41e72302a8cfee89a0f6acd1a) | `1619f938663a36d41e72302a8cfee89a0f6acd1a`，10月15日 | 服务认证／临时执行研究基线未变 |
| [YuuLuo/a7c2-camera-tools](https://github.com/YuuLuo/a7c2-camera-tools/commit/f124d87c26110a82db54775bfa64a0843ff21410) | `f124d87c26110a82db54775bfa64a0843ff21410`，10月19日 | 默认分支仍为初始发布；此前认证契约审阅没有出现需要追入的新提交 |
| [751K/sony-look-bridge](https://github.com/751K/sony-look-bridge/tree/5959f8b3ec67fdcf728e30f00a84274b31fe13f0) | `5959f8b3ec67fdcf728e30f00a84274b31fe13f0`，11月12日 | 原`sony-a7m5-looks`已更名；扩展17机型的机外配置包、Daylight／Warm／Auto外观与ARW解码，不能视为这些机型的固件改装 |
| [fwindpeak/sony-arw-fl2-unlocker](https://github.com/fwindpeak/sony-arw-fl2-unlocker/tree/042d1a6a0d8d69639bf6ed9ed854145c9ca6b26d) | `042d1a6a0d8d69639bf6ed9ed854145c9ca6b26d`，11月9日 | 相对11月2日审阅提交多18提交，增加网页RAW解码／WebGL渲染、16-bit TIFF及普通JPEG输入；本轮未实际显影或验证像素精度 |
| [MDHan/a7c2-fl23-macos](https://github.com/MDHan/a7c2-fl23-macos/commit/41950d3eab53e0b801f315af07505a2d0d3f76af) | `41950d3eab53e0b801f315af07505a2d0d3f76af`，10月21日 | 最新提交记录用户重试安装反馈；不扩大本仓库通用prepare/install/restore验证范围 |
| [ma1co/Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE/commit/a82f5baaa8e9c3d9f28f94699e860fb2e48cc8e0) | `a82f5baaa8e9c3d9f28f94699e860fb2e48cc8e0`，2022年8月18日 | 默认分支仍与已固定通信来源一致，无须为追新更换协议依赖 |
| [fwtool.py PR #52](https://github.com/ma1co/fwtool.py/pull/52) | head `3955d7890fc38daf942bb52827599bfe35de4a14` | CXD90057支持仍为开放、未合并PR；可用于离线容器研究，不能写成主线已合并或C2完整更新器已验证 |

以上是默认分支／指定dev的观察，不宣称所有fork都没有更新。GitHub比较API的dev文件列表达300项上限，不能将这300项当作完整文件总数；本报告只对实际读取的文件作代码结论。没有运行上游全量测试、下载Release程序或执行其安装器。

## 2. 上游新增开发内容与证据层级

### 完整原生拟合和配对文件

上游[更新日志](https://github.com/QAQLeonard/a7c2-tools/blob/e86ff3de980cdf38a1282637e7e94ce3b0f956ec/docs/zh-CN/changelog.md)记录：11月10日色彩转换接入Hybrid流程，组合十二起点原生拟合、最多五轮网格与三轮Gamma冻结叠加；11月11日整合说明固定交付版本3.10。日志中的3.0.5色彩阶段不等于另有一个最新正式Release。

`a7c2-creative-look/2`除了原有1215字节网格，还携带`edit_native`：128个Gamma纵坐标、曲线横轴、276字节矩阵、8项CC1、基线及来源摘要。上游保留旧`/1`，其中`native_photo`也可能携带额外曲线／矩阵／色度。**两种格式都不能仅因色表长度相同就降格成本地单表。** 这些差异由[lookfile.py](https://github.com/QAQLeonard/a7c2-tools/blob/e86ff3de980cdf38a1282637e7e94ce3b0f956ec/src/looks/looktool/lookfile.py)、[editrecipe.py](https://github.com/QAQLeonard/a7c2-tools/blob/e86ff3de980cdf38a1282637e7e94ce3b0f956ec/src/looks/looktool/editrecipe.py)和[photofull.py](https://github.com/QAQLeonard/a7c2-tools/blob/e86ff3de980cdf38a1282637e7e94ce3b0f956ec/src/looks/looktool/photofull.py)相互印证。

配对导出现在包括同主干DCP和A7Look。Windows默认六款为NC、CC、NN、Astia、理光正片和负片；完整41款及图标副本单独分发。数量和包准备状态来自上游记录，本轮没有下载资源包逐份验真。内嵌DCP用于电脑端RAW匹配，不是把DCP写入RAW原始像素；目录的41款也不证明41款都完成了本机、跨光源或Adobe显影验收。

对本地的意义：完整强度Astia／GR单表拟合不达标不再只能通过减弱强度处理，多阶段拟合值得下一步公平比较。但目前没有在同一输入域、同一参考／独立样本上重跑对比，不能宣称新算法已经解决本地误差问题；Astia25%既选目标仍保留。

### 静态外观、持久文件API和冷加载

上游[开发说明](https://github.com/QAQLeonard/a7c2-tools/blob/e86ff3de980cdf38a1282637e7e94ce3b0f956ec/docs/zh-CN/development.md)将普通生成器切换到CP固定区：1.5 MiB代码、2 MiB状态、512 KiB外观数据，菜单仍为六槽。该范围是新运行时设计，不是给本地原v2.1包加几个参数。

11月9日决定取消生产路径的即时刷新：API只更新持久文件，返回`pending_reload`、`live_reload:false`、`runtime_verified:false`；启动标识改变只说明观察到重启，不能证明CP、图标或名称缓存已装载。固定版恢复依赖刷固件，旧USB区域恢复没有扩展到固定源。这个恢复差异直接影响是否值得迁移。

上游记录了原生片段、文件后端及分层VM的完整读回、OFF和重新装入检查；同时明确RAM块设备、诊断init和模拟寄存器不等于NAND、完整AP/CP启动、实体断电加载、视频或长期稳定。这些均是**上游声明的限定证据**，不是本轮独立复现实验，也不是本机验证。

### 菜单图标、SSH和固件生成

`menu_icon`为26×19灰度PNG蒙版；API／SSH协商图标能力，USB direct仍拒绝图标文件。[iconfile.py](https://github.com/QAQLeonard/a7c2-tools/blob/e86ff3de980cdf38a1282637e7e94ce3b0f956ec/src/looks/looktool/iconfile.py)与开发说明一致；格式说明中“USB／SSH均拒绝图标”的文字已落后于较新的开发说明，因此本报告按具体路径区分，不笼统说所有传输都支持。

本地固件组合、自有签名／更新器信任、Wi-Fi触发SSH、声音及竖屏是另一组扩展。它们涉及更多分区、恢复材料和启动条件，超出当前单槽技术验证范围。本次不引入这些机制，不更改相机固件版本或身份检查；手机APK／Windows包准备与iOS项目存在也不等于已有可安装IPA或正式Release。

### 最新反馈与未合并建议

- [#66](https://github.com/QAQLeonard/a7c2-tools/issues/66)中作者回复相关视频线条问题已修复、下个版本更新；最新正式版仍是3.0.3，因此不能推断修复已进入已发布包或全部视频模式已验收。
- [#64](https://github.com/QAQLeonard/a7c2-tools/issues/64)持续服务USB身份的根因仍未得到确认。dev修正了退出错误被吞和普通USB返回确认；本地继续分别验证主体、服务停止及普通身份返回。
- [PR #59](https://github.com/QAQLeonard/a7c2-tools/pull/59)仍开放，宽泛会话字段规则不作为放宽本地设置保护的依据。[PR #40](https://github.com/QAQLeonard/a7c2-tools/pull/40)为A7CR文档／工作流，不是C2代码升级。
- 预拍摄、FHD画质、Wi-Fi Aware、直方图与水平仪同屏等研究分支或需求不能计为已交付功能。

### 机外色彩支线的变化

751K项目现为[Sony Look Bridge](https://github.com/751K/sony-look-bridge/blob/5959f8b3ec67fdcf728e30f00a84274b31fe13f0/README.md)，提供Capture One、Camera Raw／Lightroom、DxO及独立S-Log3视频输出。README区分日光、暖光与随白平衡混合的Auto配置，并明确新的机型包使用A7 V输入标定，A7C II只记录了ACR中ST／FL2检查。对本地最有价值的是**输入标定与光源依赖必须分开**：不能将机外跨机型配置包或少量ACR样本当作C2原生响应的普遍证明。视频S-Log3输出也不能直接替换照片ST输入。

ARW Unlocker的[实际渲染入口](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/042d1a6a0d8d69639bf6ed9ed854145c9ca6b26d/web/src/components/LookStudioModal.jsx)已调用`SonyRawDecoder`、WebGL色彩渲染和JPEG／TIFF导出；[解码模块](https://github.com/fwindpeak/sony-arw-fl2-unlocker/blob/042d1a6a0d8d69639bf6ed9ed854145c9ca6b26d/web/src/core/rawDecoder.js)已存在。因此[11月2日旧审阅](SONY-ARW-FL2-UNLOCKER-ANALYSIS.md)中“网页没有重新显影”的结论仅适用旧提交。本轮没有复现其精度／性能宣称，也没有重新验证所有ARW保留问题；仍不批量处理唯一原片，不将3110字节参数块称为已证明的任意机内3D LUT执行。机外参考生成可后续独立比较，当前不导入其Agent安装器或修改机身。

## 3. 本次已经落地的本地修改

### A. 离线A7Look能力检查

新增[检查器](../lutphoto/a7look.py)及现有离线CLI子命令：

```sh
.venv/bin/python -B -m lutphoto inspect-a7look /path/to/style.a7look
.venv/bin/python -B -m lutphoto inspect-a7look /path/to/style.a7look --require-table-only
```

| 输入 | 检查结果／边界 |
| --- | --- |
| `/1`，合法1215字节signed7表，无额外设备阶段 | `table_only_representation:true`，仅说明表示形式可由单表描述；没有新增本地导入器 |
| `/1`＋`native_photo` | 标记额外原生后端缺口，不丢弃该字段 |
| `/2`＋`edit_native` | 标记完整原生运行时缺口；拒绝缺失edit或混入legacy阶段 |
| 带`menu_icon` | 标记图标后端缺口，不能按纯色彩文件放行 |
| 未审阅顶层字段 | 列出字段并阻止单表判定，避免未来格式静默降级 |
| 内嵌DCP／来源参考 | 仅列元数据存在及必要摘要，不解码、提取或输出内嵌内容 |

检查限制16 MiB，拒绝重复JSON键、非有限数、错误型号／版本／ST、非法base64、长度或signed7值。**只验证外层及色表；额外阶段与附件仅识别schema，其内容和数值尚未验证。** 源文件自带的实机验证声明不被信任，报告始终保留`full_document_validated:false`、`local_import_available:false`、`camera_compatibility_verified:false`。不把这个检查器用作安装批准。

默认退出0表示完成检查，1表示非法输入／读取失败；加`--require-table-only`后，存在额外设备阶段／图标／未知字段返回2并保留JSON结果。没有导出表、重新拟合、改源文件或访问设备的动作。程序只依赖标准库。

### B. 模块清理保留证据

审阅上游[devicesession.invoke](https://github.com/QAQLeonard/a7c2-tools/blob/e86ff3de980cdf38a1282637e7e94ce3b0f956ec/src/looks/looktool/devicesession.py)发现，其会先核对整个已拥有临时集合，再删除worker／请求，最后删除报告。本地此前先删报告，再检查后续文件，存在后续失败时过早丢掉机内报告的问题。

本次在[workerinvoke.py](../lutphoto/workerinvoke.py)的既有流程实现：

1. 报告已验证且落盘后，先读取核对所有4个本次临时文件；任何内容冲突都保留全部文件。
2. 删除前重新核验已保存的电脑端证据；本地报告损坏时不删除机内证据。
3. 再逐文件检查、记录意图、删除并确认不存在；worker／请求先清理，主报告最后删除。观察模块的probe也在主报告之前清理。
4. 晚发生的内容变化或删除失败立即停止，仍不重发触发、不自动恢复、不处理历史未知文件。

这没有引入上游自动清理历史任务、重新认证或降低完整指纹门槛。双报告清理不是跨文件原子事务，最后一次删除／主机落盘仍可能失败；保留既有停止和失败证据，不能据此声称断电恢复或真实清理已验证。

### C. 相应预算修正

新增全文件预检，每次调用增加8个分帧请求；使用统一`request_bound(kind)`同步设置、WBI、整体清单及已有`jobrun`草稿的核验计数。

| 场景 | 修正前 | 本次保守上界 |
| --- | ---: | ---: |
| 单次程序／名称／WBI | 64 | 72 |
| 单次模型／启动观察 | 62 | 70 |
| 三项设置变化阶段 | 496 | 512 |
| 两次启动观察＋可选WBI | 188 | 212 |
| 新连接核验草稿主体 | 390 | 398 |

自制SDK实测设置阶段508次，保留触发文件时512次；WBI子流程206／212次。**512是原全会话上限，设置阶段恰好占满不等于可拼成完整安装；先前已有请求就不能进入该阶段。** 测试覆盖只剩511请求时在任何设备交换前拒绝。独立总预算与完整执行器仍待审阅，未提高、重置或续期原限制。

按既有官方模板清单作纯计数推导，安装／恢复由1489／1361变为1569／1425；代入三项设置变化则1576／1432。这里没有重跑封存的官方模板构建或本人真实包，不能记作新材料重验。载荷仍由原每worker 8 MiB上界容纳，认证、返回和实机时间边界也没有因此完成。

## 4. 本地路线决定与下一步

| 项目 | 决定 | 原因／后续验收 |
| --- | --- | --- |
| Astia25%／槽1／原v2.1程序基线 | 保留 | 目标、逆向及已完成真实材料不重建、不刷新旧冻结 |
| 模块清理与预算 | 本次已实现、离线验证 | 有具体失败反例，可在既有框架修正，无须替换固件资产 |
| 新A7Look `/2` | 本次仅检查；随后做独立离线格式／色彩比较 | 先建立完整参数保留、同域误差及逆向范围，不能只复制网格 |
| CP静态外观／菜单图标 | 暂不迁入 | 改变运行布局、启动和恢复路径；需要完整迁移／逆向及实际验收计划 |
| SSH／更新器信任／多功能固件 | 不纳入首个单槽交付 | 扩展设备作用域，与当前最小目标没有必要依赖 |
| R5／A7CR方法 | 参考研究／验收方式 | 不迁入跨机型偏移、固件指纹和响应系数 |

当前工作区在11月7日交接后已有未提交`jobrun.py`／`jobcapacity.py`草稿。本次保留这些成果，只修正其中与新清理开销直接相关的核验计数；**文件存在不等于执行器已验收**，没有新增设备CLI或完成全作业故障测试。本轮回归通过也不能把草稿标成安装／恢复就绪。

下一项具体工作仍是收口现有J5外层调度：核对各已知阶段的真实调用顺序、独立整套预算、正常退出及新连接证据；并将上游新运行时的恢复差异纳入决策。完整原生拟合采用独立新项目／新输出作公平比较，不修改Astia25%旧包。现场实时源、独立介质及摄影标准仍是J5阻塞；本轮无需连接相机。

## 5. 来源、许可与实际验证

QAQLeonard、ma1co、YuuLuo、lzh2016zzz、MDHan、Hearts-Ace及A7CR适配者的贡献分别归原作者。格式和清理行为参考明确的dev提交；本次没有复制上游运行模块／新固件资产／色彩标定库，不把dev声明为MIT。上游当前声明PolyForm Noncommercial，旧固定版本及第三方许可分别保留；Color Lab目录也有独立许可，不能按根目录MIT概括。详见[致谢](../ACKNOWLEDGEMENTS.md)。

| 本次执行 | 实际结果 |
| --- | --- |
| `.venv/bin/python -B -m unittest research.tests.test_a7look research.tests.test_workerinvoke research.tests.test_runtimeobserve research.tests.test_slotsettings research.tests.test_reloadstate -q` | 74项通过；包含19项本次新增用例，覆盖格式降级拒绝、隐私字段不导出、清理冲突／晚变化／主机证据损坏／删除失败及预算 |
| `.venv/bin/python -B -m unittest discover -s research/tests -q` | 1337项通过，108.424秒 |
| `.venv/bin/python -B -m unittest discover -s tests -q` | 39项通过 |
| `.venv/bin/python -B -m unittest discover -s .upstream/a7c2_fl23_preview/tests -q` | 8项通过；全量共1384项，不与专项重复相加 |
| `.venv/bin/python -B -m lutphoto --help`及`inspect-a7look --help` | 均退出0，命令与文档一致 |
| `.venv/bin/python -B -m macfl23 check` | 固定源码／资产检查通过，不连接相机 |
| 自制设置夹具的操作清单重新计算 | 三变化1576／1432、零变化1569／1425；不是私人包重验 |
| 修改范围、文档与固定锁检查 | 对照本轮开始的406份公开工作文件摘要；仅修改本报告所列范围，8份锁文件保持；本地链接、代码围栏、公开路径及`git diff --check`核验 |

首次专项回归有1个旧“零设置写入”预算断言仍写489；新增两次预检后应为505，修正该预期后上述完整回归通过，生产上限未放宽。没有运行上游dev测试／GUI、真实新格式素材拟合、机内ARM、USB或任何写入／恢复操作。J5仍未通过，本次未提交或推送。

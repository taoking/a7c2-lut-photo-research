# 上游拉取与借鉴分析：2026-11-02

**结论：优先借鉴实际执行链、写前运行态同步和有证据的阶段恢复；保留本项目固定身份及备份边界，不整体替换成上游桌面安装器。** 当前最有价值的工作是补齐J5执行器；完整A7Look多阶段拟合是下一条色彩升级路线。预览切换修复需要在首次写入前做兼容性决定，不能留到实拍时才发现。

本次只拉取公开源码、审阅公开讨论和执行离线检查，没有相机操作，没有运行安装器、下载私人诊断附件或读取机身备份。分析不推进J5–J8验收，不改变已选Astia 25%／槽1／`Astia25%`，不重跑旧入口。当前事实见[交接](../research/HANDOFF.md)和[已选单槽包](J5-SELECTED-SLOT.md)。

## 1. 拉取结果及版本界线

独立工作副本位于本项目同级的 `../a7c2-fl23-research/`；没有将上游合入本项目或改写本项目remote。使用部分克隆，main当前工作树已检出完整；历史blob按需获取，没有下载Release安装包或展开子模块。

| 对象 | 固定提交 | 本次核实结果 |
| --- | --- | --- |
| [最新正式版v3.0.3](https://github.com/QAQLeonard/a7c2-fl23-research/releases/tag/v3.0.3) | `782785641ca9f8b984940c7274b48706219e0da4` | 2026-10-23 12:59:59北京时间发布；查询时无更新正式版 |
| [main](https://github.com/QAQLeonard/a7c2-fl23-research/tree/ef7db116e13e37be91e9af20360dc9bba8d64a9b) | `ef7db116e13e37be91e9af20360dc9bba8d64a9b` | 最新提交10月25日；与11月1日素材调查所读main相同 |
| [dev](https://github.com/QAQLeonard/a7c2-fl23-research/tree/084a130f47b414156ed69c75421665c2562afffa) | `084a130f47b414156ed69c75421665c2562afffa` | 最新提交10月29日03:56；比main多49个可达提交，含合并历史，不等于49项已验证功能 |
| 本项目原生拟合／契约来源 | `7e54d60b458847f1befa6cfd614fbf004b8b0b90`（v2.1） | 固定锁保持；不能将新源码当作已进入运行时 |
| 本项目检查基线 | `6c7011dd12c1d3530a55f5657d6872c70de9a6c1`及既有工作区 | 比较包含此前未提交实现；本轮开始保存371份公开工作文件摘要 |

`git diff v3.0.3 main`只涉及9份文档、许可和打包规格文件；`src/`、`calibration/`、`conftest.py`没有变化。因此main的新日期不表示它已包含dev的修复。当前远端开发分支名为`dev`，不能沿用[10月24日报告](UPSTREAM-PROGRESS-2026-10-24.md)中的`develop`快照。

## 2. 对当前J5最直接的借鉴

| 优先级 | 上游实现／证据 | 本项目现状 | 建议 |
| --- | --- | --- | --- |
| P0 | `devicesession.invoke`：意图落盘、暂存及读回、单次触发、报告验证、精确清理 | 程序／名称worker已绑定和编译，完整SDK执行器仍缺 | 按现有组件接通真实链路；未知结果停止，不重发触发命令 |
| P0 | `direct.prepare_look_settings`、`runtimebindings`：程序写入前保存所选ST并同步运行模型 | `settingsplan._chain`仍为名称→程序→设置；快照不是运行模型证据 | 先完成顺序、运行同步及逆向的专门审阅，再验收执行器 |
| P0 | 13字节属性数组的限定变化；设置失败的证据化续接 | 本地九字段目标只描述已审设置；`classify`只有离线值分类 | 核对原厂setter的连带变化，不通过扩大白名单绕过差异 |
| P0 | dev预览状态收尾及pending上传兼容 | 固定v2.1运行基线与3.0.3相关旧基线相同 | 首写前决定是否需要独立迁移；不能静默替换已冻结包 |
| P1 | `compilelook`＋`photoformat`的四阶段联合拟合 | 当前为DCP参考→CUBE→1215字节原生表，完整强度拟合有失败 | 首个单槽闭环后，独立评估多阶段格式和写入范围 |
| P1 | `settingsresume`／`directresume`按完整证据恢复特定阶段 | 有逆向包和分类，没有真实恢复闭环 | 借鉴分阶段恢复条件；不把原／目标混合值直接当作续写许可 |
| P2 | 本地JSON发布重试、文件错误分类、界面状态分离 | 新日志组件已有目录同步；GUI并非当前阻塞 | 保留本地更强检查，吸收明确诊断；暂不扩成全功能桌面应用 |

### 2.1 执行器：复用真实调用契约，减少另造框架

[固定执行入口](https://github.com/QAQLeonard/a7c2-fl23-research/blob/782785641ca9f8b984940c7274b48706219e0da4/src/looks/looktool/devicesession.py)值得逐项对照：

1. 检查临时命名空间和preload冲突，持久记录暂存意图；上传worker／请求后逐字节读回。
2. 先记录执行意图，再上传`libJit.so`触发一次；保存原始报告，按模式验证完整结果。
3. 触发、报告读取或解析异常时标记未知；不清理未知执行、不重复写入。
4. 成功后只删除内容仍与本次预期一致的临时文件，并确认删除结果；随后还需完整程序、资源和设置读回。

本项目的`programworker`、`nameworker`、`captureowned`、`capturestore`和`customjournal`已有可复用基础。`customhost`只是编译／ELF检查，`customjournal.simulate`不是实际执行记录。J5应交付一条有限的真实执行／恢复路径，继续增加模拟层不能代替它。[现有缺口表](J5-OFFLINE-PREPARATION.md#固定v21执行路径审阅)

### 2.2 保存ST和运行ST是不同的状态

上游3.0.3记录过同一机身第4槽“保存ST、运行BW”，其原厂菜单函数调用恢复了ST图标和彩色预览；这是上游单机记录，不是本机验证。[发布时更新日志](https://github.com/QAQLeonard/a7c2-fl23-research/blob/782785641ca9f8b984940c7274b48706219e0da4/docs/zh-CN/changelog.md)

源码确认`prepare_ap_settings`即使发现备份值已经是ST，也会调用运行模型同步。同步worker检查原厂函数签名，按加锁、绑定、通知顺序工作，并核对未选基础外观和当前选中项未变。[runtimebindings.py](https://github.com/QAQLeonard/a7c2-fl23-research/blob/782785641ca9f8b984940c7274b48706219e0da4/src/looks/looktool/runtimebindings.py)

这与本地[settingsplan.py](../lutphoto/settingsplan.py)的离线九字段处理存在明确能力差距。**两份BK4快照都为ST不能证明原生AP菜单／预览模型已经同步。** 本次测试确认上游在同步失败时阻止程序写入；没有执行或仿真该原生worker本身。

建议J5新增具体验收：程序写入前如何证明所选保存态与运行态一致；同步失败时停在哪一阶段；先改ST后程序尚未写入的中间态如何精确撤销。已有目标包仍保留为旧审阅成果，若操作作用域或契约变化，另建新版本，不刷新已用冻结。

### 2.3 数组变化与“只补设置”的恢复

上游限定接受所选基础外观相邻的13字节、attr=`0xc0`数组：只有发生变化的元素等于该槽目标值才允许；其他值、属性、长度、未选字段及CP保护单元继续拒绝。该数组问题与我们J4修正的“数组reset长度”不是同一问题，后者通过不证明前者已处理。[数组检查与回归](https://github.com/QAQLeonard/a7c2-fl23-research/blob/782785641ca9f8b984940c7274b48706219e0da4/dev/desktop/test_runtime_attributes.py)

`settingsresume.eligible`要求特定失败阶段、程序／名称完整读回、完整运行绑定报告、精确事件顺序及清理证据；续接另建事务、重新核对当前内容，且不能调用程序或名称写入器。值得借鉴其“证据决定剩余步骤”的方式，不能照搬上游job schema或把本地`KNOWN_MIXTURE`升级成可恢复。[settingsresume.py](https://github.com/QAQLeonard/a7c2-fl23-research/blob/782785641ca9f8b984940c7274b48706219e0da4/src/looks/looktool/settingsresume.py)

## 3. 预览修复与当前固定包的关联

dev合入[预览状态收尾修复](https://github.com/QAQLeonard/a7c2-fl23-research/commit/60a705b59118f9d897ed3e8d86eb0db430a85ce4)，随后[与pending上传路径整合](https://github.com/QAQLeonard/a7c2-fl23-research/commit/dfa8cfa3a0afa87fa35753b24ab720189fb2b8d5)。它处理从官方外观快速切到自定义外观时旧更新状态未结束的问题；已有一位测试者反馈改善，组合版本、其他机身及长期覆盖仍未完成。底层机制仍有推断成分，不能称为完整证明。[dev更新日志](https://github.com/QAQLeonard/a7c2-fl23-research/blob/084a130f47b414156ed69c75421665c2562afffa/docs/zh-CN/changelog.md)

本次在核验v2.1归档及runtime资产摘要后，对比公开资产，未读取本人程序：

| 基线 | `cp_zero_tables_sha256` |
| --- | --- |
| 本项目固定v2.1及上游main／3.0.3 | `45c53a7a32190582ed985b4f6aa9fd878f014296d06d2710a6d3967ece4bf623` |
| dev | `df2161161335f7b6ccc10c7da02f4dcbf1b8a34d015fe853634ee808ee8ccac4` |

stock来源补丁在helper窗口内覆盖的254字节，v2.1与main摘要同为`5509038f33bf9ef43aab791b0b05c0e6b48a16022adf2e98a8967d92a16fff1b`；dev变为`a605ba0cc36a391ac942e84a74c66f00433f84099f693c918cf5b6fc6547be53`。这是资产相同／不同的证据，不能单独证明本机必现卡顿。

**借鉴意义：我们不能把这个问题视为只发生在新版的无关问题，也不能直接粘贴dev偏移。** 若决定采用，必须独立核对helper、pending／gamma／mapping、完整程序身份、运行映射、迁移与逆向；重新生成目标及恢复包，保留旧包。若暂不采用，也须在J5中记录明确决定，J7加入快切、EVF／LCD及相关拍摄模式验收。当前没有修改任何固定哈希、偏移或程序包。

## 4. 色彩路线：完整A7Look比单张表多了什么

上游[compilelook.py](https://github.com/QAQLeonard/a7c2-fl23-research/blob/782785641ca9f8b984940c7274b48706219e0da4/src/looks/looktool/compilelook.py)输出1215字节表及`a7c2-native-photo-relative/1`增量；[photoformat.py](https://github.com/QAQLeonard/a7c2-fl23-research/blob/782785641ca9f8b984940c7274b48706219e0da4/src/looks/looktool/photoformat.py)另描述普通／照片两套曲线、矩阵和色度记录。联合拟合时各阶段共同承担误差，单独抽取1215字节不能保留完整风格。

本项目Astia完整强度未达门槛，而明确25%混合版通过暂定模型检查；这说明当前路线下有容量／模型问题值得研究，**不证明多阶段路线必然达标**。更丰富的可调阶段有望改善拟合，但仍需同输入域、同目标、同独立样本的公平比较与真实照片验证。不能将上游虚拟模型误差与我们当前指标直接排位，也不能用新版格式绕过已有门槛。

建议保持已选Astia25%作为首个单槽技术验证目标；完成J6–J8后，再单独评估多阶段数据、来源追溯、作用域、逆向和拟合收益。原始DCP传感器矩阵、空间镜头校正和完整Adobe显影并未因此获得支持。素材及当前兼容边界详见[DCP接入](DCP-REFERENCE-OFFLINE.md)。

## 5. 恢复、USB与近期反馈的实际意义

- **单槽逆向、恢复ST、恢复原厂功能是三件事。** 上游桌面`direct`路径不强制完整备份，恢复ST也不还原旧配方；原厂参考只覆盖项目区域，仍依赖可用服务／执行链。[开发说明](https://github.com/QAQLeonard/a7c2-fl23-research/blob/ef7db116e13e37be91e9af20360dc9bba8d64a9b/docs/en/development.md) 本项目J8要验证已审范围的实际恢复，不能用ST重置或GUI成功状态替代；保留默认单份备份及完整身份检查。
- **日志发布失败不等于需要重写相机。** dev只对电脑端JSON的`PermissionError`做有限重试，复用同一临时文件；不是重试相机命令。本地`customjournal.durable_write`和`capturestore`已有文件及目录同步，不宜整体换成更弱的上游存储实现。借鉴点是分别记录“设备报告已收”和“主机证据已持久保存”。[dev存储实现](https://github.com/QAQLeonard/a7c2-fl23-research/blob/084a130f47b414156ed69c75421665c2562afffa/src/looks/looktool/backupstore.py)
- **不能把所有读取错误归为线材问题。** dev对Jiritsu明确返回的文件命令错误单独分类；针对[#57](https://github.com/QAQLeonard/a7c2-fl23-research/issues/57)，源码分析指向读取前暂存挂载准备失败，反馈机身的底层原因仍未实测确认。我们可借鉴错误分层，不增加重试或自动挂载修复。
- **不能广泛放行动态设置。** dev对四个会话字段和六个对焦框尺寸字段分别限定处理；开放的[PR #59](https://github.com/QAQLeonard/a7c2-fl23-research/pull/59)建议更宽的结构化范围，不能与已合入dev规则混为一谈。我们J3已有的限定共享字节证据不自动证明这些其他字段可忽略。
- **更新先前对事故的判断。** [#31](https://github.com/QAQLeonard/a7c2-fl23-research/issues/31)后续出现通过另一拍摄模式启动后恢复或重新正常启动的用户反馈，作者10月27日认可其帮助。这比10月24日“尚无恢复反馈”多了证据，但仍不是A7C II独立BootROM重刷或通用救砖闭环，本轮不执行该方法。
- **正常拍照不等于服务状态已退出。** 新的[#64](https://github.com/QAQLeonard/a7c2-fl23-research/issues/64)报告可拍摄／回放但USB长期停在0336；这是未复现的用户报告。它支持继续保留本项目退出与普通USB返回的独立证据，不能靠屏幕正常推断退出成功。

声音、竖屏、像素位移、预拍摄和多功能一键安装不属于本次首个单槽目标。它们扩大程序／资源及模式覆盖，当前没有必要一并迁入。

## 6. 许可与来源

当前main的原创代码声明为PolyForm Noncommercial 1.0.0；其说明明确区分第三方贡献、DCP／外观数据和旧版已授予许可，旧许可不追溯撤销。[固定许可说明](https://github.com/QAQLeonard/a7c2-fl23-research/blob/ef7db116e13e37be91e9af20360dc9bba8d64a9b/docs/zh-CN/notices.md)

本次实际读取v3.0.3标签下LICENSE仍为MIT，且它的运行源码与main相同。因此上述执行器、运行绑定等功能可以先从该固定版本做来源审阅，保留准确提交、原许可及QAQLeonard等署名。dev新增代码不能仅因旧文件同名就记作MIT；若后续迁入，逐文件记录具体来源与适用声明。本次没有迁入或重新许可任何代码、DCP或外观数据。

## 7. 本次实际检查与限制

环境使用本项目已有Python 3.14.6；缺少的pytest 8.3.5、pycryptodome 3.23.0安装到独立临时审计目录，本项目依赖与虚拟环境未改。上游源码没有修改。以下均为电脑端检查。

| 命令／检查 | 结果 |
| --- | --- |
| `git clone --filter=blob:none --no-checkout https://github.com/QAQLeonard/a7c2-fl23-research.git ../a7c2-fl23-research`，随后检出main | 成功；独立工作树干净 |
| `git ls-remote origin refs/heads/main refs/heads/dev refs/tags/v3.0.3` | 与本报告三个固定提交一致 |
| `git diff --quiet v3.0.3 main -- src calibration conftest.py` | 退出0，所列运行源码／标定／测试防护相同 |
| `.venv/bin/python -B -`（内联pytest runner，参数见下） | 退出0，80 passed、4 skipped，1.59秒 |
| `.venv/bin/python -B -`（内联归档／runtime资产比较及AST检查） | 退出0；固定归档与资产摘要通过，三个基线比较如上，381个上游Python文件语法解析通过 |
| `python3 -B -`（内联文档／修改范围检查）及`git diff --check` | 2份文档52个本地链接目标、格式／公开路径通过；370份原文件未变，plan保留另一项并行分析更新；差异空白检查退出0，细节见[本轮计划](../plan.md#上游拉取与借鉴分析2026-11-02已完成) |

pytest从上游根目录执行，临时依赖及`src:src/looks:src/looks/tests:dev/desktop`加入`PYTHONPATH`，禁用自动插件和缓存，清除私人固件夹具环境变量。内联runner先禁止`usb.core.find`，再调用：

```python
pytest.main([
    '-q', '-p', 'no:cacheprovider',
    'dev/desktop/test_runtime_attributes.py',
    'dev/desktop/test_lut_st_before_write.py',
    'dev/desktop/test_direct_resume.py',
    'src/looks/tests/test_device_components.py',
    'src/looks/tests/test_photoformat.py',
    'src/looks/tests/test_reference_pipeline.py',
    'src/looks/tests/test_settings_scope.py',
    'src/looks/tests/test_compile_dcp_offline.py',
])
```

上游根目录`conftest.py`在各用例继续禁止真实USB枚举，收集阶段的外层阻止器调用数为0。4个跳过项为1个可选Keystone汇编测试、3个需要私人完整程序的用例；没有提供本机备份。未运行GUI全量、原生worker仿真／编译、完整真实DCP优化、dev回归或任何实机测试。AST检查有7条上游既存字符串转义警告，分布于4个文件，非语法失败，未改源码。

本次只是分析及文档变更，没有重复运行本项目1288项历史回归，也不把上游宣称或此前结果计成本轮通过。本轮自身只新增本报告与plan本节；检查期间另一项ARW分析新增报告并更新共享plan，已保留，未纳入本轮成果。没有提交或推送。

## 8. 下一步建议

1. **先完成J5写前执行链设计决定**：运行ST同步、设置数组连带变化、预览修复适用性，以及对应的中间态逆向。每项形成采用／不采用及证据，不能直接复用旧设置顺序。
2. **实现一条受限实际执行器与恢复路径**：复用已有独占会话、worker、完整读回及持久证据组件；所有可离线验证的工作先完成，不新建通用任务引擎。
3. **若目标或作用域变化，另建审阅版本**：旧Astia25%包和失败历史保持；不重跑已用入口、不修改冻结值伪装兼容。随后补齐实时源／独立角色／介质和摄影条件，才验收J5。
4. **J6–J8闭环后再升级完整色彩引擎**：用同一DCP／输入域／独立样本比较单表与多阶段，收益足够且逆向完整再迁移。

当前节点仍为J5未通过；本次新增的是固定源码、离线回归及兼容性证据。现在无需连接相机。

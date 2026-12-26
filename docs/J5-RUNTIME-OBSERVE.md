# J5：写前运行状态观察组件

同日最新接续为[单槽设置阶段与完整读回](J5-SETTINGS-IO.md)；本文保留该组件阶段的历史验证，当前下一项以[HANDOFF](../research/HANDOFF.md)为准。整套作业预算、外层阶段和收尾尚未完成。

2026-11-06。已完成不调用原厂setter的运行状态观察模块、离线构建、双报告检查和既有J1端口调用接入。**仅经离线验证，未连接相机或执行机内模块；J5未通过，尚无完整安装/恢复入口。** Astia 25%／自定义槽1／`Astia25%`及原目标包保持。

## 本次实现

- [native/runtime_observe.c](../lutphoto/native/runtime_observe.c)复用固定3.0.3的原始`probe.c`，检查ILCE-7CM2模型16、root、宿主PID/基址、十二处函数签名和单槽元数据；随后读取当前选择、18项运行基础，再反向读一遍，要求两次相同。它不调用AP函数，不写AP模型、程序或设置，不处理挂载/WBI。当前选择、模型数组地址来自此前固定源码，没有迁入dev偏移。
- [runtimeobserve.py](../lutphoto/runtimeobserve.py)在独立重验单槽包的共享读取期间，校验完整原厂AP/CP，生成每次构建独立的32字节随机标记，绑定源码、头、契约、包与ELF。输出为仓库外的新私人目录，目录0700/文件0600；失败保留部分产物，旧包最终重验完成后才发布构建完成。
- [workerinvoke.py](../lutphoto/workerinvoke.py)沿用同一已认证端口/句柄、序号、预算和期限，只暂存观察模块并触发一次。观察器没有request文件，仅接受模式0，不能切换为设置同步或写入模式。原程序/名称调用语义和固定来源保持。
- `parse_reports`验证新的248字节`A7OBS001`报告和原72字节头＋有界正文的`A7PRB001`报告：构建标记、slot/model、PID/基址、root、probe触发文件删除结果、十二守卫数量、当前选择及两次18项基础必须一致。保留非ST事实，不把它改成ST或伪造成功。

本地C是新的观察实现，**不是原样同步C，也不是把192字节同步报告改名**。原始`probe.c`从已有七文件固定清单逐字节验证，不导入上游Python、不修改旧锁。源码、报告布局和原厂定位的归属及MIT许可见[致谢](../ACKNOWLEDGEMENTS.md)。

`runtimeobserve.build(archive, bundle, directory, sources)`是离线内部API；`sources`必须恰好包含[固定清单](../research/upstream-runtime-binding.lock.json)的七份原始字节。返回构建报告和不可变的进程内产物，模块保存在`source/observer.elf`，契约/构建记录及事件一并保存。没有从任意磁盘ELF加载的接口、设备CLI或自动认证/提升权限功能。当前本人真实包在管理员目录，本轮未读取、重建或重新编译它。

## 临时操作、失败与报告边界

观察器仍需上传和加载临时模块。原probe会删除`libJit.so`并写诊断文件，观察器写主报告；因此不能称为“完全无设备操作”。未来执行须纳入具体设备范围授权，本轮只开发与离线测试。

1. 既有14个临时/preload冲突路径全部必须不存在，空文件也拒绝。没有添加任意文件读写或更宽的清理权限。
2. 暂存`lut-runtime-staged.so`并完整读回相同；持久记录触发意图后上传一次`libJit.so`。
3. 原始主报告及`a7c2.probe.result`都保存到新私人证据目录，关联检查全部通过后才记录报告已验证。probe传输上限557,384字节，长度、结尾及唯一预期AP映射受限；cmdline只保留摘要，不凭未经本机验证的命令行名称猜测宿主身份。
4. 只清理内容仍属于本次的主报告、probe报告、触发文件和暂存模块，并确认不存在。报告缺失/损坏/跨次标记、保存失败、内容变化、超时或中断均停止，不补发触发或自动清理未知结果。
5. 合法报告若显示所选运行基础非ST，先完成本次已知临时清理，再记录超出首验范围并封锁后续通道；这是观察成功、首验条件不满足，**不是同步或服务退出成功**。同会话同一观察产物不能再领用；新的观察产物仍消耗原会话预算，不能续期或重置计数。

连续双读只证明两个读取点相同，不是全系统原子快照。随机标记防止将另一构建的主报告混入，不是加密机身认证；PID/基址/nonce关联和文件字节检查也不替代同次完整程序读取、身份、属性角色或现场授权。新临时写入/删除响应版本0/3仍待真机验证。异常后正常退出的完整装配仍待后续执行器实现。

## 首个技术验证范围及下一步

新增`check_eligibility`只做离线范围核对：所选保存态、RAM基础和运行模型都已经ST，观察前后AP/CP完整解码表一致，包括所选13字节伴随数组；各字段元数据和默认值也不允许变化。它不会接受`runtimebinding`所能识别的“数组某元素变为ST”作为本次观察的成功条件。

本阶段采用这个**已ST、数组保持的受限首验范围**继续装配。若真实现场不满足，应在任何名称/设置/程序变更之前停止；本轮没有证明本人现在满足，也不因此自动运行setter。今后若支持失配同步，需要单独完成运行前值及数组逐项恢复，仍不能缩减J8标准。暂不迁入dev预览修复的决定及J7快切/LCD/EVF/JPEG/回放条件保持，见[运行绑定边界](J5-RUNTIME-BINDING.md)。

下一项具体工作是把受限属性读取/写入/保存和完整读回接入同一会话：实时完整原厂程序/身份及独立角色检查 → 保存/运行/数组写前观察 → 名称事务 → 所选设置准备/保存和再次观察 → 程序写入/完整读回 → 收尾与冷启动核验。此处是待审顺序，不能直接照此调用机身；尤其旧九字段全部应何时写入、属性保存会否连带改变数组/未保存值、各中间态怎样精确撤销仍须逐项实现/验证。旧`settingsplan._chain`仍不是现场执行顺序。

观察组件不执行设置保存、完整AP/CP/68资源/快照读回、WBI/退出或恢复。独立介质副本和摄影输入/标准也未完成。现在无需连接相机或输入管理员密码。

## 实际验证与证据

私人证据：`research/output/j5-runtime-observer-20261106/`。官方整合用同一个Astia候选、公开原厂2.01程序/设置模板与68资源，创建新的临时包，调用新的观察器构建，再独立重开包并核对模块/契约及输入前后不变；临时包和模块已删除。没有运行旧J1–J4/真实包/前阶段检查脚本。

| 命令 | 结果 |
| --- | --- |
| `.venv/bin/python -B -m unittest research.tests.test_observerbuild research.tests.test_runtimeobserve research.tests.test_native_runtimeobserve research.tests.test_workerinvoke research.tests.test_workerbuild research.tests.test_runtimebinding -q` | 46项通过，4.692秒；其中本次新增16项，不与全量回归重复相加 |
| `research/materials/n3-host/env/bin/python -B research/output/j5-runtime-observer-20261106/check_observer_build.py` | 退出0；完整官方来源、已选槽1、构建/包独立重开及原输入保持通过；6,880字节AArch64共享ELF，248/72字节ABI及加载/重定位检查通过 |
| `test_native_runtimeobserve`所调用的本机clang测试程序 | 11种正常/故障情形通过；执行的是替换了系统调用的电脑端测试程序，观察C正文不变、仅重命名公开入口；未执行ARM机内ELF或上游ARM syscall/probe |
| `.venv/bin/python -B -m unittest discover -s research/tests -q` | 1287项通过，97.936秒 |
| `.venv/bin/python -B -m unittest discover -s tests -q` | 39项通过，0.067秒 |
| `.venv/bin/python -B -m unittest discover -s .upstream/a7c2_fl23_preview/tests -q` | 8项通过，0.003秒；三组共1334项 |

完整回归、文档和旧文件保持检查以[当前交接](../research/HANDOFF.md)及本工作包`outcome.private.json`为准。没有新增依赖、提交或推送；上述证据不能记成实机观察或恢复验收。

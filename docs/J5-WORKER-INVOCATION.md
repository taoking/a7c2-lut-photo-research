# J5：私人模块构建与单次调用

同日最新接续为[单槽设置阶段与完整读回](J5-SETTINGS-IO.md)；本文保留该组件阶段的历史验证，当前下一项以[HANDOFF](../research/HANDOFF.md)为准。整套作业预算、外层阶段和收尾尚未完成。

同日后续新增[写前运行观察](J5-RUNTIME-OBSERVE.md)，复用此调用组件并加入无request的观察模式0、双报告保存及精确清理。下文程序/名称的原契约保持，观察器的248字节报告与独立限制按新增说明；仍无完整设备入口。

2026-11-06。本次完成程序/名称模块的私人构建产物保存，以及借用既有J1服务端口的单次调用组件。**完整安装/恢复执行器仍未完成，J5未通过；没有连接相机、上传或执行机内模块。** Astia 25%／槽1／Astia25%的[原真实包](J5-SELECTED-SLOT.md)保持原样，没有重跑已用入口。

同日后续已完成[运行ST报告/数组契约与恢复边界审阅](J5-RUNTIME-BINDING.md)：固定同步模块没有只读预检查模式，现有九字段逆向不覆盖伴随数组。下一项是写前运行状态观察；dev预览修复暂不迁入，具体边界和后续验收按该说明。

## 已实现范围

| 组件 | 可验证的行为 | 尚不能证明 |
| --- | --- | --- |
| `lutphoto.workerbuild` | 在单槽包共享读取锁内重建原程序/名称元数据，编译固定原C并检查ELF/ABI；把两个模块、契约和包绑定保存到新私人目录，独立重读后返回 | 相机加载兼容、执行成功、目标效果或恢复 |
| `lutphoto.workerinvoke._Channel` | 同一会话的序号、请求计数、读次数、载荷预算及期限延续；只选择/读取固定14个冲突检查路径，只上传本次stage/request/libJit，只删除本次4个临时文件 | 新写入/删除请求在机身上的响应格式；版本0/3是待实测规则 |
| `_OwnedTransport` | 借用已认证的精确`_ProbePort`及J1四端点描述符，调用已有SDK的read/write检查；不创建新句柄、重认证或替换连接；同会话同包/同worker/同模式不能再次领取 | 当前机身/完整源状态、运行ST、阶段授权或全局恢复策略 |
| `_invoke_on_port` | 上传/读回、一次触发、原始报告保存与验证、内容一致才清理；每次变更前持久记录意图，异常后不再发后续命令 | 完整程序、68资源及设置的读回，WBI/退出/冷启动或安装完成 |

调用组件是内部接口，没有相机CLI，也没有整体安装或恢复入口。外层执行器仍必须先核对机身/源状态、备份、具体操作范围和顺序，并在调用后做完整读回。`_Built`是构建函数返回的进程内对象；当前没有把任意磁盘ELF重新装入此对象或交给相机执行的加载接口。私人构建产物用于后续受控接入和审阅。

## 可运行的电脑端入口

复用已经完成的私人包，不重新生成目标或修改旧冻结。调用者必须能读取该包，输出为仓库外、与原包互不包含的新目录；不会自动改权限或提升权限。使用已有Zig 0.13.0／pyelftools 0.32编译环境，不加`-S`：

```sh
research/materials/n3-host/env/bin/python -B -m lutphoto.workerbuild \
  --archive research/materials/upstream-v2.1-audit/a7c2-tools-2.1.zip \
  --bundle "/path/to/private-bundles/slot-001" \
  --directory "/path/to/private-builds/slot-001-workers"
```

输出包含`source/program.elf`、`source/names.elf`、各自的契约、`build.private.json`及持久事件。零程序变化时只生成名称模块。目录0700，文件0600，全部新建，不覆盖旧目录；失败保留部分输出。`WORKERS_BUILT_OFFLINE`和文件存在不能替代调用正常返回与关闭成功；没有“发现部分目录后继续编译”的隐式续跑。

原`programworker/nameworker review --compile-*`仍是临时编译后删除，接口与旧证据语义保持。共用编译器仅拆出返回已检查字节的内部函数，固定C、编译参数、程序身份、元数据顺序和原上游锁未更换。旧采集解析器的请求上限仍为1024；只有新的临时文件通道允许完整模块上传包，且不会扩大继承的总字节上限或重置期限。

## 单次调用和失败边界

1. 原临时命名空间和`ld.so.preload`必须全部不存在。存在空文件也拒绝，不把空内容当作缺失；只接受明确缺失状态`0x10000006`且没有附加数据。
2. 先保存上传意图，再写stage和16字节request，各自完整读回相同后才能继续。
3. `TRIGGER_INTENT`持久保存后，只写一次`libJit.so`。读取并保存240字节程序报告或136字节名称报告，再按原完整契约验证模式、状态、计数和指纹。
4. `REPORT_VERIFIED`持久保存后，依次核对报告、libJit、request、stage的内容；只有仍与本次预期完全一致才删除，并重新确认不存在。原模块可能已自行删除libJit，明确缺失可接受。
5. 最后重验已保存证据，再记录调用完成。报告、临时内容、完成记录及本地关闭属于不同证据，不能用某一个文件代表整个作业成功。

触发或报告结果不明、原始报告无法保存或验证失败时，标记未知并停止，不清理、不重发。上传阶段失败也保留已上传内容；清理中内容变化或删除未确认时，停止后续清理并保留现场。没有`finally`自动删除、自动恢复或重置USB。

报告结构成功只证明收到的字节满足契约，不代替完整程序/资源/设置读回。程序模式2和名称模式2的离线测试不等于恢复已实测；模式0也需要临时上传和执行机内代码，未来若运行，必须作为设备操作另行安排。

## 先于完整写入的设计条件

[11月2日上游分析](UPSTREAM-ANALYSIS-2026-11-02.md)提出的三个问题已提升为当前交接的明确前置条件：

- **运行ST同步：** 旧包中的保存态/快照ST和九字段逆向检查不证明运行菜单、预览模型已经同步。须审阅固定3.0.3的原厂函数签名、受限同步、成功读回及失败逆向，不能直接把旧`settingsplan._chain`当现场执行顺序。
- **13字节连带数组：** J4数组reset解析修正不覆盖原厂setter造成的伴随变化。须独立限定元素、属性、长度及恢复方式；不得扩大差异白名单来强行通过。
- **预览修复：** dev改变了CP运行基线，本次不迁入、不改固定哈希或已封存包。首次写入前仍需明确采用/不采用决定及对应模式验收，不能默认为已消除旧基线问题。

本次共用调用组件不决定这些上层行为。下一具体实现是运行ST同步及其正逆向状态约束，随后才把名称/程序/设置调用、完整读回、WBI和正常退出组合起来。若改变目标或作用域，新建审阅版本，旧Astia25%包继续保留。

其他J5条件仍包括同次独立AP/CP属性和实时源状态、独立介质备份、真实摄影输入与预先确定的标准。当前无需连接相机。

## 来源和实际验证

单次调用顺序与临时文件编码参考QAQLeonard固定v2.1的`devicesession.py`、`src/fl23/transport.py`及ma1co Sony-PMCA-RE；程序/名称C、SHA实现及原许可沿用[固定worker清单](../research/upstream-worker.lock.json)、[加载链清单](../research/upstream-backup-loader.lock.json)和[致谢](../ACKNOWLEDGEMENTS.md)。没有导入或运行归档Python、改变旧安装器锁或设备授权。

本机证据目录为`research/output/j5-worker-invocation-20261106/`。新的官方材料整合使用同一已选Astia候选、公开原厂程序/设置模板和68资源，检查新构建接口保存的原始字节、契约、ABI/ELF、包再次重开及源文件前后不变。程序22,472字节、名称22,280字节，63个程序窗口；测试后临时包/模块删除。**本轮未读取管理员目录的真实机身包**，不能把模板结果算成真实包的新构建验收。

首次专项有两个失败：新临时读取错误沿用了旧采集“guard不得落盘”的限制，现使用独立的临时文件缺失处理，旧采集规则不变；另一个是故障测试替身的参数名与事件`name`字段冲突，已修正测试。原失败日志保留。最终20项新增测试覆盖七种程序/名称模式、已有空文件、损坏报告、落盘失败、清理变化、同句柄SDK调用、计数延续和禁止重领；自制SDK没有接触真实USB或运行目标C。

| 实际命令 | 结果 |
| --- | --- |
| `.venv/bin/python -B -m unittest research.tests.test_workerinvoke research.tests.test_workerbuild research.tests.test_programworker research.tests.test_nameworker research.tests.test_captureprotocol -q` | 97项通过，22.900秒 |
| `.venv/bin/python -B -m unittest research.tests.test_workerinvoke research.tests.test_workerbuild -q` | 最终证据/预算调整后20项通过，2.013秒 |
| `research/materials/n3-host/env/bin/python -B research/output/j5-worker-invocation-20261106/check_official_build.py` | 退出0；上述官方模板整合与固定C编译通过，临时产物删除 |
| `.venv/bin/python -B -m unittest discover -s research/tests -q` | 最终1261项通过，96.009秒 |
| `.venv/bin/python -B -m unittest discover -s tests -q` | 39项通过，0.046秒 |
| `.venv/bin/python -B -m unittest discover -s .upstream/a7c2_fl23_preview/tests -q` | 8项通过，0.003秒；三组共1308项，不与专项重复相加 |
| `.venv/bin/python -S -B -m lutphoto.workerbuild --help` | 退出0，文档参数与真实CLI一致 |
| `git diff --check`及固定上游锁差异检查 | 退出0；旧锁未改 |

以上1308项是单次调用组件阶段结果。之后补充构建源路径必须规范的检查，防止`..`或链接别名绕过输出分离；`.venv/bin/python -B -m unittest research.tests.test_workerbuild -q`再通过6项，1.834秒。新增运行契约之后的完整研究回归结果见[当前交接](../research/HANDOFF.md)，不把各次专项重复相加。

没有提交、推送或相机操作。本轮没有安装新依赖。

旧单槽工作包16份可读文件的指纹与本轮起始记录一致；本轮合法修改的`workercontracts.py`和`captureprotocol.py`不再与旧78来源冻结逐项相同，**不刷新旧冻结或重跑旧操作来消除这个差异**。将来实际作业必须绑定新源码与已完成包，不能复用旧启动器。

# 程序 worker 原生文件测试

2026-11-13开发，2026-11-14补充Linux执行结果核验。接续[观察器Linux验证](ARM-LINUX-LAB-2026-11-13.md)，新增`research.arm_lab --suite program`。本轮只用自制普通文件，不读取私人程序、设置、备份或USB；J5仍未验收。

## 已完成与边界

23个场景在Mac ARM64实际执行通过，使用固定v2.1 `installer.c`及`sha256.h`，生产`workercontracts.validate_program`验证报告。Linux静态AArch64交叉编译已通过。11月14日核验用户本机Docker的[落盘报告](../research/arm-lab-program-linux.json)：**程序worker的23场景在Linux/aarch64通过**，与Mac逐字段一致。此前本任务的Docker访问拒绝保留为历史，不再阻塞这份已完成结果。

源码输入为既有固定工具包，先核对完整ZIP、锁文件与每个成员的长度/SHA-256/Git blob；不执行归档Python。只在临时副本替换系统调用函数和入口名称，SHA-256算法及worker主体保持。自制manifest仅含两个256字节文件、每文件一个16字节窗口，CP先写、AP后写。固定源码及生产校验门槛未修改。

测试适配器将路径限定到新建0700目录，执行真实`pread/pwrite/fsync`；挂载、root身份及AArch64 stat布局由夹具模拟，没有真实remount。安装后恢复场景复用同一对文件，不重新生成目标。每次完整读取文件，核对所有字节、inode、写入顺序、写入次数和报告；运行期检查不受`NDEBUG`影响。

| 场景 | 数量 | 预期 |
| --- | ---: | --- |
| 预检查、安装、同文件安装后恢复、独立目标恢复、短写、3次EINTR后成功 | 6 | 报告通过，完整文件符合对应源/目标 |
| 源哈希/大小不符、非法请求、非root、inode变化、读写重挂载失败、重新打开后哈希变化 | 7 | 未发生窗口写入，报告拒绝 |
| 部分写入失败、回滚失败、窗口读回不符、程序fsync失败、4次EINTR | 5 | 报告拒绝，分别核对恢复到源或留下部分内容 |
| 只读恢复失败、入口清理失败、报告打开失败、部分报告、报告4次EINTR | 5 | 报告拒绝；文件可能已经变成目标 |

**失败不等于未写入。** 上游清理失败仍继续执行主体，本测试如实保留这一行为；报告缺失/部分写入时文件也可能已改变。部分写入后内部回滚成功仍是失败报告；回滚失败会留下部分内容。适配器未增加外部重试、自动恢复或设备放行。普通文件fsync不能证明相机闪存断电安全。

## 运行

[Mac结果](../research/arm-lab-program-host-2026-11-13.json)保存公开摘要及来源，原观察器报告保持不变。用户已在项目根目录执行以下命令并取得Linux结果；命令仅作记录，当前无需重跑：

```sh
.venv/bin/python -B -m research.arm_lab --suite program --backend docker \
  --archive research/materials/upstream-v2.1-audit/a7c2-tools-2.1.zip \
  --output research/arm-lab-program-linux.json
```

若输出已存在，保留它并选择新文件名。`--backend host`为Mac本机执行；独立ARM64 Linux使用`--backend linux`。`--suite program --backend docker --check`仅检查引擎/编译器，不检查归档，也不执行程序。

Docker复用已验证的隔离配置：scratch、只读根目录、非root、禁用网络、无宿主目录/设备挂载。上下文只含合成测试可执行文件和许可；使用固定归档的原LICENSE并保留QAQLeonard署名。构建与执行不下载依赖，不修改socket权限。

## 回归与接续

本轮全量离线回归：研究1383＋Mac适配39＋固定上游8＝1430项通过；固定资产检查及文档链接检查通过。当时未运行远程CI或程序worker Linux容器；用户后续Linux执行结果已于11月14日核验，见下方。

31项观察器及程序实验室定向回归通过，包含真实Zig静态Linux编译和显式NDEBUG执行。新测试包括损坏归档停止、完整文件/写序/报告篡改拒绝、宿主结果不冒充Linux、受限路径检查和原C主体保持。

ARM64 CI已增加固定v2.1资产下载、完整来源校验、程序测试及Linux报告输出；未推送或远程运行。缺少归档时本地原生测试类明确skip；CI在测试前强制下载及校验，失败会停止。测试代码见[程序测试](../research/tests/test_program_lab.py)，实现见[程序适配器](../research/arm_lab/program_driver.c)和[报告验证](../research/arm_lab/program.py)。

11月14日使用`.venv/bin/python -B -`内联复核退出0：粘贴终端JSON等于落盘报告；23个场景的全部字段等于Mac结果，按当前`CASES`、`fixture`及`expected_io`独立核对完整文件摘要、状态、写序、计数、回滚和报告长度；调用`sources`重新校验固定归档及五份测试输入摘要。6种正常报告接受、17种故障拒绝，全部符合预期。原报告SHA-256为`bb14844384d3e136f10943391edf0f69a510049a97cad9888b091ca7290c031f`，原字节保留；结果见[复核摘要](../research/arm-lab-program-linux-review-2026-11-14.json)。本次未重启容器、重新编译或重跑全量回归；1430项仍为前一轮记录。报告保留的是经过原解析器核验的摘要，本次未重新取得原始二进制报告。

下一步扩展名称资源worker与外层作业证据关闭验证。相机加载器、原始SVC、真实挂载/驱动、WBI、冷启动、实拍及完整恢复均不在本测试证明范围。

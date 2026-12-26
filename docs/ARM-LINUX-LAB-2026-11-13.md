# 原生观察器测试与ARM64 Linux入口

2026-11-13。接续[更新模拟方案](UPDATE-SIMULATION-2026-11-13.md)，实现首个实际C模块主体测试，不操作相机。首个模块选择只读观察器：先验证报告ABI、真实文件I/O和故障报告，再推进程序写入worker的目标环境测试。

## 当前结果

**Mac ARM64和用户本机Docker ARM64 Linux测试均已通过，17个场景结果一致。** 用户已启动Docker并安装Zig 0.13.0。本次复现用户报告的优化编译错误：测试适配器使用`assert`执行文件写入、关闭和目录切换，禁用断言会连带删除这些操作及参数检查。已改成始终求值一次、失败即退出的`LAB_CHECK`，保留`-O2 -Wall -Wextra -Werror`，没有修改固定probe或观察器主体。

21项定向回归全部通过：包含真实Zig交叉编译、静态ARM64 ELF校验，以及显式定义`NDEBUG`时17个Mac场景结果一致、非法路径仍停止。本次未重跑全量套件。此前任务预检为编译器ready、`docker_access_denied`。随后用户在可访问Docker的本机终端完成运行，生成[Linux通过报告](../research/arm-lab-linux-fixed.json)。本任务复核落盘报告：平台Linux/aarch64、17场景全部符合预期，与Mac报告逐项一致；固定来源及四份测试源码摘要均与当前源码一致。未重复运行容器。

| 层级 | 本轮完成情况 | 能证明什么 |
| --- | --- | --- |
| 原有Python SDK模拟 | 保持已有结果 | 完整作业顺序、预算和未知停止 |
| Mac ARM64 C主体 | 17个场景实际执行并通过 | 固定probe/观察器主体、报告布局、真实临时文件读写及有界重试 |
| ARM64 Linux原生入口 | 已实现，未运行 | 只接受Linux＋ARM64，其他平台返回blocked |
| Docker ARM64 Linux | 用户本机执行通过，17场景及源码摘要已核对 | 自制静态测试程序、隔离文件系统、无设备透传 |
| ARM64 GitHub Actions | 配置已加入，未提交/推送/触发 | 后续在独立Linux ARM64 VM执行同一测试 |
| 相机插件/真实设备 | 未执行 | 不能推导安装、WBI、冷启动、照片或恢复通过 |

实际公共结果：[Mac报告](../research/arm-lab-host-2026-11-13.json)、[此前Linux阻塞记录](../research/arm-lab-linux-blocked-2026-11-13.json)、[本轮Docker预检](../research/arm-lab-docker-preflight-2026-11-13.json)。此前预检退出码2，同时报告`docker_access_denied`和`audited_zig_0_13_0_unavailable`（当前编译器已就绪）；`aarch64_linux_test_executed=false`，没有创建容器，不能算作Linux通过。历史结果原样保留。

## 测试内容与边界

读取现有固定源码`native/probe.c`，长度和SHA-256须与`research/upstream-runtime-binding.lock.json`完全一致。本轮确认其SHA-256为`ce7ec941bdd622b706873f08f499968af65750fe82354967167059df1c5d3232`，没有更换上游版本或修改固定锁。

只在临时副本作两处测试适配：把probe的AArch64 `sc()`替换为POSIX调用适配层，把本地观察器入口`_init`改为测试调用名。probe其余解析与`write_all`实现、观察器主体保持原样，输入manifest完全自制。每份测试源码及编译产物摘要写入报告。

适配层仅接受已知路径，将其映射到新建的0700临时目录；内存内容使用稀疏普通文件，映射文本、型号、UID、当前槽值和故障均来自夹具。真实`pread`、`read`、`write`、`fsync`处理这些文件。没有读取宿主真实进程内存或相机程序。报告最终交给生产`runtimeobserve.parse_reports`解析。

因此，**这是执行实际C主体的测试程序，不是加载未经修改的相机ELF**；没有验证原始`svc`路径、相机`dlopen/DT_INIT`、Sony驱动或真实运行地址。Mac生成的是本机程序，不能称作Linux ABI实测。报告分别保留`native_C_body_executed`、`aarch64_linux_test_executed`和`production_camera_ELF_executed`，不混用结论。

| 场景组 | 数量 | 实际结果 |
| --- | ---: | --- |
| 正常、合法非ST、每次最多7字节短写、前三次EINTR | 4 | 完整报告被接受；非ST保留为非ST，不获得写入许可；短写共36次调用，三次EINTR后第4次成功 |
| 内存打开、守卫不符/短读、两次当前值/数组变化、非root、maps/数组读取、入口清理失败 | 9 | 原生状态报告错误，生产解析器拒绝 |
| 报告打开失败、连续4次EINTR、零字节写入、先写7字节后失败 | 4 | 缺失/空/部分报告被拒绝，不因主体状态为0而认定成功 |

每轮清理的只是新建测试文件。正常场景和故障场景均验证文件句柄关闭；没有自动执行安装/逆向，也没有设备重放。

## Linux结果核验

用户生成的原始JSON保持不变；SHA-256为`2e6d0e57d0b9616b52244fa27b9b0c083aa85558b8b8aa02539b650b5e8ddef7`。报告记录静态AArch64程序为1,077,280字节，ELF machine为183；`native_C_body_executed`和`aarch64_linux_test_executed`均为true。没有保留可供本轮重新读取的临时ELF，二进制信息来自运行器报告，源码摘要则已与当前文件独立比对。

4种完整报告被接受，13种故障或不完整报告被拒绝。`non-st`虽然报告有效，`already_ST`仍为false；连续4次EINTR和7字节部分报告均未被误放行。Linux结果并不覆盖Sony驱动、原始相机ELF加载、WBI或冷启动，J5仍未验收。

## 使用方式

以下是复现命令；已有Linux通过报告无需重跑或覆盖。

仓库根目录运行，宿主需要Clang和已安装的固定上游源码。`--output`可省略；指定时只创建新JSON，不覆盖已有文件。

```sh
.venv/bin/python -B -m research.arm_lab --backend host
.venv/bin/python -B -m unittest research.tests.test_arm_lab -v
```

独立ARM64 Linux环境使用：

```sh
python -B -m research.arm_lab --backend linux --output arm-lab-linux.json
```

此入口先检查实际宿主平台，运行后再次核对测试程序返回的OS/架构。它不会在macOS运行后把结果改名为Linux通过。

Mac上的Docker路线需要当前命令环境能访问本地ARM64 Linux Docker引擎，以及项目已规定的Zig 0.13.0。Docker已经启动，固定依赖已安装，无需重复准备。在项目根目录的普通本机终端执行修复后的入口：

```sh
.venv/bin/python -B -m research.arm_lab --backend docker --output research/arm-lab-linux-repeat.json
```

需要单独诊断时运行`.venv/bin/python -B -m research.arm_lab --backend docker --check`。此命令只检查前提，不编译、不构建镜像、不启动容器。它区分Docker客户端缺失、访问被拒、引擎不可达、查询超时、平台不符及编译器缺失/版本不符，并一次返回全部发现的问题；公开JSON不包含原始错误、用户名或socket路径。`status=ready`只表示环境前提已找到，所有执行标志仍为false，不能当作测试通过。普通执行也会先做相同预检，编译后在构建前再次检查引擎访问。预检不是后续编译/运行必然成功的保证。

如果新结果文件已存在，保留它并改用新的文件名；不要删除历史报告以重跑。命令结束后，核对新报告的`status=passed`、`backend=docker`、实际Linux／aarch64平台、17个预期结果和源码摘要，才能记为Linux实跑。这里不要求修改socket权限、使用sudo或开放Docker远程端口。

依赖准备会从包仓库下载固定开发工具；测试命令自身不下载镜像、工具或固件。Docker路线构建`aarch64-linux-musl`静态测试程序，检查ELF机器类型和无动态依赖，然后以`FROM scratch`装入测试程序与许可说明。用户已实际编译并在隔离容器内运行该Linux可执行文件，报告通过；本任务仅核验用户落盘结果。新环境仍需先安装`requirements-custom-host.txt`。

容器采用只读根目录、非root用户、丢弃全部capabilities、禁止提权、禁用网络、限制内存/进程/CPU，仅允许8 MiB临时目录。没有USB、宿主目录或Docker socket挂载。只清理本次成功创建并取得完整ID的容器；启动超时也不重启或重试。测试镜像可能留作本地构建缓存，不清理用户其他镜像。

对应实现：[Python入口](../research/arm_lab/__main__.py)、[POSIX适配器](../research/arm_lab/driver.c)、[容器配置](../research/arm_lab/Dockerfile)、[测试](../research/tests/test_arm_lab.py)。

## CI与接续

[现有工作流](../.github/workflows/test.yml)新增`arm-linux-observer`，使用官方`ubuntu-24.04-arm`，准备固定源码及Zig后先执行`research.tests.test_arm_lab`（含优化交叉编译回归），再运行`--backend linux`，上传公共JSON摘要。它与Mac回归独立；Linux失败会使该job失败，缺环境不会被当作跳过成功。本轮未推送或运行远程CI。

首份实际Linux运行报告已取得，17个场景、平台和源码摘要已核对。下一步扩展程序写入worker的Linux测试，继续使用自制普通文件验证写入、读回、已知逆向与故障停止；不据此开放设备入口或扩大到整机QEMU。J5真实认证前接线、独立关闭回执和现场摄影验收仍按[HANDOFF](../research/HANDOFF.md)推进。

## 官方资料

本轮实际检查：

- `python -B -m research.arm_lab --backend host --output research/arm-lab-host-2026-11-13.json`：17个C场景通过，执行平台Darwin／ARM64。
- `python -B -m research.arm_lab --backend docker --output research/arm-lab-linux-blocked-2026-11-13.json`：退出2，缺少固定Zig，未编译/执行Linux程序。
- 上轮23项相关测试通过；全量研究1362＋Mac39＋固定上游8＝1409项通过，相关测试不重复计入总数。
- Docker启动后的本轮新增8项预检回归，与原有原生/观察器测试合计31项通过，包含17个实际Mac C场景。覆盖同时报告两个阻塞、错误分类、拒绝后不编译、只读就绪检查不冒充执行、错误Zig版本和禁止覆盖/悬空链接输出。本轮未重跑全量套件，1409是上轮全量结果。
- 本轮`--backend docker --check --output research/arm-lab-docker-preflight-2026-11-13.json`实际退出2；两个阻塞如上，未构建Linux程序、镜像或容器。CLI帮助和`git diff --check`通过。
- `macfl23 check`、CLI帮助、工作流YAML与ARM job检查、`git diff --check`通过。CI配置验证不等于远程job通过。

公开来源：

- [Docker Desktop启动命令](https://docs.docker.com/reference/cli/docker/desktop/start/)
- [Docker容器运行与资源/权限选项](https://docs.docker.com/reference/cli/docker/container/run/)
- [GitHub ARM64标准运行器](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
- [Zig 0.13.0跨平台工具链说明](https://ziglang.org/download/0.13.0/release-notes.html)
- [QEMU user-mode支持范围](https://www.qemu.org/docs/master/user/main.html)：本轮没有运行QEMU。

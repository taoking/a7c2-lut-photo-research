# 名称资源worker原生文件验证

2026-11-14。接续[程序worker验证](PROGRAM-LINUX-LAB-2026-11-13.md)，新增`research.arm_lab --suite names`。Mac ARM64和Docker ARM64 Linux实际执行均通过，22个场景逐字段一致。只使用自制文件；J5仍未验收，不提供相机操作入口。

## 来源与实际范围

首先校验固定v2.1归档、全部锁定成员和Git blob；使用QAQLeonard的`src/looks/native/names.c`及原`sha256.h`。仅在临时副本替换系统调用函数和入口名，原C主体、生产校验器、固定来源和Astia25%单槽包不改。原许可随测试容器保留。

68份合成资源按两种布局交替：34份2860记录、34份2866记录；槽1名称为Astia25%。目标由现有Python资源转换和完整逆向核对生成，C模块独立执行追加/索引操作。输入不是本人机身资源或备份。测试使用真实普通文件`link/rename/pread/write/fsync`，逐份核对实际资源、备份及暂存文件的完整SHA-256。挂载、root/属主及AArch64 stat布局由适配器模拟；不执行真实remount、Sony驱动、相机ELF或WBI。

所有路径只能映射到新建0700测试目录的固定文件；安装保持68份旧inode硬链接，同一文件组随后恢复时验证68份原inode回到原路径。另覆盖缺失备份时从目标重建源，以及模式3清理备份。通过此场景不表示现场可提前清理备份，外层作业策略不变。

| 场景 | 数量 | 结果要求 |
| --- | ---: | --- |
| 预检查、安装、同文件组恢复、无备份重建恢复、备份清理、短写 | 6 | 生产报告通过，完整资源及备份/暂存状态匹配 |
| 已有备份/暂存、资源哈希不符、非root、AP不符、入口清理失败 | 6 | 写入前停止，现有文件保留，报告拒绝 |
| 暂存写入/fsync失败、硬链接失败、rename失败、回滚失败、恢复rename失败、目录fsync失败 | 7 | 完整核对源/目标/混合状态及所有残留备份；报告拒绝 |
| 只读恢复失败、报告无法打开、报告仅写7字节 | 3 | 资源可能全部完成，仍拒绝成功报告 |

名称模块入口清理失败会直接停止主体，与程序模块已有行为不同。安装第二个rename失败时内部回滚能还原源；若回滚也失败，第一份资源保持目标、其余保持源，68份备份保留。目录fsync持续失败同样保留备份。恢复第二个rename失败时第一份已恢复，其余67份保持目标及备份。没有外部自动重试、自动续写或自动恢复。

## 结果与命令

- [Mac报告](../research/arm-lab-names-host-2026-11-14.json)、[Linux报告](../research/arm-lab-names-linux-2026-11-14.json)：各22场景，6种报告接受、16种故障拒绝；全部符合预期。包含每份合成文件摘要和源码来源。
- [环境预检](../research/arm-lab-names-preflight-2026-11-14.json)：本轮Docker和编译器均ready。此前任务的socket拒绝是历史记录，本轮通过普通访问完成；未修改socket权限。
- 容器沿用scratch、非root、只读根目录、无网络、无宿主目录或设备挂载；临时文件仅在受限tmpfs。已确认容器退出0并删除，不是只做静态编译。

已执行以下命令，输出文件保留，无需重跑：

```sh
.venv/bin/python -B -m research.arm_lab --suite names --backend host \
  --archive research/materials/upstream-v2.1-audit/a7c2-tools-2.1.zip \
  --output research/arm-lab-names-host-2026-11-14.json
.venv/bin/python -B -m research.arm_lab --suite names --backend docker \
  --archive research/materials/upstream-v2.1-audit/a7c2-tools-2.1.zip \
  --output research/arm-lab-names-linux-2026-11-14.json
.venv/bin/python -B -m unittest research.tests.test_names_lab research.tests.test_program_lab research.tests.test_arm_lab -v
```

两次实际运行退出0；40项定向回归通过，含9项新增测试、实际Zig静态Linux编译、NDEBUG下执行和非法路径拒绝。首轮开发验证发现目录fsync失败后备份仍保留；依据固定C回滚逻辑纠正测试预期，未更改上游或删除残留来使其通过。

ARM64 CI新增名称测试及Linux报告，未推送或远程运行。当前测试不能证明相机UI旧mmap、真实闪存持久化或断电恢复。下一项是外层独立关闭回执及真实宿主认证前接线，仍需独立备份、现场源状态和摄影验收条件。

完整回归及固定资产检查命令：

```sh
.venv/bin/python -B -m unittest discover -s research/tests -v
.venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/python -B -m unittest discover -s .upstream/a7c2_fl23_preview/tests -v
.venv/bin/python -B -m macfl23 check
git diff --check
```

全量离线回归：研究1392＋Mac适配39＋固定上游8＝1439项通过；固定资产、CLI帮助、文档本地链接及差异格式检查通过。没有相机操作、提交或推送。

详细日志保存在`research/output/j5-names-lab-20261114/`；原程序/观察器报告与封存工作包未改写。

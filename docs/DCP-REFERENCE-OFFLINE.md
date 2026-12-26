# DCP外观参考转换与单表拟合

2026-11-01新增`lutphoto.dcpref`：把DCP的LookTable与色调曲线、显式逆ST模型和曝光约定组合成电脑端CUBE，再接入现有`nativefit`。**没有相机接口；这不是完整Adobe RAW渲染，也不支持3.0.3多阶段A7Look直接导入。** 当前J5仍未通过；后续[真实机身目标包](J5-SELECTED-SLOT.md)已完成，完整实际执行器尚未完成。

## 来源与依赖

QAQLeonard固定v2.1的[`references.py`](https://github.com/QAQLeonard/a7c2-fl23-research/blob/7e54d60b458847f1befa6cfd614fbf004b8b0b90/src/looks/looktool/references.py)按原始8,920字节接入，SHA-256为`c80813c8ea44fd801fc59504402e207c8bea0c92c71ba14542b82470db2c4669`。既有native/color/calibration原字节、固定程序策略和旧安装器锁不改。[来源清单](../lutphoto/_vendor/sonylooks/PROVENANCE.json)和[MIT许可](../lutphoto/_vendor/sonylooks/LICENSE.txt)保留。

参考渲染使用SciPy自然三次样条，端点二阶导数为零，沿用上游曲线过冲拒绝规则（[SciPy接口说明](https://docs.scipy.org/doc/scipy/reference/generated/scipy.interpolate.CubicSpline.html)）。新增可选电脑端依赖[SciPy 1.18.0](https://pypi.org/project/scipy/1.18.0/)；本机仅向项目`.venv`安装该版本，没有更新既有NumPy或相机依赖。普通CUBE流程不导入SciPy。研究CI同步安装此依赖，CI本身尚未远程执行。

```sh
.venv/bin/python -m pip install -r requirements-dcp.txt
.venv/bin/python -B -m lutphoto.dcpref --help
```

DCP文件及其衍生CUBE保留各自作者与使用条款，只在本地忽略目录使用，不随本仓库发布。上游素材来源及许可差异见[J5素材记录](J5-OFFLINE-PREPARATION.md#已找到的上游富士理光风格)。

## 转换约定与命令

输入规格是一个JSON对象，文件路径相对该JSON解析。下面是字段示例，阈值用于软件比较，不是通用摄影标准：

```json
{
  "schema": "a7c2-offline-dcp-reference/1",
  "profile": "source.dcp",
  "calibration": "provisional-model.json",
  "attribution": "填写DCP作者、来源和使用条款",
  "exposure_stops": 0,
  "exposure_evidence": "填写采用此曝光约定的依据",
  "domain_policy": "clip-and-report",
  "look_strength": 1.0,
  "cube_size": 65,
  "seed": 201,
  "training_samples": 12000,
  "conversion_thresholds": {"max_rgb_mae": 0.00392156862745098, "max_delta_e76_p95": 1.0},
  "fit_thresholds": {"max_rgb_mae": 0.005, "max_delta_e76_p95": 2.0}
}
```

模型须明确为`a7c2-look-calibration/1`、`bt601-limited-provisional`、`full_camera_characterization:false`，包含有依据的response_matrix、inverse_axis、inverse_curve、inverse_matrix。工具不从sRGB标签猜测ST，不自动制造逆模型或曝光值。`look_strength`可省略，省略等于1；其他字段必须显式提供，不接受额外字段。

```sh
.venv/bin/python -B -m lutphoto.dcpref \
  --spec "/path/to/local-look/spec.json" \
  --directory "/path/to/local-look/reference"
.venv/bin/python -B -m lutphoto.nativefit fit \
  --project "/path/to/local-look/reference/project.json" \
  --directory "/path/to/local-look/candidate"
```

两个输出目录均须全新。转换依次执行：输入ST编码RGB→显式逆ST→线性ProPhoto D50→曝光→DCP LookTable与曲线→编码sRGB。捐赠机型矩阵、HueSat校准、DCP基线曝光等其他标签不应用；报告列出全部标签和未使用标签，不能宣称得到Adobe/Lightroom同效果。输入曝光后的超域按`reject`拒绝或按`clip-and-report`计数；上游内部HSV、色调及输出色域截断仍保留，其内部次数没有测量。

`look_strength`范围为大于0且不超过1。小于1时按`输入ST × (1 − 强度) + 完整外观参考 × 强度`在编码sRGB中混合，再重新拟合，**不是缩放已拟合的表，也不是上游原版风格**。报告固定记录强度及混合域，用户最终选择前不会绑定相机槽位。

转换输出`reference.cube`、`model.json`及`conversion.json`。使用8,192随机点、513灰阶和8角点分别检查CUBE与直接参考的误差；三组全部满足预先声明的转换阈值后，才输出`project.json`。阈值失败仍保留诊断资料；退出0表示计算/保存完成，需另看`conversion_passed/project_exported`。原生拟合有另一组阈值和留出样本，不把转换成功当作拟合成功。

`project.json`绑定转换报告、模型与CUBE摘要，`nativefit`复核此关联；缺失/变更报告、模型、CUBE或不实通过标志均拒绝。报告关联只是文件一致性检查，不是签名、来源认证或实机证明。

## 读取与数值边界

- DCP≤8MiB、最多256标签、单个经典TIFF IFD、色调曲线2–4096点；截断、重复标签、目录别名、超量分配、非有限表值、错误编码及自然样条过冲拒绝。先作一次有界读取，再给原上游读取器提供临时私有副本，原文件不重读、不修改。
- CUBE尺寸2–65，7位小数的65³表仍在原8MiB上限内；原有CUBE严格解析、归一化节点检查不放宽。
- 实际Astia参考的三线性插值复现少量`1.0000000000000002`，被原严格拟合器拒绝。接入层现只修正不超过8个float64 epsilon（约1.78×10⁻¹⁵）的舍入越界，并记录次数；超过该范围或非有限值继续拒绝。这不适用于HDR/Log输出或真实超域值。
- 原机身资料、USB、临时机内模块、保存设置及恢复均不涉及；没有增加设备启用参数。

## 本次真实素材结果

使用已校验v2.1原DCP包中的Astia与GR Positive Film，以及固定`rendering-model-v1.json`。模型SHA为`15aa6b41d942807be5b947edcfd229602341648f0e295cb6bd3157373027a805`；曝光显式采用其`0.47994021789121644`，对应固定devicejob.py第120行的约定。该模型来自作者的有限场景，**不是本人机身标定**。没有使用3.0.3配对DCP替代原包，也没有抽取A7Look色表。

65³转换的RGB MAE/Delta E76 P95门槛在运行前固定为1/255和1.0；原生拟合门槛固定为0.005和2.0，没有为得到通过结果而放宽。

| 技术候选 | CUBE转换 | 原生拟合RGB MAE | 原生拟合Delta E76 P95 | 拟合门槛 |
| --- | --- | --- | --- | --- |
| Astia完整强度 | 通过所列采样检查 | 0.012391 | 7.4569 | 未通过 |
| GR正片完整强度 | 通过所列采样检查 | 0.017265 | 13.5079 | 未通过 |
| Astia 25%混合版 | 通过所列采样检查 | 0.003113 | 1.5161 | 通过，限暂定模型 |
| GR正片10%混合版 | 通过所列采样检查 | 0.001322 | 0.7751 | 通过，限暂定模型 |

完整强度分别有116/164个系数触限；两份失败候选保留，不能拿来生成通过的导入材料。较低强度依据完整强度误差选择为新的技术试验，改变了目标外观。**用户随后明确选定Astia 25%、自定义槽1、显示名Astia25%。** GR正片候选保留作比较，不纳入本次目标。原版拟合失败是当前模型/单表路线的结果，不能据此断言相机硬件无法实现原版。

平均/P95门槛不覆盖最差点。完整Astia的另一个10,000点转换检查最大通道误差约0.163，GR正片约0.075；完整分布及边缘色问题保留在报告，不能据平均通过宣称所有颜色都准确。仍须独立场景、肤色/灰阶/高光等分区检查与人工观感。

本机证据在`research/output/j5-dcp-integration-20261101/`：

- `real-profile-review.log`保留第一次Astia拟合因舍入越界停止的原记录，原输出不覆盖。
- `complete-review/`含两个完整强度参考、拟合候选及`real-profile-results.private.json`。
- `partial-strength-review/`含两份明确强度的参考、拟合候选及相应摘要。
- `end-to-end-review.private.json`另用独立种子10,000点直接比较原生预测与DCP参考；原档案指纹前后不变。它仍是模型计算，不是实拍。

另一种子10,000点直接比较的结果：Astia 25% RGB MAE为0.003155、Delta E76 P95为1.5321，GR正片10%为0.001373/0.7914；两者均0个系数触限，但最大通道误差分别约0.0861/0.0367。全局门槛通过不代替局部/实拍审阅。

已确认选择冻结在`research/output/j5-astia25-slot1-20261101/`，候选原字节复制并重验，选择文件恰好槽1，名称Astia25%。后续已结合J4真实材料生成并独立重验唯一目标/逆向包，见[单槽交付](J5-SELECTED-SLOT.md)；完整实际执行器、同次写前角色/源检查和独立介质仍待完成。无需连接相机。

## 验证记录

| 命令 | 结果 |
| --- | --- |
| `.venv/bin/python -B -m unittest research.tests.test_dcpref research.tests.test_nativefit research.tests.test_nativevalidate research.tests.test_importmaterials -q` | 最终79项通过，9.619秒 |
| `.venv/bin/python -B -m unittest discover -s research/tests -q` | 1241项通过，97.039秒 |
| `.venv/bin/python -B -m unittest discover -s tests -q` | 39项通过，0.049秒 |
| `.venv/bin/python -B -m unittest discover -s .upstream/a7c2_fl23_preview/tests -q` | 8项通过，0.003秒；三组共1288项 |
| `.venv/bin/python -B research/output/j5-dcp-integration-20261101/review_real_profiles_after_roundoff.py` | 退出0；两份真实完整强度的转换/拟合/独立比较完成，拟合门槛均未通过 |
| `.venv/bin/python -B research/output/j5-dcp-integration-20261101/review_partial_strength.py` | 退出0；两份明确强度的转换/拟合/独立比较完成，限模型门槛通过 |
| `.venv/bin/python -B -m lutphoto.dcpref --help`、`git diff --check` | 退出0 |

新增14项DCP测试覆盖真实格式路径、自制多字节序/单轴/忽略校准、转换/候选关联、结构边界、显式强度与失败保留；另1项验证舍入修正边界。最初专项的纯白精确相等断言不适合浮点插值，改为4×10⁻¹⁶误差内且绝不大于1后通过；生产规则未为该断言放宽。远程CI尚未执行。没有提交、推送或相机操作。

# pmuBAGE 最小数据检查与预处理工具

本工具用于判断 **pmuBAGE 已提供的事件时间序列能复用到什么程度**。它完成单个 `.npy` 文件的读取、形状与数值检查、PQVF 提取、窗口截取、基础绘图和样本导出，供 Windows、PyCharm 或 AutoDL 使用。

**pmuBAGE 不提供本课题所需的故障线路真值、真实/滞后拓扑或 PMU 到母线的映射。工具不会生成这些真值，也不会将频率/电压事件当作线路短路故障标签。**

## 1. 仓库结构与已核实事实

核对仓库：[NanpengYu/pmuBAGE](https://github.com/NanpengYu/pmuBAGE)。本项目的下载版本固定为提交 `8b2498aae97ab77ca816a6a9deff89e21d0686e7`，核对日期为 2026-11-01。

| 仓库相对路径 | 文件数量 | 每个文件形状 | 单文件大小 |
| --- | ---: | --- | ---: |
| `data/frequency/frequency_0.npy` 至 `frequency_20.npy` | 21 | `(4, 4, 100, 600)` | 7,680,128 字节，约 7.32 MiB |
| `data/voltage/voltage_0.npy` 至 `voltage_30.npy` | 31 | `(20, 4, 100, 600)` | 38,400,128 字节，约 36.62 MiB |

README 将四个轴定义为 `(事件, PQVF, PMU, 时间采样)`。通道顺序固定为 `P、Q、V、F`，依次为有功功率、无功功率、电压幅值、频率。每个事件包含 100 个合成 PMU 序列和 600 个采样点，对应约 20 秒。目录分别包含 84 个频率事件和 620 个电压事件。[官方 README](https://github.com/NanpengYu/pmuBAGE/blob/8b2498aae97ab77ca816a6a9deff89e21d0686e7/README.md)

需要保留以下区别：

- `frequency` / `voltage` 是仓库的事件分组，不是故障类型，也不是故障线路标签。
- PMU 的数组索引 `0…99` 不等于配电网母线编号；不能直接对应 IEEE 33 节点系统。
- 600 个采样点不包含绝对时间戳，也不能推导故障发生时刻。
- README 未给出完整的工程单位、标幺基值或将发布数组还原为物理量的参数。论文说明其数据处理包含标准化、中心化背景，但不能据此断言每条发布序列的标准差都是 1。[论文](https://arxiv.org/abs/2204.01095)

工具中的原始数值指 **`.npy` 文件内存储的数值**，不意味着已恢复 MW、kV 或 Hz 等工程量。

## 2. Windows 快速运行

将项目解压到例如 `D:\projects\pmubage_minimal`，在该目录打开 PowerShell。使用 Python 3.11 或 3.12；下面以 3.12 为例。无需 CUDA 或 GPU。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe download_one.py --kind frequency --index 0 --dest data
.\.venv\Scripts\python.exe pmubage_tool.py data/frequency/frequency_0.npy --event 0 --pmus 0 1 2 --out outputs/frequency0
```

这些命令直接调用虚拟环境的解释器，无需修改 PowerShell 执行策略。已下载文件时，跳过第三条命令；下载脚本不会覆盖已有文件。

下载器每次只下载一个指定分片，使用固定提交并核对仓库快照中的文件大小和 Git blob 哈希。默认流程下载约 7.32 MiB，不会克隆或下载整个数据集。已有本地文件时，也可直接将其路径传给 `pmubage_tool.py`。

选择一个电压分片：

```powershell
.\.venv\Scripts\python.exe download_one.py --kind voltage --index 0 --dest data
.\.venv\Scripts\python.exe pmubage_tool.py data/voltage/voltage_0.npy --event 0 --pmus 0 1 2 --out outputs/voltage0
```

输出目录包含：

| 文件 | 内容 |
| --- | --- |
| `inspection.json` | 源文件信息、检查范围、各通道的非有限值计数和分布统计 |
| `sample.npz` | 所选事件、PMU 和时间窗口的数值及元数据，不使用 pickle |
| `sample_metadata.json` | 可直接阅读的来源、派生信息和待仿真字段 |
| `pqvf.png` | 所选 PMU 的四通道时间序列图，最多展示前 5 个；`--no-plot` 时不生成 |

默认横轴是源事件中的采样序号，纵轴使用文件值，不擅自标注工程单位。

绘图数量限制只影响图中曲线；`sample.npz` 仍保留全部选中的 PMU。

检查命令不会覆盖已有输出文件。再次运行时请更换 `--out` 目录，以免将不同检查结果混在一起。

## 3. PyCharm 设置

1. 用 PyCharm 打开解压后的 `pmubage_minimal` 目录。
2. 在项目 Python 解释器设置中，选择 `.venv\Scripts\python.exe`。也可由 PyCharm 创建 Python 3.11/3.12 虚拟环境，再安装 `requirements.txt`。
3. 新建 Python 运行配置，脚本选择 `pmubage_tool.py`。
4. 工作目录设为项目根目录，确保相对路径从这里解析。
5. 脚本参数填写：

```text
data/frequency/frequency_0.npy --event 0 --pmus 0 1 2 --out outputs/frequency0
```

尚无数据文件时，先在 PyCharm 终端运行 `download_one.py` 的下载命令。运行后从 `outputs/frequency0` 打开 JSON 和 PNG 即可。

## 4. 检查范围和常用参数

默认只对 `--event` 指定的一个事件进行数值检查，覆盖该事件的全部 100 个 PMU 和 600 个采样点。随后按 `--pmus`、`--start`、`--stop` 选择导出窗口。因此，默认报告不能代表同一文件中的其他事件，更不能代表整个数据集。

扫描当前文件全部事件，并导出事件 0 的三个 PMU：

```powershell
.\.venv\Scripts\python.exe pmubage_tool.py data/frequency/frequency_0.npy --scan-all --event 0 --pmus 0 1 2 --out outputs/frequency0_all
```

截取采样序号 `[100, 400)`，共 300 个采样点：

```powershell
.\.venv\Scripts\python.exe pmubage_tool.py data/frequency/frequency_0.npy --event 0 --pmus 0 2 --start 100 --stop 400 --out outputs/window
```

| 参数 | 含义 |
| --- | --- |
| 输入路径 | 单个原始 `.npy` 文件；包含空格时加引号 |
| `--kind auto` | 默认设置；尝试从父目录 `frequency` / `voltage` 读取分组 |
| `--kind frequency` 或 `voltage` | 用户显式指定分组，例如文件已移到其他目录 |
| `--kind unknown` | 不指定事件分组；元数据保留未知，不根据形状猜测 |
| `--event` | 文件内的事件索引，从 0 开始 |
| `--pmus` | 保留的 PMU 数组索引，从 0 开始，例如 `0 1 2` |
| `--start` / `--stop` | 左闭右开的时间窗口，均按原事件采样序号解释 |
| `--scan-all` | 数值检查整个输入文件的全部事件 |
| `--fs 30` | 显式采用 30 次/秒构造相对时间轴，并记录参数来源 |
| `--no-plot` | 只输出数值和 JSON，不绘图 |
| `--out` | 本次输出目录；建议不同检查使用不同目录 |

`--fs 30` 与 README 的 `600 / 20` 约定相容，但它是用户提供的转换参数。时间按 `sample_index / 30` 构造，完整事件最后一个采样对应约 19.967 秒；它不会产生绝对时间戳，也不会填充 `fault_time`。

数值检查统计各通道的 NaN、正/负无穷、有限值数量、最小值、最大值、均值、标准差及恒定序列数量。恒定序列是质量检查线索，不自动判定为故障。未提供单位和工况依据时，也不据正负号或阈值作物理越限判断。

工具使用只读内存映射加载 `.npy`，并关闭 pickle 加载。形状或数据类型不符合要求时拒绝处理；发现所检查事件含非有限值时保留检查报告并以退出码 2 结束，不自动填补、裁剪或生成可训练样本。空选择、重复 PMU 索引、越界索引和非法窗口也会被拒绝。

## 5. 可复用 Python 接口

```python
from pmubage_tool import PMUFile, save_sample

with PMUFile("data/frequency/frequency_0.npy") as dataset:
    report = dataset.inspect(event_indices=[0])
    sample = dataset.get_event(
        event_index=0,
        pmu_indices=[0, 2],
        start=100,
        stop=400,
    )

print(sample.x.shape)             # (2, 300, 4)，轴为 PMU、时间、PQVF
print(sample.pqvf()["P"].shape)   # (2, 300)
print(sample.pmu_indices)         # [0, 2]，不是母线编号
print(sample.sample_indices[0])   # 100，保留原事件中的索引
assert sample.metadata["simulation_required"]["fault_line_id"] is None
save_sample(sample, "selected_sample.npz")
```

`sample.x` 保留文件数值和数据类型，是所选窗口的独立副本。`pqvf()` 返回 `P`、`Q`、`V`、`F` 四个二维数组。该接口只提供测量张量，没有图邻接、节点母线身份或监督标签；后续 GCN/GAT 仍需来自对应仿真系统的图结构与测量映射。

项目中的 `example_api.py` 也提供了完整示例。下载 `frequency_0.npy` 后，在项目根目录执行 `.\.venv\Scripts\python.exe example_api.py`，会导出 `outputs/api_sample.npz` 并验证保存、读取前后的数值一致。

加载导出文件：

```python
import json
import numpy as np

with np.load("selected_sample.npz", allow_pickle=False) as data:
    x = data["x"]
    pmu_indices = data["pmu_indices"]
    sample_indices = data["sample_indices"]
    channel_names = data["channel_names"]
    metadata = json.loads(data["metadata_json"].item())

print(x.shape, channel_names)
print(metadata["simulation_required"])
```

导出只进行选择、截取和轴重排，不默认归一化或补齐异常值。若后续为模型另行标准化，应单独保存变换参数，并只用训练集拟合参数。文件值本身尚不能直接视为可代入电气方程的工程量。

## 6. 字段来源与仿真边界

| 信息或字段 | 来源 | 可以如何使用 |
| --- | --- | --- |
| PQVF 数值、张量形状、数据类型 | 原始 `.npy` | 数值检查、序列建模、通道提取 |
| PQVF 顺序、四轴含义 | 仓库 README | 解释数组布局 |
| `source.event_kind` | 仓库目录名或用户显式参数 | 表示频率/电压事件分组；来源记录在 `event_kind_origin` |
| `source.event_index` | 文件内索引 | 追踪源事件，不是故障线路编号 |
| `pmu_indices`、`sample_indices` | 工具选择和生成的索引 | 追踪选中位置，不增加物理身份或绝对时间信息 |
| 统计量、图、重排后的 `x` | 工具派生结果 | 质量检查及统一数据接口 |
| 工程单位、绝对时间戳 | 当前文件和说明未充分提供 | 保留未知，不推断补齐 |
| `topology_id` | 必须由对应仿真生成 | 关联真实网络拓扑记录及线路参数 |
| `true_switch_state` | 必须由对应仿真生成 | 表示事件发生时真实开关状态 |
| `delayed_switch_state` | 必须由对应仿真生成 | 表示主站持有的旧开关状态 |
| `fault_line_id` | 必须由对应仿真生成 | 故障线路监督真值 |
| `fault_type` | 必须由对应仿真生成 | 如仿真中实际施加的短路类型；不能填 `frequency` / `voltage` |
| `fault_time` | 必须由对应仿真生成 | 故障施加时刻；不能根据波形极值或窗口中点填入 |
| `observed_buses` | 必须由对应仿真生成 | 实际布点母线及 PMU 与母线的映射 |

加载器不会仅凭本地文件名、父目录或正确形状认证数据来源，元数据中的 `source.file_identity_verified_by_loader` 保持 `false`。下载脚本的固定提交及哈希校验用于核验其下载的文件；将其他文件放入 `frequency` 目录本身不构成来源证明。

每个导出样本都包含以下预留结构，全部保持 `null`，并标明不具有故障线路真值：

```json
{
  "simulation_required": {
    "topology_id": null,
    "true_switch_state": null,
    "delayed_switch_state": null,
    "fault_line_id": null,
    "fault_type": null,
    "fault_time": null,
    "observed_buses": null
  }
}
```

这些字段是**接口占位**，不属于 pmuBAGE 原始标签。将任意配电网图或仿真标签写入这些字段，并不能使它们与 pmuBAGE 波形形成真实对应关系。后续应针对同一仿真事件，同时生成测量、物理线路全集、线路参数、图拓扑、真实/滞后开关状态和故障标签。

候选线路全集及候选集标签也需另行定义。评估某次拓扑滞后的影响时，应固定同一故障事件、同一测量和同一布点，分别输入真实拓扑与主站旧拓扑；再依据仿真故障线路真值计算候选集召回和缩减情况。本工具不执行这部分仿真或定位评估。

### 对当前课题的可复用程度

- **可以直接复用：** 单文件处理流程、PQVF 时间序列输入接口、数值检查、绘图与缺测处理流程的测试。
- **可作为辅助实验：** 频率/电压事件分类、时序编码器预训练；是否能迁移到配电网故障定位，需要在对应仿真数据上验证。
- **不能据此直接得出：** 故障线路定位准确率、故障候选集 Top-k 召回率、真实/滞后拓扑一致性判别性能，以及正确拓扑下的定位性能损失。

同一源事件截取出的多个窗口应留在同一训练/验证/测试分组中，避免同一事件内容跨集合泄漏。请保存文件身份和事件索引，不能仅凭导出窗口文件名划分数据。

## 7. 测试与已执行的仓库样例检查

已执行 **11 项离线单元测试，全部通过**。也已使用仓库实际发布的 `frequency_0.npy` 和 `voltage_0.npy` 验证读取、检查与导出；两份文件分别包含 4 和 20 个事件，均已做全文件非有限值检查，结果均为有限值。这只覆盖本次检查的两个分片。

无需网络即可运行程序测试：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试中的数组是用于验证轴映射、索引边界、异常值处理和空标签的**人工测试夹具**，没有物理含义，不是配电网仿真样本，也不用于证明定位性能。

实际下载的 `frequency_0.npy` 已核对为 `float64`、形状 `(4, 4, 100, 600)`，全文件数值均有限。文件内事件 0 的示例检查如下：

| 通道 | 最小值 | 最大值 |
| --- | ---: | ---: |
| V | -0.109608821864 | 0.061816760231 |
| F | -2.282153073243 | 1.698448233607 |

这是该文件的数值检查结果，不能推广为整个数据集的质量结论。特别是 V/F 中的负值不能直接解释为负的实际电压幅值或系统频率，也不应被工具自动裁成零。

代码实际运行环境为 Linux、Python 3.12.14、NumPy 2.3.5、Matplotlib 3.10.8。Windows 命令和路径按标准 Python 环境编写，未进行 Windows 实机验证。

项目包包含以下文件；原始 `.npy` 分片未打包，使用下载脚本按需获取即可。

| 文件或目录 | 用途 |
| --- | --- |
| `pmubage_tool.py` | 主程序、可导入的数据接口、绘图与导出 |
| `download_one.py` | 按固定提交下载并校验一个原始分片 |
| `repository_snapshot.json` | 已核验的 52 个原始数据文件路径、大小与 Git blob 哈希 |
| `requirements.txt` | 本次验证使用的 NumPy 与 Matplotlib 版本 |
| `example_api.py` | 通道提取、窗口导出与无 pickle 重载示例 |
| `tests/test_tool.py` | 11 项离线测试，测试数组不具有物理含义 |
| `verification/summary.json`、`verification/tests.txt` | 本次实测环境、源文件哈希与测试日志 |
| `verification/*_full_report.json` | 两个分片的全事件数值检查报告 |
| `verification/frequency0/` | 频率分片事件 0、PMU 0/1/2 的报告、图及小样本 |
| `verification/voltage0/` | 电压分片事件 19、PMU 0/2、采样 `[100, 400)` 的报告、图及小样本 |

`verification/` 是本次运行的已保存结果。其元数据中的绝对源路径记录了生成环境，不是要求你在 Windows 上创建的路径；重新运行时会记录你的实际文件路径。两个小样本直接来自已核验的公开分片，不是测试夹具，也没有附加故障线路标签。

## 8. AutoDL 与常见问题

AutoDL 上使用 CPU 即可，进入项目根目录后运行：

```bash
python3 -m pip install -r requirements.txt
python3 download_one.py --kind frequency --index 0 --dest data
python3 pmubage_tool.py data/frequency/frequency_0.npy --event 0 --pmus 0 1 2 --out outputs/frequency0
python3 -m unittest discover -s tests -v
```

绘图保存为 PNG，不要求桌面显示窗口。没有网络时，将已下载的 `.npy` 文件复制到 AutoDL 后直接检查。

| 情况 | 处理方法 |
| --- | --- |
| `FileNotFoundError` | 检查工作目录和文件路径；有空格的路径加引号 |
| 输入其实是 GitHub HTML 页面 | 下载原始 `.npy`，不要保存文件预览页；可使用提供的下载脚本 |
| 输入是 Git LFS 指针文本 | 获取实际二进制文件；指针不能当数组加载 |
| 自动识别的事件分组未知 | 保留原目录结构，或在确认来源后使用 `--kind frequency` / `voltage` |
| 形状不符 | 查看源文件和下载完整性；不要为了通过检查而强制 reshape |
| NaN/Inf 导致退出码 2 | 阅读 `inspection.json` 中计数和检查范围；由后续实验明确清洗规则 |
| 下载连接失败 | 可从固定提交的 GitHub 原始文件下载后传入；不会自动下载其他分片 |
| 模块缺失 | 使用运行脚本的同一个 Python 解释器安装 `requirements.txt` |

## 参考来源

- [pmuBAGE 官方仓库](https://github.com/NanpengYu/pmuBAGE)
- [本工具核对版本的 README](https://github.com/NanpengYu/pmuBAGE/blob/8b2498aae97ab77ca816a6a9deff89e21d0686e7/README.md)
- [pmuBAGE 论文](https://arxiv.org/abs/2204.01095)：使用原数据集进行研究时，请按作者要求引用论文。
- [NumPy `numpy.load` 官方文档](https://numpy.org/doc/stable/reference/generated/numpy.load.html)：只读内存映射和 `allow_pickle=False` 的接口说明。

# Agent 复现手册

本仓库是一套可离线运行的每日运势计算引擎。目标是：另一个 agent 克隆后，用同样输入得到同样分数和结构。

## 不要做的事

- 不要把真实出生资料、`profile.enc`、`profile.key`、`runs/` 提交进 git。
- 不要用大模型直接“编”运势替代本引擎。大模型只允许润色措辞。
- 不要改 `score`、星级、宜忌列表的方向。润色后仍应能回溯到 JSON 里的分数。
- 不要假设仓库里已经有个人档案。公开仓库只有 `profile.example.json`（虚构数据）。

## 复现步骤

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

生成一次示例结果：

```bash
python fortune.py generate --date 2026-08-13 --from-json profile.example.json
```

为真实用户生成：

1. 向用户收集：出生当地日期时间、性别、出生城市/经纬度、时区。
2. 出生时间精度不够时，把说明写入 `time_precision`，仍用最接近的钟点计算。
3. `python fortune.py init --birth ... --gender ... --lat ... --lon ...`
4. `python fortune.py generate --date YYYY-MM-DD`

## 输入档案字段

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `birth_local` | 是 | ISO 本地时间，如 `1990-06-15T08:30:00` |
| `gender` | 是 | `female` 或 `male` |
| `birth_timezone` | 否 | 默认 `Asia/Shanghai` |
| `birth_city` | 否 | 仅存档 |
| `latitude` / `longitude` | 否 | 目前占星用出生时间转 UTC；经纬度预留 |
| `time_precision` | 否 | 如 `约10:00` |

## 输出约定

`generate` 默认打印给人看的文本。`--json` 输出：

- `date` / `weekday`
- `overall_score`：1.0–5.0
- `areas`：工作 / 人际 / 财运 / 情感 / 情绪 / 健康
  - `score`
  - `text`：结论 + 依据 + 建议
  - `signals`：内部信号，可不展示给用户
- `yi` / `ji`
- `text`：完整渲染稿

完整 JSON（含 `debug`：八字、十神、相位）写入 `runs/YYYY-MM-DD.json`，供核对，不建议直接发给用户。

## 确定性

同一档案 + 同一日期，分数和结构应稳定。文案模板也是确定性的。若接入 LLM：

1. 先跑本引擎拿到 JSON
2. 只改写各维度 `text` 的表达
3. 保留分数、宜忌、日期、维度集合

## 失败处理

- `missing encryption key`：尚未 `init`，或 `FORTUNE_KEY_PATH` 指向了另一台机器的空路径。
- 缺 `swisseph` / `lunar_python` / `cryptography`：重新安装 `requirements.txt`。
- 测试失败：先确认 Python 3.11+，不要用系统残留的旧 `pyswisseph`。

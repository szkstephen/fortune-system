# fortune-system

本地优先的每日运势引擎。计算层确定性，输出按生活维度组织，便于其他 agent 直接复现。

- 八字：节气定月、流日、十神、五行、地支冲合刑害、三合/三会。
- 西方占星：Swiss Ephemeris 计算本命与当日行星位置、主要行运相位。
- 文案：由确定性模板生成。大模型只应润色措辞，不得改写分数和结论方向。
- 隐私：出生资料用 Fernet 加密。密钥在用户配置目录，密文在本地私有目录，仓库不收录。

所有结论属于传统文化和自我观察工具，不替代医疗、法律、投资或其他专业判断。

## 仓库里有什么

```text
fortune.py              # 计算引擎 + CLI
fortune_calibration.json # V3 全局参考标尺（版本化锚点）
scripts/                 # 可复现的参考队列生成脚本
tests/test_fortune.py   # 单元测试
profile.example.json    # 示例档案（虚构数据）
requirements.txt
AGENTS.md               # 给其他 agent 的复现说明
```

仓库**不包含**：

- 真实出生资料
- 加密密钥
- 历史运行结果 `runs/`

## 环境要求

- Python 3.11+
- 无需联网即可计算（Swiss Ephemeris 随 `pysweph` 安装）

## 安装

```bash
git clone <this-repo-url> fortune-system
cd fortune-system
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 初始化档案

不要把真实生辰提交进 git。用 CLI 写入加密档案：

```bash
python fortune.py init \
  --birth 1990-06-15T08:30:00 \
  --gender female \
  --city 上海 \
  --lat 31.2304 \
  --lon 121.4737 \
  --timezone Asia/Shanghai
```

或从 JSON 导入：

```bash
cp profile.example.json /tmp/my-profile.json
# 编辑 /tmp/my-profile.json 为真实资料
python fortune.py init --from-json /tmp/my-profile.json
```

默认路径：

| 内容 | 路径 |
| --- | --- |
| 加密档案 | `.fortune-private/profile.enc` |
| 密钥 | `~/.config/fortune-system/profile.key` |
| 运行结果 | `runs/YYYY-MM-DD.json` |

可用环境变量覆盖：

```bash
export FORTUNE_ROOT=/path/to/fortune-system
export FORTUNE_PRIVATE_DIR=/path/to/.fortune-private
export FORTUNE_KEY_PATH=~/.config/fortune-system/profile.key
export FORTUNE_RUN_DIR=/path/to/fortune-system/runs
```

## 生成运势

已初始化档案后：

```bash
python fortune.py generate
python fortune.py generate --date 2026-08-26
python fortune.py generate --date 2026-08-26 --json
```

不写档案、临时计算：

```bash
python fortune.py generate \
  --date 2026-08-26 \
  --from-json profile.example.json
```

`--json` 会去掉 `debug` 字段，只保留可给大模型润色的结构。完整审计数据写在 `runs/YYYY-MM-DD.json`。

## V3 评分标准

正式分数不使用个人历史或某个用户的中位数。引擎先将命局、当日地支关系与星象
合成“证据分”，再按固定、版本化的全局参考队列做分段线性标定。

- 参考队列由 240 个确定性合成命盘与 120 个目标日期组成，共 28,800 个观测。
- 覆盖 60 年出生年循环、12 个月份、12 个时辰与男女两种传统情感算法。
- 不使用任何真实用户数据；男女共用同一把分数标尺。
- `P50 -> 3.0`、`P90 -> 4.0`、`P99 -> 5.0`；六个维度分别使用自己的锚点。
- JSON 中保留 `evidence_score`、`reference_percentile`、`reference_adjustment`
  和 `calibration_version`，可以从正式分回溯原始证据。

重建标定文件：

```bash
python scripts/build_reference_calibration.py
```

## 测试

```bash
python -m unittest discover -s tests -v
```

## 本地 Web 服务

Web 界面默认读取已加密的个人档案，也支持输入任意出生日期、时间和性别做临时测算。自定义输入仅在本次请求中使用，不会保存。服务只监听本机回环地址。

```bash
.venv/bin/python webapp.py
# 打开 http://127.0.0.1:8787
```

API：`GET /api/fortune?date=YYYY-MM-DD`、`POST /api/fortune/custom`。
`POST` JSON 字段为 `birth_date` (YYYY-MM-DD)、`birth_time` (HH:MM)、`gender` (`male` / `female`) 和可选的 `target_date` (YYYY-MM-DD)。

测试使用虚构档案，不读取本机加密文件。

## 给其他 agent 的最短路径

1. clone 本仓库并安装 `requirements.txt`
2. 用对方提供的出生资料 `init`，或 `--from-json` 临时计算
3. `generate --date YYYY-MM-DD` 得到文本
4. 如需更自然的文案：只润色 `text` / 各维度 `text`，不要改 `score`、`yi`、`ji`

详见 [AGENTS.md](AGENTS.md)。

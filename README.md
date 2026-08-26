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

## 测试

```bash
python -m unittest discover -s tests -v
```

测试使用虚构档案，不读取本机加密文件。

## 给其他 agent 的最短路径

1. clone 本仓库并安装 `requirements.txt`
2. 用对方提供的出生资料 `init`，或 `--from-json` 临时计算
3. `generate --date YYYY-MM-DD` 得到文本
4. 如需更自然的文案：只润色 `text` / 各维度 `text`，不要改 `score`、`yi`、`ji`

详见 [AGENTS.md](AGENTS.md)。

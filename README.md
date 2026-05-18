# Batch Code Rewrite Tool

> 基于 LLM 的批量代码重写工具，支持并发处理、安全写回、差异预览。

## 功能特性

- 批量扫描目录，按扩展名过滤源代码文件
- 支持 `.aiignore` 规则排除不需要处理的文件
- 使用 OpenAI 兼容 API 调用大语言模型进行代码重写
- 指数退避重试机制，应对限流和网络波动
- 默认 dry-run 模式，安全预览变更
- 生成 unified diff 格式差异，便于人工审查
- 原子性写回 + 自动备份，写入失败可恢复
- 支持指定行范围局部重写
- 可选 Python 语法编译检查

## 安装

### 1. 克隆项目

```bash
git clone <repo-url>
cd PythonProject
```

### 2. 创建虚拟环境

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/macOS
source .venv/bin/activate
```

### 3. 安装依赖

```bash
pip install -r requirements.txt
```

## 环境变量配置

复制 `.env.example` 为 `.env` 并填入真实值：

```bash
cp .env.example .env
```

| 变量名 | 必填 | 默认值 | 说明 |
|--------|------|--------|------|
| `OPENAI_API_KEY` | 是 | - | API 密钥 |
| `OPENAI_BASE_URL` | 是 | - | API 基础地址 |
| `OPENAI_MODEL` | 否 | `Qwen/Qwen2.5-72B-Instruct` | 模型名称 |
| `MAX_WORKERS` | 否 | `5` | 并发线程数 |
| `OPENAI_TIMEOUT_SECONDS` | 否 | `60` | 请求超时（秒） |
| `OPENAI_MAX_RETRIES` | 否 | `5` | 最大重试次数 |
| `DRY_RUN` | 否 | `true` | 默认 dry-run 模式 |
| `PY_COMPILE_CHECK` | 否 | `false` | Python 编译检查 |
| `DEFAULT_EXTENSIONS` | 否 | `.py,.js,.ts,.java,.go,.cpp` | 扫描扩展名 |

## 运行示例

### 示例 1：只看 diff（默认 dry-run 模式）

```bash
python main.py run "优化这些文件的代码结构" src/
```

默认开启 `--dry-run`，只输出 diff 不写回文件，安全预览变更。

### 示例 2：实际写回文件

```bash
python main.py run "添加类型注解" src/ --no-dry-run
```

使用 `--no-dry-run` 关闭安全模式，模型重写结果将写回原文件（自动创建备份）。

### 示例 3：指定 prompt 文件

```bash
python main.py run "重构代码" src/ --prompt-file prompts/optimize.md --dry-run
```

使用自定义 prompt 模板文件，模板中可使用 `{task}`、`{code}`、`{lang}` 变量。

### 示例 4：仅处理指定行范围

```bash
python main.py run "优化这个函数" src/model_client.py --range 30:55
```

只提取第 30-55 行发送给模型，重写后合并回完整文件。

### 示例 5：覆盖模型和并发数

```bash
python main.py run "添加错误处理" src/ --model gpt-4o --max-workers 3 --timeout 120
```

通过 CLI 参数覆盖环境变量中的模型、并发数和超时设置。

### 示例 6：仅输出 diff 不做任何写入

```bash
python main.py run "转换为异步代码" src/ --diff-only
```

`--diff-only` 模式下即使关闭 dry-run 也不会写回。

## 项目结构

```
PythonProject/
├── main.py              # 入口文件
├── src/                 # 核心源码包
│   ├── __init__.py      # 包初始化，统一导出
│   ├── config.py        # 配置加载与管理
│   ├── prompt.py        # Prompt 模板加载与渲染
│   ├── model_client.py  # 模型 API 调用与重试
│   ├── file_scanner.py  # 文件扫描与过滤
│   ├── writer.py        # Diff 生成与安全写回
│   └── main.py          # CLI 命令定义与工作流编排
├── prompts/             # Prompt 模板目录
│   ├── default.md       # 默认 prompt
│   └── optimize.md      # 优化专用 prompt
├── .env.example         # 环境变量示例
├── .aiignore            # 文件忽略规则
├── requirements.txt     # Python 依赖
└── README.md            # 本文件
```

## CLI 参数一览

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `task` | 位置参数 | 必填 | 任务描述 |
| `paths` | 位置参数 | 必填 | 文件/目录路径 |
| `--prompt-file` | 可选 | None | Prompt 模板文件 |
| `--prompt-text` | 可选 | None | 内联 prompt |
| `--model` | 可选 | 环境变量 | 模型名称 |
| `--max-workers` | 可选 | 5 | 并发数 |
| `--extensions` | 可选 | 配置值 | 扩展名过滤 |
| `--timeout` | 可选 | 60 | 超时秒数 |
| `--dry-run/--no-dry-run` | 布尔 | True | dry-run 模式 |
| `--diff-only` | 布尔 | False | 仅输出 diff |
| `--keep-backup/--no-backup` | 布尔 | True | 保留备份 |
| `--range` | 可选 | None | 行范围 (start:end) |
| `--py-compile/--no-py-compile` | 布尔 | 配置值 | Python 编译检查 |

## 注意事项

- 默认开启 `--dry-run`，确保首次使用不会意外修改文件
- 写回时自动创建 `.bak.{timestamp}` 备份文件
- `.aiignore` 语法兼容 `.gitignore`
- 模型输出会经过校验，空输出或解释性文本会被拒绝
- 支持任何 OpenAI 兼容 API（如 vLLM、Ollama、Azure OpenAI）

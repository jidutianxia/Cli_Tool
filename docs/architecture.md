# 项目架构说明

> 本文档详细说明 Batch Code Rewrite Tool 的模块划分、数据流和设计决策。

## 架构概览

```
┌─────────────────────────────────────────────────────────┐
│                    main.py (入口)                         │
└─────────────────────┬───────────────────────────────────┘
                      │
┌─────────────────────▼───────────────────────────────────┐
│              src/main.py (CLI 编排层)                     │
│  - 解析命令行参数                                         │
│  - 协调各模块完成工作流                                    │
│  - 并发调度与结果汇总                                     │
└──┬──────┬──────┬──────┬──────┬──────────────────────────┘
   │      │      │      │      │
   ▼      ▼      ▼      ▼      ▼
┌─────┐┌─────┐┌─────┐┌─────┐┌─────┐
│config││prompt││model ││file  ││writer│
│.py   ││.py   ││client││scan  ││.py   │
│      ││      ││.py   ││ner.py││      │
└─────┘└─────┘└─────┘└─────┘└─────┘
```

## 模块职责

### 1. `src/config.py` — 配置加载与管理

**职责：**
- 定义所有运行时配置的数据结构
- 从 `.env` 文件和环境变量加载配置
- 合并 CLI 参数覆盖
- 提供合理的默认值

**核心类：**
- `AppConfig` — 不可变配置数据类，线程安全
- `CliOverrides` — CLI 覆盖参数容器

**设计决策：**
- 使用 `frozen=True` 的 dataclass 确保配置不可变
- 配置优先级：CLI > 环境变量 > 默认值
- 必填项（API Key、Base URL）缺失时立即报错

---

### 2. `src/prompt.py` — Prompt 模板加载与渲染

**职责：**
- 从文件或内联文本加载 prompt 模板
- 将任务、代码、语言信息注入模板
- 追踪 prompt 来源用于日志

**核心类：**
- `PromptSpec` — 记录模板内容和来源

**模板变量：**
- `{task}` — 用户指定的任务描述
- `{code}` — 待处理的源代码
- `{lang}` — 检测到的编程语言

---

### 3. `src/model_client.py` — 模型 API 调用与重试

**职责：**
- 封装 OpenAI 兼容 API 调用
- 实现指数退避重试（含随机抖动）
- 校验模型输出质量
- 从 markdown 响应中提取纯代码

**核心类：**
- `ModelClient` — API 客户端，线程安全
- `ModelOutputError` — 输出不可用异常

**重试策略：**
| 异常类型 | 行为 | 退避上限 |
|----------|------|----------|
| RateLimitError (429) | 重试 | 60 秒 |
| APITimeoutError | 重试 | 30 秒 |
| APIConnectionError | 重试 | 30 秒 |
| InternalServerError (5xx) | 重试 | 30 秒 |
| BadRequestError (400) | 立即失败 | - |
| AuthenticationError (401) | 立即失败 | - |

**退避公式：** `min(base × 2^attempt + random(0,1), cap)`

---

### 4. `src/file_scanner.py` — 文件扫描与过滤

**职责：**
- 递归收集目标目录下的文件
- 按扩展名过滤
- 应用 `.aiignore` 忽略规则

**处理流水线：**
```
输入路径 → collect_files → filter_extensions → apply_ignore → 最终列表
```

**忽略规则：**
- 使用 `pathspec` 库，兼容 `.gitignore` 语法
- 优先读取 `.aiignore` 文件
- 文件不存在时使用内置默认规则

---

### 5. `src/writer.py` — Diff 生成与安全写回

**职责：**
- 提取/合并指定行范围
- 生成 unified diff 格式差异
- 原子性安全写回文件
- Python 文件编译检查

**安全写回流程：**
```
原文件 → 创建备份(.bak.timestamp) → 写入临时文件(.tmp) → 替换原文件
                                                          ↓ (失败)
                                                     从备份恢复
```

**Diff 改进：**
- 指定 range 时，先合成最终完整文件再与原文件比较
- 输出标准 unified diff 格式，包含上下文行
- 便于人工审查和 patch 工具使用

---

### 6. `src/main.py` — CLI 命令与工作流编排

**职责：**
- 定义 Typer CLI 接口
- 编排完整处理流程
- 并发调度文件处理
- 输出可验证的结果摘要

**并发模型：**
- 使用 `ThreadPoolExecutor` 并发处理文件
- `as_completed` 按完成顺序收集结果
- 每个文件独立处理，互不影响
- 单个文件失败不影响其他文件

## 数据流

```
用户输入 (CLI)
    │
    ▼
配置加载 (config.py)
    │
    ▼
文件扫描 (file_scanner.py)
    │
    ▼
┌───────────────── 并发处理 ─────────────────┐
│  文件 → 读取 → 检测语言                      │
│    → 加载 prompt (prompt.py)                │
│    → 提取行范围 (writer.py)                  │
│    → 渲染 prompt (prompt.py)                │
│    → 调用模型 (model_client.py)             │
│    → 校验输出 (model_client.py)             │
│    → 合并内容 (writer.py)                   │
│    → 生成 diff (writer.py)                  │
│    → 写回文件 (writer.py, 如非 dry-run)      │
└─────────────────────────────────────────────┘
    │
    ▼
结果汇总与输出
```

## 配置层次

```
代码默认值 (config.py 中的常量)
    ↑ 被覆盖
.env 文件 / 环境变量
    ↑ 被覆盖
CLI 命令行参数
```

## 版本控制策略

- `src/` 目录下所有 `.py` 文件纳入版本控制
- `.aiignore` 排除构建产物、缓存、密钥文件
- `.env` 不提交（含真实密钥），`.env.example` 提交
- `__pycache__/` 和 `.pyc` 文件排除

## 下一步建设性意见

### 短期改进（建议优先实施）

1. **添加单元测试**
   - 为每个模块编写 pytest 测试
   - 使用 `unittest.mock` 模拟 API 调用
   - 覆盖边界情况：空文件、超大文件、无效 range

2. **添加日志系统**
   - 替换 `typer.echo` 为 `logging` 模块
   - 支持 `--verbose` / `--quiet` 级别控制
   - 记录每次 API 调用的耗时和 token 用量

3. **添加进度条**
   - 使用 `rich` 或 `tqdm` 显示处理进度
   - 大批量文件时提升用户体验

### 中期改进

4. **支持异步并发**
   - 将 `ThreadPoolExecutor` 替换为 `asyncio` + `httpx`
   - 对 I/O 密集型的 API 调用更高效

5. **增加缓存机制**
   - 对相同文件+相同 prompt 的结果缓存
   - 避免重复调用 API 浪费 token

6. **支持 streaming 输出**
   - 大文件处理时实时显示模型输出
   - 减少用户等待焦虑

### 长期改进

7. **插件化 prompt 系统**
   - 支持 prompt 链（多步骤重写）
   - 支持条件 prompt（按语言/文件类型选择）

8. **Web UI / TUI 界面**
   - 提供交互式 diff 审查界面
   - 支持逐文件确认写回

9. **CI/CD 集成**
   - 提供 GitHub Action
   - 支持 PR 中自动运行并评论 diff

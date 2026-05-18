"""
配置加载模块 (config.py)

功能说明：
    - 从 .env 文件和环境变量加载运行时配置
    - 定义 AppConfig 数据类，统一管理所有配置项
    - 支持 CLI 参数覆盖环境变量默认值
    - 提供合理的默认值，确保零配置也能启动

配置优先级（从高到低）：
    CLI 参数 > 环境变量 > 代码默认值
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Iterable

from dotenv import load_dotenv

# ============================================================
# 默认值常量
# ============================================================

# 默认扫描的源代码文件扩展名
DEFAULT_EXTENSIONS = {".py", ".js", ".ts", ".java", ".go", ".cpp"}

# 默认忽略规则（当 .aiignore 文件不存在时使用）
DEFAULT_IGNORES = [
    ".git/",
    ".idea/",
    ".vscode/",
    ".venv/",
    "venv/",
    "__pycache__/",
    "dist/",
    "build/",
    "node_modules/",
    "*.log",
    "*.min.js",
    "*.bak",
    "*.bak.*",
    "*.pyc",
    ".env",
]


# ============================================================
# 配置数据类
# ============================================================


@dataclass(frozen=True)
class AppConfig:
    """应用运行时配置（不可变）。

    所有字段在实例化后不可修改，保证线程安全。
    """

    api_key: str                        # OpenAI 兼容 API 密钥
    base_url: str                       # API 基础地址
    model: str                          # 模型名称
    max_workers: int                    # 并发线程数
    default_extensions: tuple[str, ...]  # 扫描的文件扩展名
    timeout_seconds: float              # 单次 API 请求超时（秒）
    max_retries: int                    # 最大重试次数
    dry_run_default: bool               # 默认是否为 dry-run 模式
    py_compile_check: bool              # 是否对 Python 文件执行编译检查


@dataclass(frozen=True)
class CliOverrides:
    """CLI 命令行覆盖参数。

    仅包含用户通过命令行显式指定的值，
    None 表示未指定，使用环境变量或默认值。
    """

    model: str | None = None
    max_workers: int | None = None
    extensions: tuple[str, ...] | None = None
    timeout_seconds: float | None = None
    dry_run: bool | None = None
    py_compile_check: bool | None = None


# ============================================================
# 辅助函数
# ============================================================


def _csv_to_extensions(value: str | None, fallback: Iterable[str]) -> tuple[str, ...]:
    """将逗号分隔的扩展名字符串解析为标准化元组。

    处理逻辑：
        - 自动补全缺失的点号前缀
        - 统一转为小写
        - 去重并排序
    """
    if not value:
        return tuple(sorted({
            item.lower() if item.startswith(".") else f".{item.lower()}"
            for item in fallback
        }))
    return tuple(sorted({
        item.strip().lower() if item.strip().startswith(".") else f".{item.strip().lower()}"
        for item in value.split(",")
        if item.strip()
    }))


# ============================================================
# 主加载函数
# ============================================================


def load_config(overrides: CliOverrides | None = None) -> AppConfig:
    """加载配置：读取 .env → 合并环境变量 → 应用 CLI 覆盖。

    验证流程：
        1. 检查 OPENAI_API_KEY 是否存在
        2. 检查 OPENAI_BASE_URL 是否存在
        3. 合并所有配置源，返回不可变 AppConfig
    """
    load_dotenv()
    overrides = overrides or CliOverrides()

    # 必填项校验
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise ValueError("OPENAI_API_KEY 未设置，请在 .env 文件或环境变量中配置")

    base_url = os.getenv("OPENAI_BASE_URL", os.getenv("OPENAI_API_BASE_URL", "")).strip()
    if not base_url:
        raise ValueError("OPENAI_BASE_URL 未设置，请在 .env 文件或环境变量中配置")

    # 可选项：CLI 覆盖 > 环境变量 > 默认值
    model = overrides.model or os.getenv("OPENAI_MODEL", "Qwen/Qwen2.5-72B-Instruct").strip()
    max_workers = overrides.max_workers or int(os.getenv("MAX_WORKERS", "5"))
    timeout_seconds = overrides.timeout_seconds or float(os.getenv("OPENAI_TIMEOUT_SECONDS", "60"))
    max_retries = int(os.getenv("OPENAI_MAX_RETRIES", "5"))
    dry_run_default = os.getenv("DRY_RUN", "true").lower() in {"1", "true", "yes", "on"}
    py_compile_check = os.getenv("PY_COMPILE_CHECK", "false").lower() in {"1", "true", "yes", "on"}

    # 扩展名解析
    extensions_env = os.getenv("DEFAULT_EXTENSIONS")
    default_extensions = overrides.extensions or _csv_to_extensions(extensions_env, DEFAULT_EXTENSIONS)

    # 布尔型 CLI 覆盖（None 表示未指定）
    if overrides.dry_run is not None:
        dry_run_default = overrides.dry_run
    if overrides.py_compile_check is not None:
        py_compile_check = overrides.py_compile_check

    return AppConfig(
        api_key=api_key,
        base_url=base_url,
        model=model,
        max_workers=max_workers,
        default_extensions=default_extensions,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        dry_run_default=dry_run_default,
        py_compile_check=py_compile_check,
    )

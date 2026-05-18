"""
src 包初始化模块

功能说明：
    将 src 目录注册为 Python 包，统一导出核心组件，
    方便外部通过 `from src import ...` 使用。
"""

from .config import AppConfig, CliOverrides, load_config
from .file_scanner import apply_ignore, collect_files, filter_extensions, load_ignore_spec
from .model_client import ModelClient, ModelOutputError, extract_code_from_response, validate_model_output
from .prompt import PromptSpec, load_prompt, render_prompt
from .writer import compile_python_file, extract_range, merge_range, safe_write, unified_diff

__all__ = [
    "AppConfig",
    "CliOverrides",
    "load_config",
    "collect_files",
    "filter_extensions",
    "apply_ignore",
    "load_ignore_spec",
    "ModelClient",
    "ModelOutputError",
    "extract_code_from_response",
    "validate_model_output",
    "PromptSpec",
    "load_prompt",
    "render_prompt",
    "compile_python_file",
    "extract_range",
    "merge_range",
    "safe_write",
    "unified_diff",
]

"""
文件扫描模块 (file_scanner.py)

功能说明：
    - 递归收集目标目录下的所有文件
    - 按扩展名过滤，只保留支持的源代码文件
    - 加载 .aiignore 规则，排除不需要处理的文件
    - 使用 pathspec 库实现 gitignore 兼容的匹配语法

处理流程：
    collect_files → filter_extensions → apply_ignore → 最终文件列表
"""

from __future__ import annotations

from pathlib import Path

import pathspec

from .config import DEFAULT_IGNORES


# ============================================================
# 忽略规则加载
# ============================================================


def load_ignore_spec(ignore_file: str = ".aiignore") -> pathspec.PathSpec:
    """加载忽略规则文件，返回 PathSpec 匹配器。

    加载逻辑：
        - 如果 .aiignore 存在，读取其中的规则
        - 如果不存在，使用 DEFAULT_IGNORES 作为回退
        - 空行和 # 开头的注释行会被 pathspec 自动忽略
    """
    path = Path(ignore_file)
    if not path.exists():
        return pathspec.PathSpec.from_lines("gitwildmatch", DEFAULT_IGNORES)
    lines = path.read_text(encoding="utf-8").splitlines()
    return pathspec.PathSpec.from_lines("gitwildmatch", lines)


# ============================================================
# 文件收集
# ============================================================


def collect_files(paths: list[str]) -> list[Path]:
    """将输入路径展开为扁平的文件列表。

    支持的输入：
        - 单个文件路径：直接加入列表
        - 目录路径：递归遍历所有子文件
        - 不存在的路径：静默跳过
    """
    collected: list[Path] = []
    for item in paths:
        path = Path(item)
        if path.is_file():
            collected.append(path)
        elif path.is_dir():
            for candidate in path.rglob("*"):
                if candidate.is_file():
                    collected.append(candidate)
    return collected


# ============================================================
# 过滤器
# ============================================================


def filter_extensions(files: list[Path], extensions: tuple[str, ...]) -> list[Path]:
    """按扩展名过滤文件列表。

    只保留扩展名在 extensions 元组中的文件。
    比较时统一转为小写，确保大小写不敏感。
    """
    ext_set = set(extensions)
    return [f for f in files if f.suffix.lower() in ext_set]


def apply_ignore(files: list[Path], spec: pathspec.PathSpec) -> list[Path]:
    """应用忽略规则，排除匹配的文件。

    将文件路径转为相对于当前工作目录的相对路径后进行匹配，
    确保规则中的路径模式能正确生效。
    """
    cwd = Path.cwd().resolve()
    kept: list[Path] = []
    for file in files:
        try:
            relative = file.resolve().relative_to(cwd)
        except ValueError:
            # 文件不在工作目录下，使用文件名匹配
            relative = Path(file.name)
        # 使用正斜杠确保跨平台兼容
        if not spec.match_file(str(relative).replace("\\", "/")):
            kept.append(file)
    return kept

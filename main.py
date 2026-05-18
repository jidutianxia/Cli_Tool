"""
项目入口文件

功能说明：
    作为包外部的启动脚本，导入 src 包中的 Typer 应用并运行。
    用户通过 `python main.py` 启动 CLI。
"""

from src.main import app

if __name__ == "__main__":
    app()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 文件智能重命名 - 桌面端入口。

依赖:本地已安装 Ollama + ffmpeg。
"""
from __future__ import annotations

import sys
from pathlib import Path

# 确保项目根目录在 sys.path 中(支持从任意位置 python main.py 启动)
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _preflight_check():
    """启动前友好提示缺失的依赖,而不是抛堆栈。"""
    missing = []
    try:
        import PyQt6  # noqa: F401
    except ImportError:
        missing.append("PyQt6 (pip install PyQt6)")
    try:
        import requests  # noqa: F401
    except ImportError:
        missing.append("requests (pip install requests)")
    if missing:
        sys.stderr.write(
            "缺少以下依赖:\n  - " + "\n  - ".join(missing) +
            "\n\n请运行: pip install -r requirements.txt\n"
        )
        sys.exit(1)


def _install_excepthook(window):
    """
    挂载全局异常钩子(仅主线程相关 Python 异常)。
    作用:未捕获异常打印到日志面板 + 弹错,严禁程序静默闪退。
    """
    import traceback

    def _hook(exc_type, exc_value, exc_tb):
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            print("UNHANDLED EXCEPTION:\n" + text, file=sys.stderr)
        except Exception:
            pass
        try:
            # 转发给主窗口:写入日志面板 + 弹错误框
            window.handle_unhandled_exception(text)
        except Exception:
            pass

    sys.excepthook = _hook


def main():
    _preflight_check()
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt
    # PyQt6 默认开启 High DPI,但显式设置策略更稳
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("AI Renamer GUI")

    # 中文字体兜底(避免部分 Windows 环境下中文乱码)
    font = app.font()
    font.setFamilies(["Microsoft YaHei UI", "Microsoft YaHei",
                      "PingFang SC", "Noto Sans CJK SC", "Arial"])
    app.setFont(font)

    from ui.main_window import MainWindow
    w = MainWindow()
    _install_excepthook(w)   # 必须在 show 之前挂载,捕获后续所有未处理异常
    w.resize(1280, 800)      # 默认尺寸 1280x800,可自由调整大小
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

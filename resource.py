"""跨打包/开发模式的资源定位。

- 打包运行(PyInstaller onefile/onedir):sys._MEIPASS 指向解压出来的资源根目录。
- 开发运行:回退到项目根目录。

用法:
    path = get_resource_path("ffmpeg", "ffmpeg.exe")
返回绝对路径字符串;若全部候选都不存在,返回拼接路径(由调用方决定报错)。
"""
from __future__ import annotations

import os
import sys
from typing import Optional


def is_frozen() -> bool:
    """判断是否运行在 PyInstaller 打包环境中。"""
    return bool(getattr(sys, "frozen", False))


def _bundle_root() -> str:
    """PyInstaller 打包时资源根目录(sys._MEIPASS);未打包时返回空。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return str(meipass)
    return ""


def _project_root() -> str:
    """开发模式下项目根目录:本文件(resource.py)所在目录的父目录。"""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_resource_path(*relative_parts: str) -> str:
    """
    按优先级定位一个打包/源码内的资源文件:
    1. sys._MEIPASS(onefile 临时解压目录 / onedir 的 _internal)
    2. 项目根目录下相对路径(开发模式)
    返回绝对路径字符串。
    """
    parts = os.path.join(*relative_parts)

    # 1) 打包环境
    bundle = _bundle_root()
    if bundle:
        cand = os.path.join(bundle, parts)
        if _exists(cand):
            return cand

    # 2) 开发环境:项目根
    cand = os.path.join(_project_root(), parts)
    if _exists(cand):
        return cand

    # 3) 直接当前工作目录
    cand = os.path.join(os.getcwd(), parts)
    if _exists(cand):
        return cand

    # 兜底:返回拼接路径(不抛错,交由调用方提示缺失)
    if bundle:
        return os.path.join(bundle, parts)
    return os.path.join(_project_root(), parts)


def _exists(path: str) -> bool:
    try:
        return os.path.exists(path)
    except Exception:
        return False


def bundled_ffmpeg() -> Optional[str]:
    """定位打包内 ffmpeg.exe(找不到返回 None)。"""
    p = get_resource_path("ffmpeg", "ffmpeg.exe")
    return str(p) if os.path.isfile(p) else None


def bundled_ffprobe() -> Optional[str]:
    """定位打包内 ffprobe.exe(找不到返回 None)。"""
    p = get_resource_path("ffmpeg", "ffprobe.exe")
    return str(p) if os.path.isfile(p) else None
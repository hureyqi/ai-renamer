"""全局配置:常量、默认值、配置持久化。"""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

from resource import bundled_ffmpeg, bundled_ffprobe


# ──────────────────── 文件类型常量 ────────────────────
VIDEO_EXTS = {
    ".mp4", ".mkv", ".mov", ".avi", ".flv", ".wmv", ".webm",
    ".m4v", ".mpg", ".mpeg", ".ts", ".3gp", ".rmvb", ".rm",
}
IMAGE_EXTS = {
    ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp",
    ".tiff", ".tif", ".heic", ".heif", ".avif",
}

# Windows / macOS / Linux 通用非法文件名字符
ILLEGAL_FILENAME_CHARS = set('\\/:*?"<>|')

DEFAULT_BASE_URL = "http://localhost:11434"
DEFAULT_MODEL = "llava"
DEFAULT_FRAMES = 3          # 视频抽帧数
DEFAULT_CHARS = 25          # 文件名最大字符数
DEFAULT_LANGUAGE = "中文"   # 输出语言
DEFAULT_MAX_RENAME_RETRY = 999  # 重名兜底上限


# ──────────────────── 配置对象 + 持久化 ────────────────────
@dataclass
class AppConfig:
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    frames: int = DEFAULT_FRAMES
    chars: int = DEFAULT_CHARS
    language: str = DEFAULT_LANGUAGE
    custom_prompt: str = ""
    last_dir: str = ""
    theme: str = "light"   # "light" / "dark" / "system"

    @classmethod
    def load(cls, path: Path) -> "AppConfig":
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                # 仅取已知字段,避免旧配置多余键报错
                known = {f for f in cls.__dataclass_fields__}
                return cls(**{k: v for k, v in data.items() if k in known})
            except Exception:
                pass
        return cls()

    def save(self, path: Path) -> None:
        try:
            path.write_text(
                json.dumps(asdict(self), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass


def config_path() -> Path:
    """配置文件路径:~/.ai-renamer-gui.json(跨平台)。"""
    return Path.home() / ".ai-renamer-gui.json"


def detect_ffmpeg() -> Optional[str]:
    """
    探测 ffmpeg 可执行路径。
    优先级: 1) 打包内资源(ffmpeg/ffmpeg.exe)  2) 系统 PATH 中的 ffmpeg。
    找不到返回 None——这样便携版即使没装系统 ffmpeg 也能用内置的。
    """
    bundled = bundled_ffmpeg()
    if bundled:
        return bundled
    return shutil.which("ffmpeg")


def detect_ffprobe() -> Optional[str]:
    """探测 ffprobe 可执行路径(优先打包内资源,其次系统 PATH)。"""
    bundled = bundled_ffprobe()
    if bundled:
        return bundled
    return shutil.which("ffprobe")

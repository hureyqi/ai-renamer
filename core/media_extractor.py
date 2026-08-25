"""媒体处理:视频抽帧 + 时长探测,全部使用 subprocess + list 参数,杜绝命令注入。"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Optional

from config import detect_ffmpeg, detect_ffprobe


# 多模态输入的最大边长(px)。限制在 1024 内可大幅降低视觉 token 消耗,
# 避免触发 Ollama 的 exceed_context_size_error。
MAX_IMAGE_SIDE = 1024


class FFmpegNotFoundError(RuntimeError):
    """未检测到 ffmpeg / ffprobe(系统 PATH 与打包资源均无)。"""


def _scale_vf(max_side: int) -> str:
    """生成把较长边限制到 max_side 且保持宽高比的 scale 滤镜(装帧/图片通用)。"""
    return (
        f"scale='if(gt(iw\\,ih),{max_side},-2)':'if(gt(iw\\,ih),-2,{max_side})'"
    )


def _create_no_window_flag() -> int:
    """
    打包/运行于 Windows 时,设置 CREATE_NO_WINDOW,避免截帧瞬间弹出黑色 CMD 窗口。
    其他平台无此常量,返回 0。
    """
    if sys.platform == "win32":
        return int(0x08000000)  # CREATE_NO_WINDOW
    return 0


def _run(cmd: list, timeout: int):
    """统一执行子进程,隐藏窗口 + 捕获输出,使用 list 参数保证中文/空格路径安全。"""
    flags = _create_no_window_flag()
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=flags,
    )


def _ensure_ffmpeg() -> str:
    ffmpeg = detect_ffmpeg() or shutil.which("ffmpeg")
    if not ffmpeg:
        raise FFmpegNotFoundError(
            "未找到 ffmpeg,请安装并加入 PATH,或使用内置 ffmpeg 的便携版"
        )
    return ffmpeg


def _ensure_ffprobe() -> str:
    ffprobe = detect_ffprobe() or shutil.which("ffprobe")
    if not ffprobe:
        raise FFmpegNotFoundError(
            "未找到 ffprobe,请与 ffmpeg 一并安装"
        )
    return ffprobe


def get_video_duration(video_path: Path) -> float:
    """通过 ffprobe 获取视频时长(秒)。"""
    ffprobe = _ensure_ffprobe()
    cmd = [
        ffprobe,
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    proc = _run(cmd, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe 失败: {proc.stderr.strip()}")
    try:
        return float(proc.stdout.strip())
    except ValueError as e:
        raise RuntimeError(f"无法解析视频时长: {proc.stdout!r}") from e


def extract_frames(
    video_path: Path,
    num_frames: int = 3,
    output_dir: Optional[Path] = None,
) -> tuple[list[Path], str]:
    """
    从视频中均匀抽取 num_frames 帧,返回 (帧路径列表, 视频 prompt 描述)。

    - output_dir: 默认使用临时目录(自动清理责任由调用方承担)
    - 视频 prompt 用于告诉 LLM 这些帧的采样信息
    """
    ffmpeg = _ensure_ffmpeg()
    video_path = Path(video_path)

    if num_frames < 1:
        num_frames = 1

    if output_dir is None:
        output_dir = Path(tempfile.gettempdir()) / "ai-renamer-gui" / uuid.uuid4().hex
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    duration = get_video_duration(video_path)
    # 抽帧数不超过视频时长(秒)向下取整
    n = max(1, min(num_frames, max(1, int(duration))))
    frame_rate = n / max(duration, 0.001)
    frame_interval = duration / n

    cmd = [
        ffmpeg,
        "-y",
        "-i", str(video_path),
        # 抽帧同时把较长边限制到 MAX_IMAGE_SIDE,减少视觉 token 消耗
        "-vf", f"fps={frame_rate:.6f},{_scale_vf(MAX_IMAGE_SIDE)}",
        "-frames:v", str(n),
        "-q:v", "2",
        str(output_dir / "frame_%03d.jpg"),
        "-loglevel", "error",
    ]
    proc = _run(cmd, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg 抽帧失败: {proc.stderr.strip()}")

    frames: list[Path] = []
    for i in range(1, n + 1):
        p = output_dir / f"frame_{i:03d}.jpg"
        # 严格校验:文件必须存在且体积 > 0,避免向 Ollama 发送空/损坏帧引发 HTTP 400
        if p.exists() and p.stat().st_size > 0:
            frames.append(p)
    if not frames:
        raise RuntimeError("ffmpeg 未输出任何帧文件")

    prompt = (
        f"这是一段时长 {duration:.1f} 秒的视频,共抽取 {n} 帧,"
        f"平均每 {frame_interval:.1f} 秒一帧。请综合所有帧判断视频主题。"
    )
    return frames, prompt


def _probe_size(path: Path) -> tuple[int, int]:
    """通过 ffprobe 探测图像/视频帧的宽高。"""
    ffprobe = _ensure_ffprobe()
    cmd = [
        ffprobe, "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "csv=s=x:p=0",
        str(path),
    ]
    proc = _run(cmd, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe 尺寸探测失败: {proc.stderr.strip()}")
    try:
        w, h = proc.stdout.strip().split(",")
        return int(w), int(h)
    except Exception as e:
        raise RuntimeError(f"无法解析图像尺寸: {proc.stdout!r}") from e


def downscale_image_if_needed(
    source: Path, max_side: int = MAX_IMAGE_SIDE
) -> Path:
    """
    将图片(或帧)等比例限制到 max_side 边长内,返回新路径。

    - 较长边已 ≤ max_side 时原样返回,不做任何处理(零开销)
    - 需放大/超限时用 ffmpeg 压缩到临时 jpg;任何失败都退回原图,绝不阻断流程
    """
    source = Path(source)
    if not source.exists() or source.stat().st_size <= 0:
        return source
    try:
        w, h = _probe_size(source)
        if max(w, h) <= max_side:
            return source
        ffmpeg = _ensure_ffmpeg()
        out_dir = Path(tempfile.gettempdir()) / "ai-renamer-gui" / "downscale"
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"{source.stem}_{uuid.uuid4().hex[:8]}.jpg"
        cmd = [
            ffmpeg, "-y", "-i", str(source),
            "-vf", _scale_vf(max_side),
            "-q:v", "2", str(out), "-loglevel", "error",
        ]
        proc = _run(cmd, timeout=120)
        if proc.returncode == 0 and out.exists() and out.stat().st_size > 0:
            return out
    except Exception:
        pass
    return source


def make_thumbnail(source: Path, size: int = 96) -> Optional[Path]:
    """
    为表格预览生成缩略图:图片直接缩放;视频取第一帧。
    返回缩略图路径,失败返回 None。
    """
    try:
        out_dir = Path(tempfile.gettempdir()) / "ai-renamer-gui" / "thumbs"
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"{source.stem}_{uuid.uuid4().hex[:8]}.jpg"

        ext = source.suffix.lower()
        if ext in {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif"}:
            ffmpeg = _ensure_ffmpeg()
            cmd = [
                ffmpeg, "-y", "-i", str(source),
                "-vf", f"scale={size}:{size}:force_original_aspect_ratio=decrease,"
                       f"pad={size}:{size}:(ow-iw)/2:(oh-ih)/2:color=white",
                "-frames:v", "1", "-q:v", "3",
                str(out), "-loglevel", "error",
            ]
        else:
            # 视频:取第一帧再缩放
            ffmpeg = _ensure_ffmpeg()
            cmd = [
                ffmpeg, "-y", "-i", str(source),
                "-vf", f"select=eq(n\\,0),"
                       f"scale={size}:{size}:force_original_aspect_ratio=decrease,"
                       f"pad={size}:{size}:(ow-iw)/2:(oh-ih)/2:color=black",
                "-frames:v", "1", "-q:v", "3",
                str(out), "-loglevel", "error",
            ]
        proc = _run(cmd, timeout=60)
        if proc.returncode == 0 and out.exists():
            return out
    except Exception:
        return None
    return None


def cleanup_dir(path: Path) -> None:
    """删除临时帧目录(忽略错误)。"""
    try:
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass

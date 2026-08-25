"""递归归集:把指定类型文件从子目录移动到根目录,带重名安全处理。"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional

from config import IMAGE_EXTS, VIDEO_EXTS, DEFAULT_MAX_RENAME_RETRY


@dataclass
class CollectResult:
    """单次归集结果。"""
    moved: list[tuple[str, str]]      # (原相对路径, 新相对路径)
    skipped: list[tuple[str, str]]    # (相对路径, 原因)
    failed: list[tuple[str, str]]     # (相对路径, 错误信息)


def collect_files(
    root: Path,
    target_set: set[str],
    target_dir: Optional[Path] = None,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
) -> CollectResult:
    """
    递归扫描 root 下所有文件,把扩展名在 target_set 中的文件移动到 target_dir
    (默认即 root)。返回 CollectResult。

    - target_dir: 移动目标文件夹,默认为 root 本身
    - progress_cb(done, total, current_name): 进度回调
    - is_cancelled(): 返回 True 则中断
    """
    if target_dir is None:
        target_dir = root
    target_dir = Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    # 1) 先收集所有符合条件的源文件(排除 target_dir 自身下文件)
    candidates: list[Path] = []
    for dirpath, _dirs, files in os.walk(root):
        # 跳过目标目录本身的文件(它们已经在目标位置)
        if Path(dirpath).resolve() == target_dir.resolve():
            continue
        for name in files:
            ext = Path(name).suffix.lower()
            if ext in target_set:
                candidates.append(Path(dirpath) / name)

    result = CollectResult(moved=[], skipped=[], failed=[])
    total = len(candidates)

    for i, src in enumerate(candidates, start=1):
        if is_cancelled and is_cancelled():
            break
        name = src.name
        if progress_cb:
            progress_cb(i, total, name)

        dst = target_dir / name
        # 如果源已经在目标位置(理论上前面已过滤),跳过
        if dst.resolve() == src.resolve():
            result.skipped.append((str(src.relative_to(root)), "已在目标位置"))
            continue

        # 重名安全:追加 _01 / _02 ...
        dst_final, suffix = _resolve_conflict(dst)
        try:
            shutil.move(str(src), str(dst_final))
            rel_old = str(src.relative_to(root))
            rel_new = str(dst_final.relative_to(root))
            result.moved.append((rel_old, rel_new))
        except PermissionError as e:
            result.failed.append((str(src.relative_to(root)), f"权限不足: {e}"))
        except OSError as e:
            result.failed.append((str(src.relative_to(root)), str(e)))
        except Exception as e:
            result.failed.append((str(src.relative_to(root)), repr(e)))

    return result


def collect_videos(root: Path, target_dir: Optional[Path] = None, **kwargs) -> CollectResult:
    return collect_files(root, VIDEO_EXTS, target_dir, **kwargs)


def collect_images(root: Path, target_dir: Optional[Path] = None, **kwargs) -> CollectResult:
    return collect_files(root, IMAGE_EXTS, target_dir, **kwargs)


def _resolve_conflict(dst: Path) -> tuple[Path, str]:
    """若 dst 已存在,追加 _01/_02 后缀,直至不冲突。"""
    if not dst.exists():
        return dst, ""
    stem, ext, parent = dst.stem, dst.suffix, dst.parent
    for i in range(1, DEFAULT_MAX_RENAME_RETRY + 1):
        candidate = parent / f"{stem}_{i:02d}{ext}"
        if not candidate.exists():
            return candidate, f"_{i:02d}"
    raise FileExistsError(f"无法为 {dst} 找到可用的新名称(超过最大重试次数)")


def scan_files(
    root: Path,
    want_video: bool,
    want_image: bool,
) -> list[Path]:
    """扫描 root(非递归 / 递归都可,这里递归以匹配归集后状态)下指定类型的文件。"""
    if not (want_video or want_image):
        return []
    exts: set[str] = set()
    if want_video:
        exts |= VIDEO_EXTS
    if want_image:
        exts |= IMAGE_EXTS
    out: list[Path] = []
    for dirpath, _d, files in os.walk(root):
        for name in files:
            if Path(name).suffix.lower() in exts:
                out.append(Path(dirpath) / name)
    out.sort()
    return out

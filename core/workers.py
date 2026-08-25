"""QThread Worker:归集 / AI 分析 / 应用重命名。所有重活都在子线程,UI 不卡。"""
from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QThread, pyqtSignal

from config import AppConfig, IMAGE_EXTS, VIDEO_EXTS
from core import file_collector, ollama_client, renamer, media_extractor
from core.renamer import RenameCandidate


# 上下文超限 "N > M tokens" 匹配
_CTX_TOKEN_RE = re.compile(r"(\d+)\s*>\s*(\d+)")


def _friendly_error(e: Exception) -> str:
    """把异常转成一行友好中文提示(UI 日志只显示这一行,不吐 Traceback)。"""
    msg = (str(e) or "").strip()
    low = msg.lower()
    if any(k in low for k in (
        "exceed_context_size", "context length", "context_window", "num_ctx"
    )):
        m = _CTX_TOKEN_RE.search(msg)
        if m:
            return (
                f"上下文超出限制 ({m.group(1)} > {m.group(2)} tokens)，"
                "请尝试减少抽帧数或调大上下文"
            )
        return "上下文超出限制 (exceed_context_size_error)，请尝试减少抽帧数或增大上下文(num_ctx)"
    # 其余错误仅保留第一行,杜绝 Traceback 撑爆控制台
    return msg.split("\n", 1)[0].strip() or type(e).__name__


# ──────────────────── 1) 归集 Worker ────────────────────
class CollectWorker(QThread):
    progress = pyqtSignal(int, int, str)   # done, total, current_name
    log = pyqtSignal(str)
    finished_ok = pyqtSignal(object)        # CollectResult

    def __init__(self, root: Path, mode: str, target_dir: Optional[Path] = None):
        super().__init__()
        self.root = Path(root)
        self.mode = mode            # "video" / "image"
        self.target_dir = Path(target_dir) if target_dir else None

        self._pause_evt = threading.Event()

    def request_pause(self):
        """请求暂停:完成当前单项后阻塞等待恢复。"""
        self._pause_evt.set()

    def request_resume(self):
        """恢复执行。"""
        self._pause_evt.clear()

    def _wait_if_paused(self):
        """若处于暂停态则循环等待(每 50ms 检查),期间可被中断取消。"""
        while self._pause_evt.is_set() and not self.isInterruptionRequested():
            self.msleep(50)

    def run(self):
        try:
            self.log.emit(f"开始递归归集{('视频' if self.mode=='video' else '图片')}...")
            if self.mode == "video":
                result = file_collector.collect_videos(
                    self.root, self.target_dir,
                    progress_cb=lambda d, t, n: self.progress.emit(d, t, n),
                    is_cancelled=self.isInterruptionRequested,
                )
            else:
                result = file_collector.collect_images(
                    self.root, self.target_dir,
                    progress_cb=lambda d, t, n: self.progress.emit(d, t, n),
                    is_cancelled=self.isInterruptionRequested,
                )
            self.log.emit(
                f"归集完成: 移动 {len(result.moved)} 个, "
                f"跳过 {len(result.skipped)} 个, 失败 {len(result.failed)} 个"
            )
            for rel, err in result.failed[:20]:
                self.log.emit(f"  ❌ {rel}: {err}")
            self.finished_ok.emit(result)
        except Exception as e:
            self.log.emit(f"归集异常: {e}\n{traceback.format_exc()}")


# ──────────────────── 2) AI 分析 Worker ────────────────────
class AnalyzeWorker(QThread):
    progress = pyqtSignal(int, int, str)       # done, total, current_name
    candidate_ready = pyqtSignal(object)       # 单个 RenameCandidate
    log = pyqtSignal(str)
    finished_ok = pyqtSignal(list)             # List[RenameCandidate]

    def __init__(
        self,
        files: list[Path],
        config: AppConfig,
        root: Path,
    ):
        super().__init__()
        self.files = [Path(f) for f in files]
        self.cfg = config
        self.root = Path(root)

        self._pause_evt = threading.Event()

    def request_pause(self):
        """请求暂停:完成当前单项后阻塞等待恢复。"""
        self._pause_evt.set()

    def request_resume(self):
        """恢复执行。"""
        self._pause_evt.clear()

    def _wait_if_paused(self):
        """若处于暂停态则循环等待(每 50ms 检查),期间可被中断取消。"""
        while self._pause_evt.is_set() and not self.isInterruptionRequested():
            self.msleep(50)

    def run(self):
        candidates: list[RenameCandidate] = []
        total = len(self.files)
        # 0) Ollama 连接预检
        try:
            if not ollama_client.check_connection(self.cfg.base_url):
                self.log.emit(f"⚠️ 无法连接 Ollama ({self.cfg.base_url}),请确认服务已启动")
                self.finished_ok.emit(candidates)
                return
        except Exception as e:
            self.log.emit(f"⚠️ Ollama 连接检查失败: {e}")
            self.finished_ok.emit(candidates)
            return

        for i, fp in enumerate(self.files, start=1):
            if self.isInterruptionRequested():
                self.log.emit("用户已取消分析")
                break
            self._wait_if_paused()
            if self.isInterruptionRequested():
                self.log.emit("用户已取消分析")
                break
            rel = self._rel(fp)
            self.progress.emit(i, total, fp.name)
            try:
                cand = self._analyze_one(fp)
                candidates.append(cand)
                self.candidate_ready.emit(cand)
                if cand.status == "ok":
                    self.log.emit(f"  ✓ {rel} → {cand.new_full_name}")
                else:
                    self.log.emit(f"  ⏭ {rel}: {cand.status} ({cand.error})")
            except Exception as e:
                # 只输出一行友好原因,严禁把 Traceback 堆栈塞进 UI 日志
                perr = _friendly_error(e)
                self.log.emit(f"  ❌ {rel} 失败: {perr}")
                candidates.append(RenameCandidate(
                    file_path=fp, rel_path=rel, ext=fp.suffix,
                    kind="unknown", suggested_name="", new_full_name="",
                    thumbnail=None, status="error",
                    error=perr,
                ))
                self.candidate_ready.emit(candidates[-1])

        self.finished_ok.emit(candidates)

    def _analyze_one(self, fp: Path) -> RenameCandidate:
        ext = fp.suffix.lower()
        rel = self._rel(fp)
        thumbnail: Optional[Path] = None
        images: list[Path] = []
        content_hint = ""
        kind = "image" if ext in IMAGE_EXTS else "video"

        if ext in IMAGE_EXTS:
            images = [fp]
            thumbnail = fp  # UI 端按需缩放
        elif ext in VIDEO_EXTS:
            try:
                frames, hint = media_extractor.extract_frames(
                    fp, num_frames=self.cfg.frames,
                )
            except media_extractor.FFmpegNotFoundError as e:
                raise RuntimeError(f"ffmpeg 未找到(请安装或使用内置 ffmpeg 便携版): {e}") from e
            except Exception as e:
                raise RuntimeError(f"ffmpeg 抽帧失败: {type(e).__name__}: {e}") from e
            images = frames
            content_hint = hint
            thumbnail = frames[0] if frames else None
        else:
            return RenameCandidate(
                file_path=fp, rel_path=rel, ext=ext, kind="unknown",
                suggested_name="", new_full_name="", thumbnail=None,
                status="skipped", error="不支持的类型",
            )

        try:
            suggested = renamer.generate_candidate_name(
                base_url=self.cfg.base_url,
                model=self.cfg.model,
                images=images,
                content_hint=content_hint,
                language=self.cfg.language,
                max_chars=self.cfg.chars,
                custom_prompt=self.cfg.custom_prompt,
                retry=1,
            )
        except ollama_client.OllamaError as e:
            # 明确标注:Ollama 连接超时 / 连接失败 / 返回错误 / JSON 解析异常
            raise RuntimeError(f"AI 生成文件名失败(Ollama): {e}") from e
        except Exception as e:
            raise RuntimeError(f"AI 生成文件名失败(未知异常): {type(e).__name__}: {e}") from e
        if not suggested:
            return RenameCandidate(
                file_path=fp, rel_path=rel, ext=ext, kind=kind,
                suggested_name="", new_full_name="", thumbnail=thumbnail,
                status="error", error="LLM 未返回有效文件名",
            )
        full = f"{suggested}{fp.suffix}"
        return RenameCandidate(
            file_path=fp, rel_path=rel, ext=fp.suffix, kind=kind,
            suggested_name=suggested, new_full_name=full,
            thumbnail=thumbnail, status="ok",
        )

    def _rel(self, p: Path) -> str:
        try:
            return str(Path(p).relative_to(self.root))
        except Exception:
            return str(p)


# ──────────────────── 3) 应用重命名 Worker ────────────────────
class RenameWorker(QThread):
    progress = pyqtSignal(int, int, str)
    log = pyqtSignal(str)
    finished_ok = pyqtSignal(list)        # List[(原路径, 新路径, 是否成功, 错误)]

    def __init__(self, tasks: list[tuple[Path, str]]):
        """
        tasks: [(file_path, new_stem), ...]
        """
        super().__init__()
        self.tasks = list(tasks)

        self._pause_evt = threading.Event()

    def request_pause(self):
        """请求暂停:完成当前单项后阻塞等待恢复。"""
        self._pause_evt.set()

    def request_resume(self):
        """恢复执行。"""
        self._pause_evt.clear()

    def _wait_if_paused(self):
        """若处于暂停态则循环等待(每 50ms 检查),期间可被中断取消。"""
        while self._pause_evt.is_set() and not self.isInterruptionRequested():
            self.msleep(50)

    def run(self):
        results: list[tuple[str, str, bool, str]] = []
        total = len(self.tasks)
        for i, (fp, stem) in enumerate(self.tasks, start=1):
            if self.isInterruptionRequested():
                self.log.emit("用户已取消重命名")
                break
            self._wait_if_paused()
            if self.isInterruptionRequested():
                self.log.emit("用户已取消重命名")
                break
            self.progress.emit(i, total, Path(fp).name)
            try:
                new_path = renamer.apply_rename(Path(fp), stem)
                results.append((str(fp), str(new_path), True, ""))
                self.log.emit(f"  ✓ {Path(fp).name} → {new_path.name}")
            except Exception as e:
                results.append((str(fp), "", False, str(e)))
                self.log.emit(f"  ❌ {Path(fp).name}: {e}")
        self.finished_ok.emit(results)

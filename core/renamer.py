"""重命名核心:Prompt 组装、文件名净化、应用重命名(带冲突兜底)。"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from config import ILLEGAL_FILENAME_CHARS, DEFAULT_MAX_RENAME_RETRY
from core import ollama_client


# ──────────────────── 文件名净化 ────────────────────
def sanitize_filename(name: str, max_chars: int = 25) -> str:
    """
    清洗 LLM 输出为合法文件名:
    - 去除换行 / 制表符 / 控制字符
    - 去除非法字符 \\/:*?"<>|
    - 去掉首尾空白和点(避免 Windows 末尾点问题)
    - 截断到 max_chars(按字符数,中文一个字算一个)
    """
    if not name:
        return ""
    # 去掉换行 / 引号包裹(很多 LLM 喜欢包引号或反引号)
    name = name.strip().strip("\"'`")
    # 去换行,只保留第一行
    name = name.splitlines()[0] if name else ""
    # 替换非法字符为下划线
    name = "".join(c if c not in ILLEGAL_FILENAME_CHARS else "_" for c in name)
    # 去控制字符
    name = re.sub(r"[\x00-\x1f\x7f]", "", name)
    # 末尾不能是 . 或空格(Windows 限制)
    name = name.rstrip(". ")
    # 折叠连续空白为单个空格
    name = re.sub(r"\s+", " ", name).strip()
    # 截断
    if len(name) > max_chars:
        name = name[:max_chars].rstrip(". ")
    return name


# ──────────────────── Prompt 组装 ────────────────────
def build_prompt(
    *,
    language: str = "中文",
    max_chars: int = 25,
    content_hint: str = "",
    custom_prompt: str = "",
) -> str:
    """
    组装给 LLM 的提示词。要求模型严格输出文件名,不带扩展名、不带任何解释。
    """
    lines = [
        "你是一个文件重命名助手。请根据提供的图像/视频帧,生成简洁准确的文件名。",
        "",
        f"输出语言:必须为【{language}】",
        f"文件名长度:最多 {max_chars} 个字符(中文字符按一个字符计)",
        "格式要求:",
        "1. 只输出文件名本身,不要输出任何前后缀说明、引号、Markdown、标点装饰",
        "2. 不要包含文件扩展名(如 .mp4 / .jpg)",
        "3. 不要包含换行,只输出一行",
        "4. 文件名中不能出现这些字符: \\ / : * ? \" < > |",
        "5. 抓住画面中的核心主体(如人物、场景、物体、动作),优先名词短语",
        "6. 如有数字编号(如第几集)可保留",
    ]
    if content_hint:
        lines.append("")
        lines.append(f"媒体信息: {content_hint}")
    if custom_prompt:
        lines.append("")
        lines.append(f"额外要求: {custom_prompt}")
    lines.append("")
    lines.append("请直接输出文件名:")
    return "\n".join(lines)


# ──────────────────── 调用 LLM 生成新文件名 ────────────────────
@dataclass
class RenameCandidate:
    file_path: Path
    rel_path: str
    ext: str
    kind: str               # "image" / "video"
    suggested_name: str     # 不带扩展名
    new_full_name: str      # 带扩展名
    thumbnail: Optional[Path]
    status: str             # "ok" / "skipped" / "error"
    error: str = ""


def generate_candidate_name(
    *,
    base_url: str,
    model: str,
    images: list[Path],
    content_hint: str = "",
    language: str = "中文",
    max_chars: int = 25,
    custom_prompt: str = "",
    retry: int = 1,
) -> str:
    """调用 Ollama 多模态模型生成文件名(已净化),失败抛 OllamaError。"""
    prompt = build_prompt(
        language=language,
        max_chars=max_chars,
        content_hint=content_hint,
        custom_prompt=custom_prompt,
    )
    raw = ollama_client.generate(
        base_url=base_url,
        model=model,
        prompt=prompt,
        images=images,
        retry=retry,
    )
    return sanitize_filename(raw, max_chars=max_chars)


# ──────────────────── 应用重命名 ────────────────────
def apply_rename(src: Path, new_stem: str, max_retry: int = DEFAULT_MAX_RENAME_RETRY) -> Path:
    """
    把 src 重命名为 new_stem + 原扩展名。若目标已存在,追加 _01/_02 后缀。
    返回最终的新路径。
    """
    src = Path(src)
    if not src.exists():
        raise FileNotFoundError(src)
    new_stem = sanitize_filename(new_stem, max_chars=25)
    if not new_stem:
        raise ValueError("新文件名为空")
    ext = src.suffix
    parent = src.parent
    dst = parent / f"{new_stem}{ext}"
    if dst.resolve() == src.resolve():
        return src
    # 冲突兜底
    if dst.exists():
        for i in range(1, max_retry + 1):
            cand = parent / f"{new_stem}_{i:02d}{ext}"
            if not cand.exists():
                dst = cand
                break
        else:
            raise FileExistsError(f"无法为 {src} 找到可用的新名称")
    # 跨盘符 / 同盘符都安全
    try:
        src.rename(dst)
    except OSError:
        # 跨盘符时降级使用 shutil.move
        shutil.move(str(src), str(dst))
    return dst

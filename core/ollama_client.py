"""Ollama 通信模块:列表模型、连接检测、多模态生成。"""
from __future__ import annotations

import base64
import re
import time
from pathlib import Path
from typing import Optional

import requests

from core.media_extractor import MAX_IMAGE_SIDE, downscale_image_if_needed


class OllamaError(RuntimeError):
    """Ollama 调用异常。"""


# 匹配 "N > M tokens" 形式的上下文超出信息(如 "5623 > 4096")
_CTX_TOKEN_RE = re.compile(r"(\d+)\s*>\s*(\d+)")


def _is_context_overflow(raw: str) -> bool:
    """判断 Ollama 返回的错误是否属于上下文窗口不足(exceed_context_size_error)。"""
    low = (raw or "").lower()
    return any(
        k in low
        for k in ("exceed_context_size", "context length", "context_window", "num_ctx")
    )


def list_models(base_url: str, timeout: float = 10.0) -> list[str]:
    """获取本地 Ollama 已安装的模型名列表。"""
    url = base_url.rstrip("/") + "/api/tags"
    try:
        resp = requests.get(url, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        models = [m.get("name") or m.get("model") for m in data.get("models", [])]
        return [m for m in models if m]
    except requests.RequestException as e:
        raise OllamaError(f"无法连接 Ollama({url}): {e}") from e
    except Exception as e:
        raise OllamaError(f"解析模型列表失败: {e}") from e


def check_connection(base_url: str, timeout: float = 5.0) -> bool:
    """快速检测 Ollama 是否在线。"""
    url = base_url.rstrip("/") + "/api/tags"
    try:
        resp = requests.get(url, timeout=timeout)
        return resp.status_code == 200
    except Exception:
        return False


def _friendly_ctx_message(raw: str) -> str:
    """把超上下文错误转成一行友好中文提示(带 token 数据)。"""
    m = _CTX_TOKEN_RE.search(raw or "")
    if m:
        return (
            f"上下文超出限制 ({m.group(1)} > {m.group(2)} tokens)，"
            "请尝试减少抽帧数或调大上下文"
        )
    return "上下文超出限制 (exceed_context_size_error)，请尝试减少抽帧数或增大上下文(num_ctx)"


def _read_images_b64(images: list[Path]) -> list[str]:
    """
    将图片转 base64 字符串列表。
    - 输入图片等比例限制到 MAX_IMAGE_SIDE(1024px) 内,大幅降低多模态 token 消耗
    - 严格校验:文件必须存在、体积 > 0
    - 去除解码串中的换行符(部分平台 base64 会带 \\n),避免非法 Base64 触发 Ollama 400
    """
    out: list[str] = []
    for p in images:
        p = Path(p)
        if not p.exists() or p.stat().st_size <= 0:
            continue
        try:
            img = downscale_image_if_needed(p, MAX_IMAGE_SIDE)
        except Exception:
            img = p  # 缩图失败则退回原图
        b64 = base64.b64encode(img.read_bytes()).decode("ascii")
        b64 = b64.replace("\n", "").replace("\r", "")  # 去换行
        if b64:
            out.append(b64)
    return out


def generate(
    base_url: str,
    model: str,
    prompt: str,
    images: Optional[list[Path]] = None,
    timeout: float = 300.0,
    retry: int = 1,
) -> str:
    """
    调用 Ollama /api/generate,返回模型生成的文本。
    - images: 图片路径列表,会被转 base64 一并送入(多模态)
    - retry: 失败重试次数
    """
    url = base_url.rstrip("/") + "/api/generate"
    # 先读取(缩图后)图片,再据此动态分配上下文窗口;图片帧多时给更大 num_ctx
    b64_images: list[str] = []
    if images:
        b64_images = _read_images_b64(images)
    # 默认 8192;视觉帧较多(≥5 张)时上调到 16384,防止 exceed_context_size_error
    num_ctx = 16384 if len(b64_images) >= 5 else 8192
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.3, "top_p": 0.8, "num_ctx": num_ctx},
    }
    # 容错:无有效图片数据时,严禁以空列表 images 提交(可触发 HTTP 400)
    if b64_images:
        payload["images"] = b64_images

    last_err: Optional[Exception] = None
    for attempt in range(retry + 1):
        try:
            resp = requests.post(url, json=payload, timeout=timeout)
            resp.raise_for_status()
        except requests.exceptions.Timeout as e:
            # 连接/读取超时:重试(网络类错误)
            last_err = e
            time.sleep(0.6 * (attempt + 1))
            continue
        except requests.exceptions.ConnectionError as e:
            # 无法连接(Ollama 未启动 / 地址错)
            last_err = e
            time.sleep(0.6 * (attempt + 1))
            continue
        except requests.exceptions.HTTPError as e:
            # HTTP 状态错误(Ollama 返回非 2xx)
            last_err = e
            time.sleep(0.6 * (attempt + 1))
            continue
        except requests.RequestException as e:
            last_err = e
            time.sleep(0.6 * (attempt + 1))
            continue

        # 解析响应 JSON
        try:
            data = resp.json()
        except Exception as e:
            raise OllamaError(f"解析 Ollama 返回的 JSON 异常: {e}") from e
        if "error" in data:
            raw = str(data["error"])
            if _is_context_overflow(raw):
                raise OllamaError(_friendly_ctx_message(raw))
            raise OllamaError(f"Ollama 返回错误: {raw}")
        return (data.get("response") or "").strip()

    # 网络类错误统一归类成可读文案
    if isinstance(last_err, requests.exceptions.Timeout):
        detail = f"Ollama 连接超时({url}, {timeout}s)"
    elif isinstance(last_err, requests.exceptions.ConnectionError):
        detail = f"无法连接 Ollama({url}),请确认服务已启动且地址正确"
    elif isinstance(last_err, requests.exceptions.HTTPError):
        # 把 Ollama 返回的完整响应体打出来,避免只看到 400 而不知具体提示
        status = last_err.response.status_code if last_err.response is not None else "?"
        body = ""
        if last_err.response is not None:
            body = (last_err.response.text or "").strip()
            if len(body) > 1500:
                body = body[:1500] + "..."
        if _is_context_overflow(body):
            raise OllamaError(_friendly_ctx_message(body)) from last_err
        detail = f"Ollama 返回 HTTP {status}"
        if body:
            detail += f": {body}"
    else:
        detail = f"Ollama 调用失败: {last_err}"
    raise OllamaError(detail) from last_err


def select_preferred_model(available: list[str], preferred: list[str]) -> Optional[str]:
    """按偏好顺序挑选可用模型(参考 ai-renamer)。"""
    lower = [m.lower() for m in available]
    for pref in preferred:
        for orig, low in zip(available, lower):
            if pref in low:
                return orig
    return available[0] if available else None

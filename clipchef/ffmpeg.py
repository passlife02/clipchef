"""FFmpeg / ffprobe 定位、执行与解析。

改编自 kajisho5/ffmpeg-skill (MIT) 的 probe-first 流程：
先量一遍素材，再决定怎么剪，剪完再量一遍成品。
"""
from __future__ import annotations

import json
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

TIMEOUT_DEFAULT = 1800


class ClipChefError(RuntimeError):
    """消息已经是给用户看的中文说明。"""


def find_binary(name: str) -> str | None:
    """在 PATH 里找 ffmpeg / ffprobe。"""
    return shutil.which(name)


def require_binary(name: str) -> str:
    path = find_binary(name)
    if not path:
        raise ClipChefError(
            f"找不到 {name}。请先安装 FFmpeg（Windows: winget install Gyan.FFmpeg），"
            f"然后重新打开终端。"
        )
    return path


def run(cmd: list[str], timeout: int | float = TIMEOUT_DEFAULT) -> subprocess.CompletedProcess:
    """执行命令，失败时抛出带 stderr 尾部的 ClipChefError。"""
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        raise ClipChefError(f"命令超时（{timeout} 秒），已中止：{cmd[0]}") from None
    except FileNotFoundError:
        raise ClipChefError(f"找不到可执行文件：{cmd[0]}") from None
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or "").strip().splitlines()[-12:])
        raise ClipChefError(f"FFmpeg 执行失败（退出码 {proc.returncode}）。\n{tail}")
    return proc


def _fraction_to_float(text: str | None) -> float | None:
    if not text or text in ("0/0", "N/A"):
        return None
    try:
        value = float(Fraction(text))
    except (ValueError, ZeroDivisionError):
        return None
    if value <= 0 or value > 1000:
        return None
    return round(value, 3)


def probe(path: str | Path) -> dict:
    """用 ffprobe 读取素材，返回结构化信息。"""
    p = Path(path)
    if not p.is_file():
        raise ClipChefError(f"文件不存在：{p}")
    ffprobe = require_binary("ffprobe")
    proc = run(
        [
            ffprobe,
            "-v", "error",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            str(p),
        ],
        timeout=120,
    )
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise ClipChefError(f"ffprobe 返回了无法解析的内容：{p}") from None

    fmt = data.get("format") or {}
    streams = data.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)

    info: dict = {
        "file": str(p),
        "name": p.name,
        "size_bytes": int(fmt.get("size") or p.stat().st_size),
        "format": fmt.get("format_long_name") or fmt.get("format_name") or "",
        "duration": float(fmt.get("duration") or 0.0) or None,
        "bit_rate": int(fmt.get("bit_rate")) if fmt.get("bit_rate") else None,
        "video": None,
        "audio": None,
    }

    if v is not None:
        width = int(v.get("width") or 0)
        height = int(v.get("height") or 0)
        rotation = 0
        for sd in v.get("side_data_list") or []:
            if "rotation" in sd:
                try:
                    rotation = int(float(sd["rotation"]))
                except (TypeError, ValueError):
                    pass
        if not rotation:
            try:
                rotation = int(float((v.get("tags") or {}).get("rotate", 0)))
            except (TypeError, ValueError):
                rotation = 0
        rotation = abs(rotation) % 360
        disp_w, disp_h = (height, width) if rotation in (90, 270) else (width, height)
        fps = _fraction_to_float(v.get("avg_frame_rate")) or _fraction_to_float(v.get("r_frame_rate"))
        info["video"] = {
            "codec": v.get("codec_name") or "?",
            "profile": v.get("profile") or "",
            "width": width,
            "height": height,
            "display_width": disp_w,
            "display_height": disp_h,
            "fps": fps,
            "pix_fmt": v.get("pix_fmt") or "",
            "bit_rate": int(v["bit_rate"]) if v.get("bit_rate") else None,
            "rotation": rotation,
        }
        if info["duration"] is None:
            try:
                info["duration"] = float(v.get("duration"))
            except (TypeError, ValueError):
                pass

    if a is not None:
        info["audio"] = {
            "codec": a.get("codec_name") or "?",
            "channels": int(a.get("channels") or 0),
            "sample_rate": int(a.get("sample_rate") or 0),
            "channel_layout": a.get("channel_layout") or "",
            "bit_rate": int(a["bit_rate"]) if a.get("bit_rate") else None,
        }
        if info["duration"] is None:
            try:
                info["duration"] = float(a.get("duration"))
            except (TypeError, ValueError):
                pass

    return info


def parse_time(text: str | float | None) -> float | None:
    """把 '83'、'1:23'、'00:01:23.5' 解析为秒。"""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return max(0.0, float(text))
    raw = str(text).strip()
    if not raw:
        return None
    try:
        if ":" not in raw:
            return max(0.0, float(raw))
        if any(not seg.strip() for seg in raw.split(":")):
            raise ValueError
        parts = [float(x) for x in raw.split(":")]
    except ValueError:
        raise ClipChefError(f"看不懂的时间格式：{text}（试试 90、1:30 或 00:01:30）") from None
    if len(parts) > 3:
        raise ClipChefError(f"看不懂的时间格式：{text}")
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + part
    return max(0.0, seconds)

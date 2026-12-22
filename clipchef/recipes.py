"""剪个小厨的配方：每个函数先量素材，再拼出一条 FFmpeg 命令。"""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .ffmpeg import ClipChefError, find_binary, probe, run

FFMPEG_BASE = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin"]


@dataclass
class Plan:
    recipe: str
    title: str
    inputs: list[Path]
    output: Path
    cmd: list[str]
    notes: list[str] = field(default_factory=list)
    aux: dict = field(default_factory=dict)


# ---------------------------------------------------------------- helpers

def _ffmpeg() -> str:
    path = find_binary("ffmpeg")
    if not path:
        raise ClipChefError("找不到 ffmpeg。请先安装 FFmpeg（Windows: winget install Gyan.FFmpeg）。")
    return path


def _base() -> list[str]:
    return [_ffmpeg(), *FFMPEG_BASE[1:]]


def _even(n: int) -> int:
    return max(2, int(n) - int(n) % 2)


def _need_video(info: dict, recipe: str) -> None:
    if info.get("video") is None:
        raise ClipChefError(f"「{recipe}」需要视频画面，但 {info['name']} 里没有视频流。纯音频请用 audio 命令。")


def _need_audio(info: dict, recipe: str) -> None:
    if info.get("audio") is None:
        raise ClipChefError(f"「{recipe}」需要音轨，但 {info['name']} 里没有音频流。")


def _require_file(p: str | Path) -> Path:
    path = Path(p)
    if not path.is_file():
        raise ClipChefError(f"输入文件不存在：{path}")
    return path


def _default_out(src: Path, tag: str, suffix: str) -> Path:
    return src.with_name(f"{src.stem}_{tag}{suffix}")


def _pick_out(src: Path, out: str | Path | None, tag: str, suffix: str) -> Path:
    if out is None:
        return _default_out(src, tag, suffix)
    return Path(out)


# ---------------------------------------------------------------- recipes

def build_vertical(
    src: str | Path,
    out: str | Path | None = None,
    mode: str = "crop",
    width: int = 1080,
    height: int = 1920,
    crf: int = 20,
    preset: str = "medium",
) -> Plan:
    """竖屏 9:16：crop 裁切 / blur 模糊背景 / pad 黑边。"""
    s = _require_file(src)
    info = probe(s)
    _need_video(info, "竖屏")
    if mode not in ("crop", "blur", "pad"):
        raise ClipChefError("--mode 只能是 crop、blur 或 pad。")
    w, h = _even(width), _even(height)
    target = _pick_out(s, out, f"竖屏_{w}x{h}", ".mp4")
    common_tail = [
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart",
    ]
    cmd = _base() + ["-i", str(s)]
    if mode == "crop":
        vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
        cmd += ["-vf", vf]
    elif mode == "pad":
        vf = (
            f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"
        )
        cmd += ["-vf", vf]
    else:  # blur
        fc = (
            f"[0:v]split=2[bgs][fgs];"
            f"[bgs]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
            f"boxblur=40:2,eq=brightness=-0.08[bg];"
            f"[fgs]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[v]"
        )
        cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "0:a?"]
    cmd += common_tail + [str(target)]
    return Plan("vertical", f"竖屏 {w}×{h}（{mode}）", [s], target, cmd)


def build_compress(
    src: str | Path,
    out: str | Path | None = None,
    crf: int = 26,
    preset: str = "medium",
    max_width: int | None = None,
    audio_bitrate: str = "128k",
) -> Plan:
    """压缩体积：crf 越大越小（18~30 常用），可限制最大宽度。"""
    s = _require_file(src)
    info = probe(s)
    _need_video(info, "压缩")
    if not (0 <= crf <= 51):
        raise ClipChefError("--crf 需在 0~51 之间（常用 18~30）。")
    target = _pick_out(s, out, "压缩", ".mp4")
    cmd = _base() + ["-i", str(s)]
    if max_width:
        if max_width < 64:
            raise ClipChefError("--max-width 至少 64。")
        cmd += ["-vf", f"scale=min({int(max_width)}\\,iw):-2"]
    cmd += [
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", audio_bitrate,
        "-movflags", "+faststart", str(target),
    ]
    return Plan("compress", f"压缩（crf {crf}，preset {preset}）", [s], target, cmd)


def build_gif(
    src: str | Path,
    out: str | Path | None = None,
    start: float = 0.0,
    duration: float | None = None,
    fps: int = 12,
    width: int = 480,
    loop: int = 0,
) -> Plan:
    """视频转 GIF：两遍调色板，画质比默认好一大截。"""
    s = _require_file(src)
    info = probe(s)
    _need_video(info, "GIF")
    if fps < 1 or fps > 50:
        raise ClipChefError("--fps 需在 1~50 之间。")
    if width < 32:
        raise ClipChefError("--width 至少 32。")
    target = _pick_out(s, out, "动图", ".gif")
    cmd = _base()
    if start and start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    if duration is not None:
        if duration <= 0:
            raise ClipChefError("--duration 必须大于 0。")
        cmd += ["-t", f"{duration:.3f}"]
    cmd += ["-i", str(s)]
    fc = (
        f"fps={fps},scale=min({int(width)}\\,iw):-1:flags=lanczos,split[s0][s1];"
        f"[s0]palettegen=max_colors=256:stats_mode=diff[p];"
        f"[s1][p]paletteuse=dither=sierra2_4a:diff_mode=rectangle"
    )
    cmd += ["-filter_complex", fc, "-loop", str(int(loop)), str(target)]
    return Plan("gif", f"GIF（{fps} fps，宽 {width}）", [s], target, cmd)


_AUDIO_CODECS: dict[str, tuple[list[str], str]] = {
    "mp3": (["-c:a", "libmp3lame", "-q:a", "2"], ".mp3"),
    "m4a": (["-c:a", "aac", "-b:a", "192k"], ".m4a"),
    "aac": (["-c:a", "aac", "-b:a", "192k"], ".aac"),
    "wav": (["-c:a", "pcm_s16le"], ".wav"),
    "flac": (["-c:a", "flac"], ".flac"),
    "ogg": (["-c:a", "libvorbis", "-q:a", "5"], ".ogg"),
}


def build_audio(src: str | Path, out: str | Path | None = None, fmt: str = "mp3") -> Plan:
    """提取音轨并转成常用格式。"""
    s = _require_file(src)
    info = probe(s)
    _need_audio(info, "提取音频")
    fmt = fmt.lower()
    if fmt not in _AUDIO_CODECS:
        raise ClipChefError(f"不支持的音频格式：{fmt}（可选：{'、'.join(_AUDIO_CODECS)}）")
    codec_args, suffix = _AUDIO_CODECS[fmt]
    target = _pick_out(s, out, "音频", suffix)
    cmd = _base() + ["-i", str(s), "-vn"] + codec_args + [str(target)]
    return Plan("audio", f"提取音频（{fmt}）", [s], target, cmd)


def build_trim(
    src: str | Path,
    out: str | Path | None = None,
    start: float = 0.0,
    end: float | None = None,
    copy: bool = False,
) -> Plan:
    """裁剪时间段。默认重编码保证精确；--copy 秒切但可能卡在关键帧上。"""
    s = _require_file(src)
    info = probe(s)
    are_video = info.get("video") is not None
    if not are_video and info.get("audio") is None:
        raise ClipChefError(f"{info['name']} 里没有可裁剪的音视频流。")
    start = max(0.0, float(start or 0.0))
    if end is not None and end <= start:
        raise ClipChefError("结束时间必须大于开始时间。")
    suffix = "." + info["name"].rsplit(".", 1)[-1] if "." in info["name"] else ".mp4"
    target = _pick_out(s, out, "裁剪", suffix)
    cmd = _base()
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(s)]
    if end is not None:
        cmd += ["-t", f"{end - start:.3f}"]
    if copy:
        cmd += ["-c", "copy", "-avoid_negative_ts", "make_zero"]
    elif are_video:
        cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "20",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k"]
    else:
        cmd += ["-c:a", "aac", "-b:a", "192k"]
    cmd += [str(target)]
    title_end = f"{end:.2f}s" if end is not None else "结尾"
    return Plan("trim", f"裁剪 {start:.2f}s → {title_end}", [s], target, cmd)


def build_cover(src: str | Path, out: str | Path | None = None, at: float = 0.0, fmt: str = "jpg") -> Plan:
    """在指定时刻抽一帧当封面。"""
    s = _require_file(src)
    info = probe(s)
    _need_video(info, "封面")
    fmt = fmt.lower().lstrip(".")
    if fmt not in ("jpg", "jpeg", "png", "webp"):
        raise ClipChefError("--format 只能是 jpg、png 或 webp。")
    dur = info.get("duration") or 0
    if dur and at > dur:
        raise ClipChefError(f"--at {at:.2f}s 超过了视频时长 {dur:.2f}s。")
    suffix = ".jpg" if fmt == "jpeg" else f".{fmt}"
    target = _pick_out(s, out, "封面", suffix)
    cmd = _base() + ["-ss", f"{at:.3f}", "-i", str(s), "-frames:v", "1", "-update", "1"]
    if fmt in ("jpg", "jpeg"):
        cmd += ["-q:v", "2"]
    cmd += [str(target)]
    return Plan("cover", f"封面（第 {at:.2f}s）", [s], target, cmd)


def _atempo_chain(factor: float) -> str:
    parts: list[str] = []
    remaining = factor
    while remaining > 2.0:
        parts.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5:
        parts.append("atempo=0.5")
        remaining /= 0.5
    parts.append(f"atempo={remaining:.6f}")
    return ",".join(parts)


def build_speed(src: str | Path, out: str | Path | None = None, factor: float = 2.0) -> Plan:
    """变速：画面 setpts + 声音 atempo 同步变化。"""
    s = _require_file(src)
    info = probe(s)
    _need_video(info, "变速")
    if not (0.25 <= factor <= 4.0):
        raise ClipChefError("--factor 需在 0.25~4 之间（0.5=慢放一倍，2=快进一倍）。")
    target = _pick_out(s, out, f"变速_{factor:g}x", ".mp4")
    has_audio = info.get("audio") is not None
    cmd = _base() + ["-i", str(s)]
    if has_audio:
        fc = f"[0:v]setpts=PTS/{factor}[v];[0:a]{_atempo_chain(factor)}[a]"
        cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "[a]"]
    else:
        cmd += ["-vf", f"setpts=PTS/{factor}"]
    cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p"]
    if has_audio:
        cmd += ["-c:a", "aac", "-b:a", "160k"]
    cmd += ["-movflags", "+faststart", str(target)]
    return Plan("speed", f"变速 {factor:g}×", [s], target, cmd)


def build_mute(src: str | Path, out: str | Path | None = None) -> Plan:
    """去掉音轨，画面原样拷贝。"""
    s = _require_file(src)
    info = probe(s)
    _need_video(info, "静音")
    _need_audio(info, "静音")
    suffix = "." + s.name.rsplit(".", 1)[-1] if "." in s.name else ".mp4"
    target = _pick_out(s, out, "静音", suffix)
    cmd = _base() + ["-i", str(s), "-c:v", "copy", "-an", str(target)]
    return Plan("mute", "静音（画面直接拷贝）", [s], target, cmd)


# ---------------------------------------------------------------- watermark

_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

_POS_EXPR = {
    "br": ("w-tw-24", "h-th-24"),
    "bl": ("24", "h-th-24"),
    "tr": ("w-tw-24", "24"),
    "tl": ("24", "24"),
}

_OVERLAY_POS = {
    "br": ("W-w-24", "H-h-24"),
    "bl": ("24", "H-h-24"),
    "tr": ("W-w-24", "24"),
    "tl": ("24", "24"),
}


def find_cjk_font() -> str | None:
    """找一个能显示中文的字体文件；找不到就让 FFmpeg 用 system 字体。"""
    env = os.environ.get("CLIPCHEF_FONT")
    if env and Path(env).is_file():
        return env
    for candidate in _FONT_CANDIDATES:
        if Path(candidate).is_file():
            return candidate
    return None


def _escape_filter_path(p: str) -> str:
    return p.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def build_watermark(
    src: str | Path,
    out: str | Path | None = None,
    *,
    text: str | None = None,
    image: str | Path | None = None,
    position: str = "br",
    fontsize: int = 36,
    font: str | None = None,
    opacity: float = 0.85,
) -> Plan:
    """加水印：文字（自动找中文字体）或图片（PNG logo）。"""
    s = _require_file(src)
    info = probe(s)
    _need_video(info, "水印")
    if bool(text) == bool(image):
        raise ClipChefError("文字水印和图片水印二选一：给 --text \"...\" 或 --logo 路径。")
    if position not in _POS_EXPR:
        raise ClipChefError("--position 只能是 br、bl、tr、tl。")
    if not (1 <= fontsize <= 400):
        raise ClipChefError("--fontsize 需在 1~400 之间。")
    opacity = min(1.0, max(0.0, float(opacity)))
    target = _pick_out(s, out, "水印", ".mp4")

    if image:
        logo = _require_file(image)
        x, y = _OVERLAY_POS[position]
        fc = f"[0:v][1:v]overlay={x}:{y}[v]"
        cmd = (
            _base() + ["-i", str(s), "-i", str(logo), "-filter_complex", fc,
                       "-map", "[v]", "-map", "0:a?",
                       "-c:v", "libx264", "-preset", "fast", "-crf", "20",
                       "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                       "-movflags", "+faststart", str(target)]
        )
        return Plan("watermark", f"图片水印（{position}）", [s, logo], target, cmd)

    assert text is not None
    font_path = font or find_cjk_font()
    x, y = _POS_EXPR[position]
    parts = []
    if font_path:
        parts.append(f"fontfile='{_escape_filter_path(font_path)}'")
    parts += [
        "textfile='{WM_TEXTFILE}'",
        "expansion=none",
        f"fontsize={int(fontsize)}",
        f"fontcolor=white@{opacity:.2f}",
        f"x={x}",
        f"y={y}",
        "box=1", "boxcolor=black@0.38", "boxborderw=12",
    ]
    vf = "drawtext=" + ":".join(parts)
    cmd = (
        _base() + ["-i", str(s), "-vf", vf,
                   "-c:v", "libx264", "-preset", "fast", "-crf", "20",
                   "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                   "-movflags", "+faststart", str(target)]
    )
    return Plan("watermark", f"文字水印「{text}」（{position}）", [s], target, cmd, aux={"wm_text": text})


# ---------------------------------------------------------------- join

def build_join(
    sources: list[str | Path],
    out: str | Path | None = None,
    crf: int = 20,
    preset: str = "medium",
) -> Plan:
    """把多条素材首尾拼成一条。统一到第一条的分辨率，自动统一帧率与音频规格。"""
    if len(sources) < 2:
        raise ClipChefError("拼接至少需要两条素材。")
    paths = [_require_file(p) for p in sources]
    infos = [probe(p) for p in paths]
    for info in infos:
        _need_video(info, "拼接")
    first = infos[0]
    w = _even(first["video"]["display_width"])
    h = _even(first["video"]["display_height"])
    fps = first["video"].get("fps") or 30
    audio_flags = [i.get("audio") is not None for i in infos]
    if any(audio_flags) and not all(audio_flags):
        raise ClipChefError("拼接的素材有的有音轨、有的没有；先用 mute 或 audio 统一一下。")
    with_audio = all(audio_flags)

    parts: list[str] = []
    labels: list[str] = []
    for i in range(len(paths)):
        vf = (
            f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p[v{i}]"
        )
        parts.append(vf)
        if with_audio:
            parts.append(
                f"[{i}:a]aresample=48000:async=1,"
                f"aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS[a{i}]"
            )
            labels.append(f"[v{i}][a{i}]")
        else:
            labels.append(f"[v{i}]")
    tail = "".join(labels) + f"concat=n={len(paths)}:v=1:a={1 if with_audio else 0}"
    tail += "[v][a]" if with_audio else "[v]"
    fc = ";".join(parts) + ";" + tail

    target = _pick_out(paths[0], out, "拼接", ".mp4")
    cmd = _base()
    for p in paths:
        cmd += ["-i", str(p)]
    cmd += ["-filter_complex", fc, "-map", "[v]"]
    if with_audio:
        cmd += ["-map", "[a]"]
    cmd += ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p"]
    if with_audio:
        cmd += ["-c:a", "aac", "-b:a", "160k"]
    cmd += ["-movflags", "+faststart", str(target)]
    return Plan("join", f"拼接 {len(paths)} 条素材", paths, target, cmd)


# ---------------------------------------------------------------- execute

def execute(
    plan: Plan,
    *,
    dry_run: bool = False,
    overwrite: bool = False,
    timeout: float = 1800,
) -> dict:
    out = plan.output
    in_resolved = {p.resolve() for p in plan.inputs}
    if out.exists() and out.resolve() in in_resolved:
        raise ClipChefError(f"输出不能覆盖输入文件：{out}。换一个 -o 路径。")

    if out.exists() and not overwrite and not dry_run:
        stem, suffix = out.stem, out.suffix
        i = 2
        while True:
            cand = out.with_name(f"{stem}_{i}{suffix}")
            if not cand.exists():
                out = cand
                break
            i += 1

    cmd = list(plan.cmd)
    cmd[-1] = str(out)
    text_file: Path | None = None
    if plan.aux.get("wm_text") is not None:
        if not dry_run:
            fd, tmp_name = tempfile.mkstemp(prefix="clipchef_text_", suffix=".txt")
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
                fh.write(plan.aux["wm_text"])
            text_file = Path(tmp_name)
            escaped_tmp = _escape_filter_path(str(text_file))
            cmd = [a.replace("{WM_TEXTFILE}", escaped_tmp) for a in cmd]
        else:
            cmd = [a.replace("{WM_TEXTFILE}", "clipchef_text_xxxx.txt") for a in cmd]
    shown = " ".join(_quote(a) for a in cmd)
    result = {
        "recipe": plan.recipe,
        "title": plan.title,
        "ok": True,
        "dry_run": dry_run,
        "output": str(out),
        "command": shown,
    }
    if dry_run:
        return result

    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        run(cmd, timeout=timeout)
    finally:
        if text_file is not None:
            try:
                text_file.unlink()
            except OSError:
                pass

    if not out.is_file() or out.stat().st_size == 0:
        raise ClipChefError(f"FFmpeg 结束了，但没有生成有效文件：{out}")
    result["exists"] = True
    try:
        info = probe(out)
    except ClipChefError:
        info = None
    if info:
        result["output_info"] = {
            "size_bytes": info["size_bytes"],
            "duration": info["duration"],
            "video": info["video"],
            "audio": info["audio"],
        }
        if info.get("video"):
            result["width"] = info["video"]["display_width"]
            result["height"] = info["video"]["display_height"]
    result["size_bytes"] = out.stat().st_size
    return result


def _quote(arg: str) -> str:
    if not arg or any(c in arg for c in ' \t\n"'):
        return '"' + arg.replace('"', '\\"') + '"'
    return arg

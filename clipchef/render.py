"""中文卡片渲染：体检卡、结果卡。"""
from __future__ import annotations

from pathlib import Path


def human_size(n: int | float | None) -> str:
    if not n:
        return "0 B"
    value = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def fmt_duration(seconds: float | None) -> str:
    if seconds is None:
        return "未知"
    seconds = max(0.0, float(seconds))
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    if h:
        return f"{h:02d}:{m:02d}:{s:04.1f}"
    return f"{m:02d}:{s:04.1f}"


def fmt_bitrate(bps: int | None) -> str:
    if not bps:
        return "未知"
    if bps >= 1_000_000:
        return f"{bps / 1_000_000:.2f} Mbps"
    return f"{bps / 1000:.0f} kbps"


def inspect_card(info: dict) -> str:
    lines = ["─" * 44, " 视频体检", "─" * 44]
    lines.append(f" 文件   {info.get('name', '')}")
    lines.append(f" 大小   {human_size(info.get('size_bytes'))}")
    lines.append(f" 时长   {fmt_duration(info.get('duration'))}")
    lines.append(f" 格式   {info.get('format') or '未知'}")
    v = info.get("video")
    if v:
        line = (
            f" 画面   {v['display_width']}×{v['display_height']} · "
            f"{v.get('fps') or '?'} fps · {v['codec']} · {v.get('pix_fmt') or '?'}"
        )
        if v.get("rotation"):
            line += f"（旋转 {v['rotation']}°）"
        lines.append(line)
    else:
        lines.append(" 画面   无视频流")
    a = info.get("audio")
    if a:
        lines.append(
            f" 音频   {a['codec']} · {a['channels']} 声道 · {a['sample_rate']} Hz"
        )
    else:
        lines.append(" 音频   无音轨")
    lines.append(f" 码率   {fmt_bitrate(info.get('bit_rate'))}")
    lines.append("─" * 44)
    return "\n".join(lines)


def outcome_card(result: dict) -> str:
    mark = "（演练，未写文件）" if result.get("dry_run") else "完成"
    oi = result.get("output_info") or {}
    lines = ["─" * 44, f" ✔ {result.get('title', result.get('recipe'))} · {mark}", "─" * 44]
    lines.append(f" 输出   {Path(result['output']).name}")
    if result.get("dry_run"):
        lines.append(f" 命令   {result.get('command', '')}")
    else:
        lines.append(f" 大小   {human_size(result.get('size_bytes'))}")
        lines.append(f" 时长   {fmt_duration(oi.get('duration'))}")
        v = oi.get("video")
        if v:
            lines.append(
                f" 画面   {v['display_width']}×{v['display_height']} · {v.get('fps') or '?'} fps · {v['codec']}"
            )
        if oi.get("audio"):
            a = oi["audio"]
            lines.append(f" 音频   {a['codec']} · {a['channels']} 声道")
    lines.append("─" * 44)
    return "\n".join(lines)


def help_card() -> str:
    return """\
剪个小厨 clipchef · 本地短视频工具箱（零第三方依赖）

  体检   inspect   <文件>                          看看素材的参数
  竖屏   vertical  <文件> [--mode crop|blur|pad]    一键 1080×1920
  压缩   compress  <文件> [--crf 26] [--max-width 1280]
  动图   gif       <文件> [--start 0] [--duration 5] [--width 480] [--fps 12]
  音频   audio     <文件> [--format mp3|m4a|wav|flac|ogg]
  裁剪   trim      <文件> --from 0:05 --to 0:30 [--copy]
  封面   cover     <文件> --at 0:03 [--format jpg|png|webp]
  变速   speed     <文件> --factor 2
  静音   mute      <文件>
  水印   watermark <文件> --text "我的频道" | --logo logo.png [--position br]
  拼接   join      a.mp4 b.mp4 ... [-o out.mp4]
  环境   doctor                                    检查 ffmpeg 与滤镜
  菜单   menu                                      交互式菜单

通用参数：-o/--out 输出路径 · --overwrite 允许覆盖 · --dry-run 只打印命令 · --json
"""

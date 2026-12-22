"""clipchef 命令行入口。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, recipes
from .ffmpeg import ClipChefError, find_binary, parse_time, probe, run
from .render import help_card, inspect_card, outcome_card


# ---------------------------------------------------------------- 参数

def _add_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="输出 JSON")
    p.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help="只打印命令，不执行")
    p.add_argument("--overwrite", action="store_true", default=argparse.SUPPRESS, help="允许覆盖已有输出")
    p.add_argument("-o", "--out", default=None, help="输出路径")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clipchef",
        description="剪个小厨：零依赖的中文短视频剪辑工具箱",
        epilog="直接运行 clipchef 不带参数，进入中文交互菜单。",
    )
    parser.add_argument("--version", action="version", version=f"clipchef {__version__}")
    parser.add_argument("--json", action="store_true", default=False, help="输出 JSON")
    parser.add_argument("--dry-run", action="store_true", default=False, help="只打印命令，不执行")
    parser.add_argument("--overwrite", action="store_true", default=False, help="允许覆盖已有输出")
    sub = parser.add_subparsers(dest="cmd")

    p = sub.add_parser("inspect", aliases=["体检"], help="视频体检：时长/分辨率/帧率/编码/音轨")
    p.add_argument("file", help="要体检的素材")
    _add_flags(p)

    p = sub.add_parser("vertical", aliases=["竖屏"], help="一键竖屏 9:16（crop / blur / pad）")
    p.add_argument("file")
    p.add_argument("--mode", choices=["crop", "blur", "pad"], default="crop", help="crop 裁切、blur 模糊背景、pad 黑边")
    p.add_argument("--width", type=int, default=1080)
    p.add_argument("--height", type=int, default=1920)
    p.add_argument("--crf", type=int, default=20)
    p.add_argument("--preset", default="medium")
    _add_flags(p)

    p = sub.add_parser("compress", aliases=["压缩"], help="压缩体积（crf 越大文件越小）")
    p.add_argument("file")
    p.add_argument("--crf", type=int, default=26)
    p.add_argument("--preset", default="medium")
    p.add_argument("--max-width", type=int, default=None, help="限制最大宽度，例如 1280")
    p.add_argument("--audio-bitrate", default="128k")
    _add_flags(p)

    p = sub.add_parser("gif", aliases=["动图"], help="视频转 GIF（两遍调色板）")
    p.add_argument("file")
    p.add_argument("--start", default="0", help="开始时间（秒或 mm:ss）")
    p.add_argument("--duration", default=None, help="截取时长（秒）")
    p.add_argument("--fps", type=int, default=12)
    p.add_argument("--width", type=int, default=480)
    p.add_argument("--loop", type=int, default=0, help="循环次数，0=无限")
    _add_flags(p)

    p = sub.add_parser("audio", aliases=["音频"], help="提取音轨（mp3/m4a/aac/wav/flac/ogg）")
    p.add_argument("file")
    p.add_argument("--format", default="mp3", choices=["mp3", "m4a", "aac", "wav", "flac", "ogg"])
    _add_flags(p)

    p = sub.add_parser("trim", aliases=["裁剪"], help="裁剪时间段")
    p.add_argument("file")
    p.add_argument("--from", dest="from_", default="0", help="开始时间，例如 0:05")
    p.add_argument("--to", default=None, help="结束时间，例如 0:30")
    p.add_argument("--copy", action="store_true", help="流拷贝秒切（可能卡在关键帧）")
    _add_flags(p)

    p = sub.add_parser("cover", aliases=["封面"], help="在指定时刻抽一帧当封面")
    p.add_argument("file")
    p.add_argument("--at", default="0", help="时刻，例如 0:03")
    p.add_argument("--format", default="jpg", choices=["jpg", "png", "webp"])
    _add_flags(p)

    p = sub.add_parser("speed", aliases=["变速"], help="变速（画面与声音同步）")
    p.add_argument("file")
    p.add_argument("--factor", type=float, default=2.0, help="0.25~4，2=快进一倍，0.5=慢放一倍")
    _add_flags(p)

    p = sub.add_parser("mute", aliases=["静音"], help="去掉音轨")
    p.add_argument("file")
    _add_flags(p)

    p = sub.add_parser("watermark", aliases=["水印"], help="加文字或图片水印")
    p.add_argument("file")
    p.add_argument("--text", default=None, help="文字水印内容")
    p.add_argument("--logo", default=None, help="图片水印路径（PNG）")
    p.add_argument("--position", choices=["br", "bl", "tr", "tl"], default="br")
    p.add_argument("--fontsize", type=int, default=36)
    p.add_argument("--font", default=None, help="字体文件路径（默认自动找中文字体）")
    p.add_argument("--opacity", type=float, default=0.85)
    _add_flags(p)

    p = sub.add_parser("join", aliases=["拼接"], help="把多条素材首尾拼接")
    p.add_argument("files", nargs="+")
    p.add_argument("--crf", type=int, default=20)
    p.add_argument("--preset", default="medium")
    _add_flags(p)

    p = sub.add_parser("doctor", aliases=["环境"], help="检查 ffmpeg / ffprobe / 编码器 / 滤镜 / 中文字体")
    _add_flags(p)

    for name in ("menu", "菜单"):
        p = sub.add_parser(name, help="中文交互菜单")
        _add_flags(p)

    for name in ("-h", "--help"):
        pass
    return parser


# ---------------------------------------------------------------- 执行

def _finish(plan: recipes.Plan, args: argparse.Namespace) -> int:
    result = recipes.execute(plan, dry_run=args.dry_run, overwrite=args.overwrite)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(outcome_card(result))
    return 0


def _doctor(as_json: bool) -> int:
    ffmpeg = find_binary("ffmpeg")
    ffprobe = find_binary("ffprobe")
    report: dict = {"ffmpeg": ffmpeg, "ffprobe": ffprobe, "ok": bool(ffmpeg and ffprobe)}
    lines = ["─" * 44, " 环境体检", "─" * 44]
    lines.append(f" ffmpeg   {ffmpeg or '缺失'}")
    lines.append(f" ffprobe  {ffprobe or '缺失'}")
    if ffmpeg:
        try:
            ver = run([ffmpeg, "-version"], timeout=20).stdout.splitlines()[0].strip()
            report["version"] = ver
            lines.append(f" 版本     {ver[:70]}")
            enc = run([ffmpeg, "-hide_banner", "-encoders"], timeout=20).stdout
            flt = run([ffmpeg, "-hide_banner", "-filters"], timeout=20).stdout
            need_enc = ["libx264", "aac", "libmp3lame", "gif"]
            need_flt = ["drawtext", "overlay", "palettegen", "paletteuse", "boxblur", "scale", "crop", "concat"]
            report["encoders"] = {k: ((" " + k + " ") in enc or (k + " ") in enc) for k in need_enc}
            report["filters"] = {k: ((" " + k + " ") in flt or (" " + k + " \t") in flt) for k in need_flt}
            missing_enc = [k for k, v in report["encoders"].items() if not v]
            missing_flt = [k for k, v in report["filters"].items() if not v]
            report["missing_encoders"] = missing_enc
            report["missing_filters"] = missing_flt
            lines.append(" 编码器   " + "  ".join(f"{k} {'✔' if v else '✘'}" for k, v in report["encoders"].items()))
            lines.append(" 滤镜     " + "  ".join(f"{k} {'✔' if v else '✘'}" for k, v in report["filters"].items()))
            report["ok"] = report["ok"] and not missing_enc and not missing_flt
        except ClipChefError as exc:
            report["error"] = str(exc)
            report["ok"] = False
            lines.append(f" 出错     {exc}")
    font = recipes.find_cjk_font()
    report["cjk_font"] = font
    lines.append(f" 中文字体 {font or '未找到（可用 --font 指定）'}")
    lines.append(" 结论     " + ("一切就绪 ✔" if report["ok"] else "有缺失项，见上 ✘"))
    lines.append("─" * 44)
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("\n".join(lines))
    return 0 if report["ok"] else 1


def _run_command(args: argparse.Namespace) -> int:
    cmd = args.cmd
    if cmd in ("inspect", "体检"):
        info = probe(args.file)
        if args.json:
            print(json.dumps(info, ensure_ascii=False, indent=2))
        else:
            print(inspect_card(info))
        return 0

    if cmd in ("menu", "菜单"):
        return interactive_menu()

    if cmd in ("doctor", "环境"):
        return _doctor(args.json)

    if cmd in ("vertical", "竖屏"):
        plan = recipes.build_vertical(args.file, args.out, mode=args.mode, width=args.width,
                                      height=args.height, crf=args.crf, preset=args.preset)
    elif cmd in ("compress", "压缩"):
        plan = recipes.build_compress(args.file, args.out, crf=args.crf, preset=args.preset,
                                      max_width=args.max_width, audio_bitrate=args.audio_bitrate)
    elif cmd in ("gif", "动图"):
        start = parse_time(args.start) or 0.0
        dur = parse_time(args.duration) if args.duration else None
        plan = recipes.build_gif(args.file, args.out, start=start, duration=dur,
                                 fps=args.fps, width=args.width, loop=args.loop)
    elif cmd in ("audio", "音频"):
        plan = recipes.build_audio(args.file, args.out, fmt=args.format)
    elif cmd in ("trim", "裁剪"):
        start = parse_time(args.from_) or 0.0
        end = parse_time(args.to) if args.to else None
        plan = recipes.build_trim(args.file, args.out, start=start, end=end, copy=args.copy)
    elif cmd in ("cover", "封面"):
        at = parse_time(args.at) or 0.0
        plan = recipes.build_cover(args.file, args.out, at=at, fmt=args.format)
    elif cmd in ("speed", "变速"):
        plan = recipes.build_speed(args.file, args.out, factor=args.factor)
    elif cmd in ("mute", "静音"):
        plan = recipes.build_mute(args.file, args.out)
    elif cmd in ("watermark", "水印"):
        plan = recipes.build_watermark(args.file, args.out, text=args.text, image=args.logo,
                                       position=args.position, fontsize=args.fontsize,
                                       font=args.font, opacity=args.opacity)
    elif cmd in ("join", "拼接"):
        plan = recipes.build_join(args.files, args.out, crf=args.crf, preset=args.preset)
    else:
        raise ClipChefError(f"未知命令：{cmd}")
    return _finish(plan, args)


# ---------------------------------------------------------------- 交互菜单

_MENU = [
    ("1", "视频体检", "inspect", "看看时长、分辨率、帧率、编码、音轨"),
    ("2", "竖屏 9:16", "vertical", "crop 裁切 / blur 模糊背景 / pad 黑边"),
    ("3", "压缩体积", "compress", "crf 越大越小，常用 24~28"),
    ("4", "视频转 GIF", "gif", "两遍调色板，默认取前 5 秒"),
    ("5", "提取音频", "audio", "mp3 / m4a / wav / flac / ogg"),
    ("6", "裁剪时间段", "trim", "从 A 到 B，默认重编码保证精确"),
    ("7", "抽一帧当封面", "cover", "指定时刻导出 JPG/PNG"),
    ("8", "变速", "speed", "画面和声音一起变快/变慢"),
    ("9", "去掉音轨", "mute", "画面原样拷贝，只去声音"),
    ("10", "加水印", "watermark", "文字或 PNG logo，四角可选"),
    ("11", "拼接多条素材", "join", "首尾相接，自动统一分辨率与帧率"),
]


def _ask(prompt: str, default: str = ""):
    try:
        value = input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return None
    return value or default


def interactive_menu() -> int:
    if not sys.stdin.isatty():
        print(help_card())
        return 0
    print(help_card())
    while True:
        print("\n菜单：")
        for num, label, _, hint in _MENU:
            print(f"  {num:>2}. {label:<10} {hint}")
        sel = _ask("\n选择编号（q 退出）: ")
        if sel is None or sel.lower() in ("q", "quit", "exit", "退出"):
            print("下次再剪~")
            return 0
        item = next((i for i in _MENU if i[0] == sel), None)
        if not item:
            print("没有这个编号，再挑一个。")
            continue
        _, label, command, _ = item
        path = _ask(f"把「{label}」的文件路径拖进来（回车取消）: ")
        if not path:
            continue
        path = path.strip().strip('"').strip("'")
        argv = [command, path]
        if command == "vertical":
            mode = _ask("模式 crop/blur/pad（默认 crop）: ", "crop")
            if mode in ("crop", "blur", "pad"):
                argv += ["--mode", mode]
        elif command == "compress":
            crf = _ask("crf（默认 26，越大越小）: ", "26")
            if crf.isdigit():
                argv += ["--crf", crf]
        elif command == "gif":
            dur = _ask("取多长（秒，默认 5）: ", "5")
            argv += ["--duration", dur]
            fps = _ask("fps（默认 12）: ", "12")
            argv += ["--fps", fps]
        elif command == "audio":
            fmt = _ask("格式 mp3/m4a/wav/flac/ogg（默认 mp3）: ", "mp3")
            argv += ["--format", fmt]
        elif command == "trim":
            start = _ask("开始时间（如 0:05，默认 0）: ", "0")
            end = _ask("结束时间（如 0:30）: ")
            argv += ["--from", start]
            if end:
                argv += ["--to", end]
        elif command == "cover":
            at = _ask("取哪一刻（如 0:03，默认 0）: ", "0")
            argv += ["--at", at]
        elif command == "speed":
            factor = _ask("倍速（0.25~4，默认 2）: ", "2")
            argv += ["--factor", factor]
        elif command == "watermark":
            text = _ask("水印文字（留空改用图片）: ")
            if text:
                argv += ["--text", text]
            else:
                logo = _ask("logo 图片路径: ")
                if not logo:
                    print("没给水印内容，取消。")
                    continue
                argv += ["--logo", logo.strip('"')]
            pos = _ask("位置 br/bl/tr/tl（默认 br）: ", "br")
            argv += ["--position", pos]
        elif command == "join":
            extra = _ask("再给一条素材路径（多个用 | 分隔）: ")
            if extra:
                argv += [p.strip().strip('"') for p in extra.split("|") if p.strip()]
        try:
            code = main(argv)
            print("返回码：", code)
        except SystemExit:
            pass


# ---------------------------------------------------------------- 入口

def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        return interactive_menu()
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "cmd", None):
        print(help_card())
        return 0
    # 子命令未给时沿用顶层开关
    for key in ("json", "dry_run", "overwrite"):
        if not hasattr(args, key):
            setattr(args, key, False)
    try:
        return _run_command(args)
    except ClipChefError as exc:
        if getattr(args, "json", False):
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"✘ {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

# 剪个小厨 · clipchef

> 零第三方依赖的**中文短视频剪辑工具箱**：一个文件拖进去，一条命令出锅。
> 改编自开源项目 [kajisho5/ffmpeg-skill](https://github.com/kajisho5/ffmpeg-skill)（MIT），把原本面向 AI Agent 的 41 个英文脚本，重做成面向人的 13 个中文子命令。

```text
$ clipchef 竖屏 旅行.mp4 --mode blur
────────────────────────────────────────────
 ✔ 竖屏 1080×1920（blur） · 完成
────────────────────────────────────────────
 输出   旅行_竖屏_1080x1920.mp4
 大小   18.4 MB
 时长   00:32.6
 画面   1080×1920 · 30.0 fps · h264
 音频   aac · 2 声道
────────────────────────────────────────────
```

## 它能做什么

| 命令 | 中文别名 | 一句话 | 关键参数 |
|---|---|---|---|
| `inspect` | `体检` | 看时长、分辨率、帧率、编码、音轨、码率 | `--json` |
| `vertical` | `竖屏` | 一键竖屏 9:16：裁切 / 模糊背景 / 黑边 | `--mode crop\|blur\|pad` `--width` `--height` `--crf` |
| `compress` | `压缩` | 压体积，crf 越大文件越小 | `--crf 26` `--max-width 1280` `--audio-bitrate 128k` |
| `gif` | `动图` | 视频转 GIF（两遍调色板，画质更好） | `--start 0:01` `--duration 5` `--fps 12` `--width 480` `--loop 0` |
| `audio` | `音频` | 抽出音轨 | `--format mp3\|m4a\|aac\|wav\|flac\|ogg` |
| `trim` | `裁剪` | 精确裁剪时间段 | `--from 0:05` `--to 0:30` `--copy` |
| `cover` | `封面` | 在某一刻抽一帧当封面 | `--at 0:03` `--format jpg\|png\|webp` |
| `speed` | `变速` | 画面与声音同步变速 | `--factor 0.25~4` |
| `mute` | `静音` | 去音轨，画面原样拷贝 | — |
| `watermark` | `水印` | 文字或 PNG logo 水印，自动找中文字体 | `--text "频道名"` 或 `--logo logo.png` `--position br\|bl\|tr\|tl` `--fontsize` `--font` `--opacity` |
| `join` | `拼接` | 多条素材首尾相接，自动统一分辨率/帧率/音频 | `--crf` `--preset` |
| `doctor` | `环境` | 检查 ffmpeg / ffprobe / 编码器 / 滤镜 / 中文字体 | — |
| `menu` | `菜单` | 不带任何参数直接运行也会进入这个中文交互菜单 | — |

通用开关：`-o/--out` 输出路径 · `--overwrite` 允许覆盖 · `--dry-run` 只打印 FFmpeg 命令不动手 · `--json` 机器可读输出。

## 安装

只需要 Python ≥ 3.10 和 PATH 里的 `ffmpeg` / `ffprobe`（Windows 一键：`winget install Gyan.FFmpeg`）。

```bash
git clone https://github.com/passlife02/clipchef.git
cd clipchef
pip install -e .
clipchef doctor        # 先做一次环境体检
clipchef               # 进入中文交互菜单
```

不想安装也可以直接 `python -m clipchef`，零第三方 Python 依赖。

## 上手

```bash
# 1. 先体检，心里有数
clipchef 体检 素材.mp4

# 2. 竖屏投流：模糊背景版
clipchef 竖屏 素材.mp4 --mode blur

# 3. 压到能发微信的体积
clipchef 压缩 素材.mp4 --crf 28 --max-width 1280

# 4. 取前 5 秒做表情包
clipchef 动图 素材.mp4 --start 0:01 --duration 5 --fps 12 --width 480

# 5. 只留 5~30 秒，顺手加个水印
clipchef 裁剪 素材.mp4 --from 0:05 --to 0:30 -o 片段.mp4
clipchef 水印 片段.mp4 --text "我的频道" --position br --fontsize 40

# 6. 拼接多个片段
clipchef 拼接 片头.mp4 正片.mp4 片尾.mp4 -o 成片.mp4
```

所有输出默认写到源文件旁边，命名为 `<原名>_<配方>.<扩展名>`；目标已存在时自动改名为 `_2`、`_3`，除非显式给 `--overwrite`。输出路径与任一输入相同时会直接拒绝，避免把源文件覆盖掉。

### JSON 模式

```bash
clipchef 竖屏 素材.mp4 --json --dry-run
```

```json
{
  "recipe": "vertical",
  "title": "竖屏 1080×1920（crop）",
  "ok": true,
  "dry_run": true,
  "output": "素材_竖屏_1080x1920.mp4",
  "command": "ffmpeg ... -filter_complex ... 素材_竖屏_1080x1920.mp4"
}
```

### 中文水印怎么保证不乱码

`watermark --text` 会把文字写进临时文件再交给 `drawtext textfile=`（配合 `expansion=none`），所以冒号、百分号、引号、方括号、空格、中文都能原样显示；字体默认按 微软雅黑 → 黑体 → 宋体 → PingFang → Noto 的顺序查找，也可以用 `--font 字体路径` 或环境变量 `CLIPCHEF_FONT` 指定。

## 测试

```bash
python -m unittest discover -s tests -v
```

15 个用例：纯函数单测 + 用 `testsrc2` 现场合成素材的端到端集成测试（没有 ffmpeg 时自动跳过）。

## 项目结构

```text
clipchef/
├── clipchef/
│   ├── ffmpeg.py      # ffmpeg/ffprobe 定位、执行、超时、ffprobe JSON 解析
│   ├── recipes.py     # 12 个配方：先量素材，再拼命令；统一 execute
│   ├── render.py      # 中文体检卡 / 结果卡 / 帮助卡
│   └── cli.py         # argparse 子命令（中英别名）+ 交互菜单 + 环境体检
├── tests/test_clipchef.py
├── NOTICE.md          # 与上游 ffmpeg-skill 的改编关系
├── LICENSE            # MIT（保留上游版权行）
└── pyproject.toml
```

## 致谢与许可

本项目基于 [kajisho5/ffmpeg-skill](https://github.com/kajisho5/ffmpeg-skill)（MIT，Copyright (c) 2026 kajisho5，提交 `69925be`）改编：沿用了它「先 probe 再 edit 最后 verify」的思路、`probe()` 的输出结构和 MIT 许可；配方、中文界面、交互菜单、卡片渲染与测试均为重写。详见 [NOTICE.md](NOTICE.md)。

以 MIT 许可发布。

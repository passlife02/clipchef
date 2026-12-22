# NOTICE

clipchef 改编自开源项目 **ffmpeg-skill**：

- 上游仓库：https://github.com/kajisho5/ffmpeg-skill
- 上游提交：69925be3fd4041630b760909738442b5b3cdc516（版本 4.40.43）
- 上游许可证：MIT，Copyright (c) 2026 kajisho5

## 改编了什么

| 上游 ffmpeg-skill | clipchef |
|---|---|
| 41 个面向 AI Agent 的独立脚本 + MCP 服务 + Skill 安装器 | 一个面向人的中文短视频工具箱（13 个子命令 + 交互菜单） |
| `probe → edit → verify` 的英文 JSON 流程 | 保留同一流程，输出中文体检卡/中文结果卡，仍可选 `--json` |
| 每个工具一套 `--dry-run/--plan/--json/--progress` | 全局 `--dry-run/--json/--overwrite`，更少的心智负担 |
| 拒绝写入已存在文件 | 自动生成 `<名字>_<配方>.<扩展名>`，并拒绝覆盖源文件 |
| 无头文字水印需手写 filter | `watermark` 内置中文字体发现（微软雅黑/黑体/PingFang/Noto）与四角定位 |

## 新增/重写的部分

- `clipchef/ffmpeg.py`：FFmpeg 定位、执行、超时、ffprobe 解析（受上游 `probe()` 的输出结构启发）
- `clipchef/recipes.py`：12 个配方（竖屏、压缩、GIF、提取音频、裁剪、封面、变速、静音、水印、拼接）
- `clipchef/cli.py`：中文命令行、中文错误信息、交互菜单
- `clipchef/render.py`：中文卡片渲染
- `tests/`：全部合成素材，不依赖任何上游演示文件

上游 MIT 许可证全文保留在 [`LICENSE`](LICENSE) 中（含原版权行）。

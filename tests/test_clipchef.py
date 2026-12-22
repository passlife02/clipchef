"""clipchef 测试：纯函数单测 + 需要 ffmpeg 的集成测试（缺工具时自动跳过）。"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from clipchef import recipes  # noqa: E402
from clipchef.ffmpeg import ClipChefError, parse_time  # noqa: E402
from clipchef.render import fmt_duration, human_size  # noqa: E402

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


class PureFunctionTests(unittest.TestCase):
    def test_parse_time_formats(self):
        self.assertEqual(parse_time("0"), 0.0)
        self.assertAlmostEqual(parse_time("12.5"), 12.5)
        self.assertAlmostEqual(parse_time("1:30"), 90.0)
        self.assertAlmostEqual(parse_time("01:02:03"), 3723.0)
        self.assertAlmostEqual(parse_time("0:05.250"), 5.25)

    def test_parse_time_rejects_garbage(self):
        for bad in ("abc", "1:2:3:4", "1:", ":30"):
            with self.assertRaises(ClipChefError):
                parse_time(bad)

    def test_atempo_chain_handles_extremes(self):
        self.assertEqual(recipes._atempo_chain(1.0), "atempo=1.000000")
        chain_hi = recipes._atempo_chain(4.0)
        self.assertIn("atempo=2.0", chain_hi)
        chain_lo = recipes._atempo_chain(0.25)
        self.assertEqual(chain_lo.count("atempo=0.5"), 2)

    def test_escape_filter_path(self):
        self.assertEqual(recipes._escape_filter_path(r"C:\a\b.txt"), "C\\:/a/b.txt")
        self.assertEqual(recipes._escape_filter_path("it's.txt"), "it\\'s.txt")

    def test_even(self):
        self.assertEqual(recipes._even(1081), 1080)
        self.assertEqual(recipes._even(1), 2)

    def test_render_helpers(self):
        self.assertEqual(human_size(512), "512 B")
        self.assertEqual(human_size(1536), "1.5 KB")
        self.assertEqual(fmt_duration(65.5), "01:05.5")
        self.assertEqual(fmt_duration(None), "未知")


@unittest.skipUnless(HAS_FFMPEG, "需要 ffmpeg 与 ffprobe")
class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="clipchef_test_"))
        cls.src = cls.tmp / "src.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
             "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=24:duration=3",
             "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(cls.src)],
            check=True,
        )

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def cli(self, *args: str) -> dict:
        proc = subprocess.run(
            [sys.executable, "-m", "clipchef", *args, "--json", "--overwrite", "-o", str(self.tmp / "o.mp4")],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return json.loads(proc.stdout)

    def test_inspect(self):
        proc = subprocess.run(
            [sys.executable, "-m", "clipchef", "体检", str(self.src), "--json"],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["video"]["display_width"], 320)
        self.assertIsNotNone(data["audio"])

    def test_dry_run_writes_nothing(self):
        out = self.tmp / "dry.mp4"
        proc = subprocess.run(
            [sys.executable, "-m", "clipchef", "竖屏", str(self.src), "--dry-run", "--json", "-o", str(out)],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["dry_run"])
        self.assertIn("scale=1080:1920", data["command"])
        self.assertFalse(out.exists())

    def test_vertical_crop(self):
        data = self.cli("vertical", str(self.src), "--mode", "crop")
        self.assertEqual((data["width"], data["height"]), (1080, 1920))

    def test_compress(self):
        data = self.cli("compress", str(self.src), "--crf", "32", "--max-width", "160")
        self.assertEqual(data["width"], 160)

    def test_speed_duration_halves(self):
        data = self.cli("speed", str(self.src), "--factor", "2")
        self.assertAlmostEqual(data["output_info"]["duration"], 1.5, delta=0.25)

    def test_mute_drops_audio(self):
        data = self.cli("mute", str(self.src))
        self.assertIsNone(data["output_info"]["audio"])

    def test_cover_and_trim(self):
        cover = subprocess.run(
            [sys.executable, "-m", "clipchef", "cover", str(self.src), "--at", "1", "--json",
             "--overwrite", "-o", str(self.tmp / "c.png")],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(cover.returncode, 0, cover.stderr)
        self.assertTrue((self.tmp / "c.png").stat().st_size > 0)
        data = self.cli("trim", str(self.src), "--from", "0:01", "--to", "0:02")
        self.assertAlmostEqual(data["output_info"]["duration"], 1.0, delta=0.2)

    def test_watermark_text_keeps_special_chars(self):
        data = self.cli("watermark", str(self.src), "--text", "小厨 100%: it's ok, [a];b")
        self.assertTrue(data["ok"])
        self.assertGreater(data["size_bytes"], 0)

    def test_missing_input_reports_error(self):
        proc = subprocess.run(
            [sys.executable, "-m", "clipchef", "inspect", str(self.tmp / "nope.mp4")],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("不存在", proc.stderr)


if __name__ == "__main__":
    unittest.main()

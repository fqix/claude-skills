"""commit-check/scripts/staged-scan.py：在临时仓库里暂存文件后扫描。"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCAN = os.path.join(ROOT, "commit-check", "scripts", "staged-scan.py")
# 拆开写，避免本文件自己被扫描命中
FAKE_TOKEN = "ghp" + "_" + "a" * 36


class StagedScan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        subprocess.run(["git", "init", "-q", self.tmp.name], check=True)

    def scan(self, files, msg="fix: something"):
        for name, text in files.items():
            with open(os.path.join(self.tmp.name, name), "w", encoding="utf-8") as f:
                f.write(text)
        subprocess.run(["git", "-C", self.tmp.name, "add", "-A"], check=True)
        r = subprocess.run([sys.executable, SCAN, "-C", self.tmp.name, "--msg", msg],
                           capture_output=True, text=True, timeout=30)
        return r.returncode, r.stdout

    def test_clean(self):
        rc, out = self.scan({"a.txt": "hello\n"})
        self.assertEqual(rc, 0, out)
        self.assertIn("没有发现问题", out)

    def test_token_is_reported_but_not_printed(self):
        rc, out = self.scan({"a.txt": f"x = {FAKE_TOKEN}\n"})
        self.assertEqual(rc, 1)
        self.assertIn("a.txt:1", out)
        self.assertNotIn(FAKE_TOKEN, out)

    def test_env_file(self):
        self.assertEqual(self.scan({".env": "A=1\n"})[0], 1)
        self.assertEqual(self.scan({".env.example": "A=1\n"})[0], 1)  # 前面的 .env 仍在暂存区

    def test_conflict_marker(self):
        self.assertEqual(self.scan({"a.txt": "<" * 7 + " HEAD\n"})[0], 1)

    def test_message(self):
        for msg, want in [("update stuff", 1), ("fix: a\n\nCo-Authored-By: x <x@example.com>", 1), ("docs(x): ok", 0)]:
            with self.subTest(msg):
                self.assertEqual(self.scan({"a.txt": "hello\n"}, msg)[0], want)

    def test_nothing_staged(self):
        self.assertEqual(self.scan({})[0], 1)


if __name__ == "__main__":
    unittest.main()

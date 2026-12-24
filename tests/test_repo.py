"""仓库结构：插件清单、skill 头部、文档链接、脚本语法和参数检查。"""
import glob
import json
import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return f.read()


def files(pattern):
    return sorted(os.path.relpath(p, ROOT) for p in glob.glob(os.path.join(ROOT, pattern), recursive=True))


SKILLS = [os.path.dirname(p) for p in files("*/SKILL.md")]


class Repo(unittest.TestCase):
    def test_plugin_lists_every_skill(self):
        listed = json.loads(read(".claude-plugin/plugin.json"))["skills"]
        self.assertEqual(listed, [f"./{s}" for s in SKILLS])

    def test_readme_lists_every_skill(self):
        self.assertEqual(sorted(re.findall(r"^\| \[([\w-]+)\]\(\1/\) \|", read("README.md"), re.M)), SKILLS)

    def test_frontmatter(self):
        for s in SKILLS:
            with self.subTest(s):
                m = re.match(r"---\nname: (.+)\ndescription: (.+)\n---\n", read(f"{s}/SKILL.md"))
                self.assertTrue(m, "头部要依次是 name 和 description")
                self.assertEqual(m.group(1), s)
                self.assertLessEqual(len(m.group(2)), 1024)

    def test_links_and_references(self):
        for doc in files("**/*.md"):
            text = re.sub(r"```.*?```", "", read(doc), flags=re.S)
            base = os.path.dirname(doc)
            for link in re.findall(r"\]\(([^)#\s]+)\)", text):
                if re.match(r"[a-z]+:|<", link):
                    continue
                with self.subTest(f"{doc} -> {link}"):
                    self.assertTrue(os.path.exists(os.path.join(ROOT, base, link)))

    def test_skill_dir_variable_only_in_skill_md(self):
        for doc in files("*/references/*.md"):   # 只有 SKILL.md 里的变量会被替换成实际路径
            with self.subTest(doc):
                self.assertNotIn("${CLAUDE_SKILL_DIR}", read(doc))

    def test_scripts_exist_and_parse(self):
        for s in SKILLS:
            for name in re.findall(r"\$\{CLAUDE_SKILL_DIR\}/(scripts/[\w.-]+)", read(f"{s}/SKILL.md")):
                with self.subTest(f"{s}/{name}"):
                    self.assertTrue(os.access(os.path.join(ROOT, s, name), os.X_OK))
        for sh in files("**/*.sh"):
            with self.subTest(sh):
                r = subprocess.run(["bash", "-n", os.path.join(ROOT, sh)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)

    def test_image_sync_rejects_bad_arguments(self):
        script = os.path.join(ROOT, "container-image", "scripts", "image-sync.sh")
        src, dst = "docker.io/library/a:1", "registry.example.com/x/a:1"
        for args in [[], [src], ["a:1", dst], [src, dst, "--via"], [src, dst, "--via", "foo"], [src, dst, "--nope"]]:
            with self.subTest(args):
                self.assertEqual(subprocess.run([script, *args], capture_output=True, timeout=20).returncode, 2)

    def test_envs_example(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "envs/scripts/envs.py"), "--config",
                            os.path.join(ROOT, "envs/envs.example.toml"), "list"], capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("kubectl", r.stdout)


if __name__ == "__main__":
    unittest.main()

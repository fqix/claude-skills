"""global/hooks/guard.py：哪些集群变更会弹确认框。"""
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(ROOT, "global", "hooks", "guard.py")


def decision(command):
    r = subprocess.run([sys.executable, GUARD], capture_output=True, text=True, timeout=30,
                       input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": ROOT}))
    if r.returncode != 0:
        raise AssertionError(f"退出码 {r.returncode}：{r.stderr}")
    return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] if r.stdout.strip() else None


class Guard(unittest.TestCase):
    def test_ask(self):
        for c in [
            "kubectl --context prod -n x delete pod a",
            "kubectl --context prod rollout restart deploy/a",
            "kubectl get pod | kubectl --context prod apply -f -",
            "oc --context prod -n x patch devworkspace a -p '{}'",
            "oc --context prod adm drain node1",
            "oc --context prod new-app nginx",
            "helm --kube-context prod upgrade a ./chart",
            "autoflow exec teleport -- kubectl --context prod delete pod a",
        ]:
            with self.subTest(c):
                self.assertEqual(decision(c), "ask")

    def test_pass(self):
        for c in [
            "kubectl --context prod get pods",
            "kubectl --context kind-dev delete pod a",
            "kubectl --context prod delete pod a --dry-run=server",
            "kubectl --context prod rollout status deploy/a",
            "oc --context prod get pods",
            "oc login --web --server=https://api.example.com:6443",
            "helm --kube-context prod list",
            "echo kubectl delete pod a",
        ]:
            with self.subTest(c):
                self.assertIsNone(decision(c))


if __name__ == "__main__":
    unittest.main()

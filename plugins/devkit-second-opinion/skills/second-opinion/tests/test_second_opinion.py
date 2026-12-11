"""second_opinion.py 的单测：输入校验、对话记录截取、旁审方选择、用假 CLI 跑通 run。"""

import contextlib
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
import second_opinion as so  # noqa: E402


def user(text, **kw):
    return dict({"type": "user", "message": {"content": text}}, **kw)


def assistant(*blocks, **kw):
    return dict({"type": "assistant", "message": {"content": list(blocks)}}, **kw)


class LeaningTest(unittest.TestCase):
    def test_hits_with_line_numbers(self):
        hits = so.scan_leaning("## 问题\n选哪个\n我认为 A 更好\n")
        self.assertEqual([(3, "我认为"), (3, "更好")], [(n, w) for n, w, _ in hits])

    def test_should_is_allowed(self):
        self.assertEqual([], so.scan_leaning("应该满足约束 C1"))


class CheckInputsTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d)

    def write(self, name, text):
        with open(os.path.join(self.d, name), "w", encoding="utf-8") as f:
            f.write(text)

    def test_decide_needs_options_section(self):
        self.write("statement.md", "## 问题\n选库\n## 约束\n无\n## 已知事实\n- x\n## 仓库路径\n- .\n")
        problems = so.check_inputs(self.d, {"mode": "decide"})
        self.assertTrue(any("选项" in p for p in problems), problems)

    def test_placeholder_rejected(self):
        self.write("focus.md", "# 焦点\n\n<!-- 填写：xx -->\n")
        self.write("conclusion.md", "# 结论\n\n已填\n")
        problems = so.check_inputs(self.d, {"mode": "review"})
        self.assertEqual(1, len(problems))
        self.assertIn("focus.md", problems[0])

    def test_heading_only_rejected(self):
        self.write("focus.md", "# 焦点\n")
        self.write("conclusion.md", "# 结论\n\n已填\n")
        self.assertIn("focus.md 只有标题没有内容", so.check_inputs(self.d, {"mode": "review"}))

    def test_brief_required_when_no_transcript(self):
        self.write("focus.md", "x")
        self.write("conclusion.md", "y")
        problems = so.check_inputs(self.d, {"mode": "critique", "needs_brief": True})
        self.assertEqual(["缺 brief.md"], problems)

    def test_blind_free_uses_statement(self):
        meta = {"mode": "free", "blind": True}
        self.assertTrue(so.isolated(meta))
        self.assertEqual(["statement.md"], so.required_inputs(meta))


class ClaudeRoundsTest(unittest.TestCase):
    def test_rounds_skip_meta_and_tool_results(self):
        rows = [
            user("摘要", isCompactSummary=True),
            user("第一问"),
            assistant({"type": "tool_use", "name": "Bash", "input": {"command": "ls\n-la"}}),
            user([{"type": "tool_result", "content": "out"}]),
            assistant({"type": "text", "text": "中间话"}),
            {"type": "attachment", "attachment": {"type": "queued_command", "prompt": "补一句"}},
            assistant({"type": "text", "text": "第一答"}),
            assistant({"type": "text", "text": "子代理"}, isSidechain=True),
            user("<command-name>/x</command-name>"),
            user("第二问"),
        ]
        r = so.claude_rounds(rows)
        self.assertEqual(["第一问", "第二问"], [x["user"] for x in r])
        self.assertEqual("第一答", r[0]["reply"])
        self.assertEqual(["补一句"], r[0]["extra"])
        self.assertEqual(["[工具 Bash] ls -la"], r[0]["tools"])
        self.assertEqual("", r[1]["reply"])


class CodexRoundsTest(unittest.TestCase):
    def test_rounds_from_rollout(self):
        def item(**p):
            return {"type": "response_item", "payload": p}
        rows = [
            {"type": "session_meta", "payload": {}},
            item(type="message", role="user", content=[{"type": "input_text", "text": "<environment_context>x"}]),
            item(type="message", role="user", content=[{"type": "input_text", "text": "问题一"}]),
            item(type="function_call", name="shell", arguments='{"cmd":"ls"}'),
            item(type="message", role="assistant", content=[{"type": "output_text", "text": "答一"}]),
        ]
        r = so.codex_rounds(rows)
        self.assertEqual(1, len(r))
        self.assertEqual("问题一", r[0]["user"])
        self.assertEqual("答一", r[0]["reply"])
        self.assertTrue(r[0]["tools"][0].startswith("[工具 shell]"))


class TranscriptBudgetTest(unittest.TestCase):
    def rounds(self, n, size):
        return [{"user": f"问{i}" + "x" * size, "extra": [], "tools": ["[工具 Read] a"], "reply": f"答{i}"}
                for i in range(1, n + 1)]

    def test_keeps_last_five(self):
        out = so.build_transcript(self.rounds(7, 10))
        self.assertIn("更早的 2 轮未给", out)
        self.assertNotIn("=== 第 2 轮 ===", out)
        self.assertIn("=== 第 3 轮 ===", out)
        self.assertIn("=== 第 7 轮 ===", out)

    def test_drops_oldest_when_over_budget(self):
        out = so.build_transcript(self.rounds(3, 400), budget=1000)
        self.assertNotIn("=== 第 1 轮 ===", out)
        self.assertIn("=== 第 3 轮 ===", out)

    def test_single_round_truncated(self):
        out = so.build_transcript(self.rounds(1, 5000), budget=1000)
        self.assertIn("中间超预算截断", out)
        self.assertIn("超预算已省略", out)
        self.assertLessEqual(len(out), 1000)


class PickClisTest(unittest.TestCase):
    def pick(self, host, mode, arg=None):
        return so.pick_clis({"host": host, "mode": mode}, arg)

    def test_defaults(self):
        self.assertEqual(["codex", "agy", "omp"], self.pick("claude", "review"))
        self.assertEqual(["codex", "agy", "omp"], self.pick("claude", "free"))
        self.assertEqual(["agy", "claude", "omp"], self.pick("codex", "decide"))
        self.assertEqual(["codex", "agy", "omp"], self.pick("claude", "parallel"))
        self.assertEqual(["agy", "claude", "omp"], self.pick("codex", "parallel"))

    def test_named_single(self):
        self.assertEqual(["codex"], self.pick("claude", "parallel", "codex"))

    def test_cc_alias_and_dedupe(self):
        self.assertEqual(["claude", "omp"], self.pick("codex", "review", "cc,omp,claude"))

    def test_host_itself_refused(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.pick("claude", "review", "claude")


class BuildCommandTest(unittest.TestCase):
    def setUp(self):
        self.saved = {k: v for k, v in os.environ.items() if k.startswith("SECOND_OPINION_")}
        for k in self.saved:
            del os.environ[k]

    def tearDown(self):
        for k in [k for k in os.environ if k.startswith("SECOND_OPINION_")]:
            del os.environ[k]
        os.environ.update(self.saved)

    def argv(self, cli):
        return so.build_command(cli, cli, "p", "/r", 300, "/o")[0]

    def test_defaults_flagship_and_xhigh(self):
        codex = self.argv("codex")
        self.assertIn('model_reasoning_effort="xhigh"', codex)
        self.assertEqual("gpt-6.2-astra", codex[codex.index("-m") + 1])
        agy = self.argv("agy")
        self.assertEqual("gemini-4-neon-xhigh", agy[agy.index("--model") + 1])
        self.assertNotIn("--effort", agy)  # 模型名已带等级，传了会报冲突
        omp = self.argv("omp")
        self.assertEqual("max", omp[omp.index("--thinking") + 1])  # kimi 无 xhigh 档，取 max
        self.assertNotIn("--model", omp)  # 沿用 omp 自己的配置
        claude = self.argv("claude")
        self.assertEqual("xhigh", claude[claude.index("--effort") + 1])
        self.assertEqual("fable", claude[claude.index("--model") + 1])

    def test_env_overrides(self):
        os.environ["SECOND_OPINION_CODEX_MODEL"] = "gpt-6.2-sol"
        os.environ["SECOND_OPINION_AGY_EFFORT"] = "high"
        codex = self.argv("codex")
        self.assertEqual("gpt-6.2-sol", codex[codex.index("-m") + 1])
        agy = self.argv("agy")
        self.assertEqual("high", agy[agy.index("--effort") + 1])


class DetectHostTest(unittest.TestCase):
    def test_detect(self):
        self.assertEqual("claude", so.detect_host({"CLAUDE_CODE_SESSION_ID": "x"}))
        self.assertEqual("codex", so.detect_host({"CODEX_THREAD_ID": "x"}))
        self.assertIsNone(so.detect_host({"PATH": "/bin"}))


FAKE_AGY = """
import sys
args = sys.argv[1:]
if "--effort" in args:
    sys.stderr.write('error: invalid model selection: --effort is not supported for the current model\\n')
    sys.exit(1)
prompt = [a for a in args if a.startswith("--print=")][0]
print("Working...")
print("结论：ok " + str(len(prompt)))
"""
FAKE_OMP = """
import sys
sys.stderr.write("Error: boom\\n")
sys.exit(2)
"""
FAKE_CODEX = """
import sys
args = sys.argv[1:]
data = sys.stdin.read()
out = args[args.index("-o") + 1]
open(out, "w", encoding="utf-8").write("选择：A\\n置信度：0.7")
print("noise on stdout")
"""


@unittest.skipIf(os.name == "nt", "假 CLI 靠 shebang，Windows 不跑")
class RunEndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        for name, body in (("agy", FAKE_AGY), ("omp", FAKE_OMP), ("codex", FAKE_CODEX)):
            p = os.path.join(self.bin, name)
            with open(p, "w", encoding="utf-8") as f:
                f.write(f"#!{sys.executable}\n{body}")
            os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
        self.old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = self.bin + os.pathsep + self.old_path
        # 显式设了 agy 的等级才会传 --effort，借此走一遍「拒收后去掉重跑」
        os.environ["SECOND_OPINION_AGY_EFFORT"] = "high"

    def tearDown(self):
        os.environ["PATH"] = self.old_path
        os.environ.pop("SECOND_OPINION_AGY_EFFORT", None)
        shutil.rmtree(self.tmp)

    def prepare(self, mode):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            so.main(["prepare", "--mode", mode, "--host", "claude", "--cwd", self.tmp,
                     "--root", os.path.join(self.tmp, "runs")])
        return out.getvalue().splitlines()[0]

    def test_parallel_partial_failure(self):
        d = self.prepare("并行分析")
        with open(os.path.join(d, "statement.md"), "w", encoding="utf-8") as f:
            f.write("## 问题\n选库\n## 约束\n只读\n## 已知事实\n- a（x.md:1）\n## 仓库路径\n- .\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = so.main(["run", "--dir", d, "--timeout", "30"])
        self.assertEqual(0, code)
        agy = so.read_text(os.path.join(d, "agy.md"))
        self.assertIn("结论：ok", agy)
        self.assertNotIn("Working", agy)
        self.assertIn("去掉该参数重跑", agy)
        omp = so.read_text(os.path.join(d, "omp.md"))
        self.assertIn("没答出来：报错：退出码 2", omp)
        self.assertIn("Error: boom", omp)
        codex = so.read_text(os.path.join(d, "codex.md"))
        self.assertIn("选择：A", codex)
        self.assertNotIn("noise", codex)
        self.assertIn("omp：没答出来", out.getvalue())
        self.assertTrue(os.path.exists(os.path.join(d, "summary.md")))

    def test_single_cli_run_skips_summary(self):
        # 每家一个子代理各跑一次 run 时，不写共享的 summary.md，免得互相覆盖
        d = self.prepare("parallel")
        with open(os.path.join(d, "statement.md"), "w", encoding="utf-8") as f:
            f.write("## 问题\nq\n## 约束\nc\n## 已知事实\n- f\n## 仓库路径\n- .\n")
        with contextlib.redirect_stdout(io.StringIO()):
            code = so.main(["run", "--dir", d, "--cli", "codex", "--timeout", "30"])
        self.assertEqual(0, code)
        self.assertIn("选择：A", so.read_text(os.path.join(d, "codex.md")))
        self.assertFalse(os.path.exists(os.path.join(d, "summary.md")))
        self.assertTrue(os.path.exists(os.path.join(d, "prompt.md")))

    def test_leaning_word_blocks_run(self):
        d = self.prepare("decide")
        with open(os.path.join(d, "statement.md"), "w", encoding="utf-8") as f:
            f.write("## 问题\n选库\n## 约束\n只读\n## 已知事实\n- 我建议选 A\n## 仓库路径\n- .\n## 选项\n- A\n- B\n")
        err = io.StringIO()
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(err):
            so.main(["run", "--dir", d])
        self.assertEqual(2, cm.exception.code)
        self.assertIn("我建议", err.getvalue())

    def test_all_fail_returns_1(self):
        d = self.prepare("parallel")
        with open(os.path.join(d, "statement.md"), "w", encoding="utf-8") as f:
            f.write("## 问题\nq\n## 约束\nc\n## 已知事实\n- f\n## 仓库路径\n- .\n")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = so.main(["run", "--dir", d, "--cli", "omp"])
        self.assertEqual(1, code)

    def test_meta_written(self):
        d = self.prepare("review")
        meta = json.loads(so.read_text(os.path.join(d, "meta.json")))
        self.assertEqual("review", meta["mode"])
        self.assertTrue(os.path.exists(os.path.join(d, "focus.md")))


if __name__ == "__main__":
    unittest.main()

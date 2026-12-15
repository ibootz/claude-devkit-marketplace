"""PATH 只含临时桩，任何分支都无法调用用户的 CLI。"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/tech-doc/scripts"
sys.path.insert(0, str(SCRIPTS))
import html_pack
import web_review

STUB = r'''
import json, os, sys, time
from pathlib import Path
cli = Path(sys.argv[0]).name
with open(os.environ["TRACE"], "a") as trace:
    print(cli, file=trace)
mode = os.getenv(cli)
if mode == "error":
    sys.exit("quota exceeded")
if mode == "timeout":
    time.sleep(4)
args = sys.argv[1:]
if cli == "codex":
    assert args[:5] == ["exec", "-s", "read-only", "--skip-git-repo-check", "-m"]
    assert args[5] == "codex-test" and args[-1] == "-"
    prompt = sys.stdin.read()
else:
    assert args[args.index("--model")+1] == "agy-test"
    assert args[args.index("--output-format")+1] == "json"
    assert args[args.index("--print-timeout")+1] == ("1s" if os.getenv("codex") == "timeout" else "1800s")
    prompt = next(arg[8:] for arg in args if arg.startswith("--print="))
assert "只读" in prompt and "拍板论证默认可见" in prompt
rules, payload = prompt.split("审查材料（JSON）：\n", 1)
data = json.loads(payload)
mark = "〔材料截断，非页面内容〕"
assert mark in rules and "不得据此" in rules and "判不通过" in rules
drawer = next(item["摘要"] for item in data["收起内容"] if item["类型"] == "抽屉")
assert "docs/order-split/" in drawer and drawer.endswith("\n" + mark)
assert "…（已截断）" not in prompt
if mode == "neubrutalism":
    assert data["风格"] == "neubrutalism"
    assert data["风格说明"] == "明黄底上叠着珊瑚红与薄荷色块，硬阴影突出层次。"
    assert "不因风格本身的底色或配色判不通过" in rules
    assert "每屏焦点数、强调色使用面积与次数、装饰与动效、文字密度" in rules
else:
    assert data["风格"] == "modern-minimalist" and "白底炭灰字" in data["风格说明"]
    assert "不因风格本身的底色或配色判不通过" not in rules
assert "主问题" in data["正文"][1]["默认可见"] and data["正文"][1]["标题"] == "主问题 42"
assert "收起证据" not in str(data["正文"]) and "收起证据" in str(data["收起内容"])
assert "次选路线" in str(data["收起内容"]) and "次选路线" not in str(data["正文"])
assert data["组件清单"]["抽屉"] == 1 and data["原文摘录"] == "原文"
assert "数字 42" in str(data["pack 警告"]) and "不应发送" not in prompt
rows = [{"编号":i, "结论":"通过", "证据":"主问题可见", "修改建议":"无需修改"} for i in range(1,7)]
if mode == "fail":
    rows[1].update(结论="不通过", 修改建议="先写答案")
if mode == "partial":
    rows.pop()
answer = json.dumps(rows) if mode != "quota" else "usage limit reached"
if cli == "codex":
    Path(args[args.index("-o")+1]).write_text(answer)
else:
    print(json.dumps({"response":answer}))
'''


def test_material():
    assert web_review.clip("原文", 2) == "原文"
    data = web_review.material("<style>body {" + " " * 1700 + "}</style><main>正文</main>", "源" * 5001)
    for key in ("样式摘录", "原文摘录"):
        assert data[key].endswith("〔材料截断，非页面内容〕")
    for style_id in web_review.STYLE_IDS:
        assert web_review.style_description(style_id), style_id


def test(folder):
    doc = folder / "test.kit.html"
    source = folder / "source.html"
    source.write_text("<p>原文</p><script>不应发送</script><p hidden>42</p>", encoding="utf-8")
    body = f"""
        <section data-nav="问题"><h2>主问题 42</h2>
        <div data-views><p data-view="甲">主线</p><p data-view="乙">次选路线</p></div>
        <details data-drawer><summary>展开</summary>收起证据{'甲' * 180}docs/order-split/{'乙' * 500}</details></section>
        <script>不应发送</script>"""

    def pack(style):
        doc.write_text(html_pack.template_html("题", body, style), encoding="utf-8")
        subprocess.run([sys.executable, html_pack.__file__, "pack", doc], check=True, capture_output=True)
        return doc.read_bytes()

    report = folder / "test.kit.review.md"
    trace = folder / "trace"
    for cli in ("codex", "agy"):
        exe = folder / cli
        exe.write_text(f"#!{sys.executable}\n" + STUB, encoding="utf-8")
        exe.chmod(0o700)

    def run(codex, agy, expected, order, *args):
        trace.write_text("")
        report.unlink(missing_ok=True)
        env = dict(os.environ, PATH=str(folder), TRACE=str(trace), codex=codex, agy=agy,
                   TECH_DOC_CODEX_MODEL="codex-test", TECH_DOC_AGY_MODEL="agy-test")
        command = [sys.executable, web_review.__file__]
        if codex == "timeout":
            command = [sys.executable, "-c", f"import sys; sys.path.insert(0, {str(SCRIPTS)!r}); "
                       "import web_review; web_review.TIMEOUT=1; sys.exit(web_review.main())"]
        proc = subprocess.run([*command, doc, "--source", source, *args],
                              env=env, text=True, capture_output=True)
        assert proc.returncode == expected, proc
        assert doc.read_bytes() == before
        assert trace.read_text().split() == order.split(), proc
        if expected == 3:
            assert "外审未完成" in proc.stdout and not report.exists()
        else:
            text = report.read_text(encoding="utf-8")
            assert text.count("证据：") == text.count("修改建议：") == 6
            if expected:
                assert "先写答案" in text and "主线优先" in proc.stdout
            else:
                assert "全部 6 项通过" in proc.stdout
        return proc.stdout

    before = pack("neubrutalism")
    run("neubrutalism", "error", 0, "codex")
    before = pack("modern-minimalist")
    run("ok", "error", 0, "codex")
    for mode in ("error", "quota", "partial", "timeout"):
        run(mode, "ok", 0, "codex agy")
    assert "额度" in run("error", "error", 3, "codex agy")
    run("fail", "ok", 1, "codex")
    run("ok", "fail", 1, "agy", "--cli", "agy")
    run("error", "ok", 3, "codex", "--cli", "codex")
    (folder / "codex").unlink()
    run("ok", "ok", 0, "agy")
    (folder / "agy").unlink()
    assert "命令不存在" in run("ok", "ok", 3, "")
    print("PASS  材料截断、风格说明与判据、只读、模型覆盖、CLI 回退、无效回执与逐项结论")


test_material()
with tempfile.TemporaryDirectory() as tmp:
    test(Path(tmp))

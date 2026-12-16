"""PATH 只含临时桩，任何分支都无法调用用户的 CLI；截图函数打桩，不起浏览器。"""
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
    assert args[:8] == ["exec", "-s", "read-only", "--skip-git-repo-check", "-m", "codex-test", "-o", args[7]]
    prompt, flag, images = args[8], args[9], args[10:]
    assert flag == "-i" and len(images) == 4 and all(Path(x).is_absolute() and Path(x).is_file() for x in images)
    assert not prompt.startswith("工具限制")
else:
    assert args[:6] == ["--mode", "plan", "--sandbox", "--disable-slash-commands", "--output-format", "json"]
    assert args[args.index("--model")+1] == "agy-test"
    assert args[args.index("--print-timeout")+1] == ("1s" if os.getenv("codex") == "timeout" else "1800s")
    prompt = next(arg[8:] for arg in args if arg.startswith("--print="))
    assert prompt.startswith("工具限制：不能运行任何 shell 命令。只用读文件 / 看图片的工具。")
    images = [line.split("：", 1)[1] for line in prompt.splitlines() if line.startswith("- ") and line.endswith(".png")]
    assert len(images) == 4 and all(Path(x).is_file() for x in images)
assert "只读" in prompt and "主线与收起边界" in prompt and "可用性" in prompt
assert "读者：运维组长" in prompt and "阅读时间：7 分钟" in prompt
rules, payload = prompt.split("审查材料（JSON）：\n", 1)
data = json.loads(payload)
mark = "〔材料截断，非页面内容〕"
assert mark in rules and "不得据此" in rules
drawer = next(item["摘要"] for item in data["页"][0]["收起内容"] if item["类型"] == "抽屉")
assert "docs/order-split/" in drawer and drawer.endswith("\n" + mark)
if mode == "neubrutalism":
    assert data["风格"] == "neubrutalism"
    assert data["风格说明"] == "明黄底上叠着珊瑚红与薄荷色块，硬阴影突出层次。"
    assert "不因风格本身的底色或配色判不通过" in rules
else:
    assert data["风格"] == "modern-minimalist" and "不因风格本身的底色或配色判不通过" not in rules
first = data["页"][0]
assert first["slug"] == "q" and first["标题"] == "主问题" and "主线" in first["默认可见"]
assert "收起证据" not in first["默认可见"] and "次选路线" not in first["默认可见"]
assert data["页"][1]["参考页"] is True
assert data["组件清单"]["抽屉"] == 1 and data["原文摘录"] == "原文"
assert "数字 42" in str(data["pack 警告"]) and "不应发送" not in prompt
rows = [{"编号":i, "结论":"通过", "证据":"截图 1 主线可见", "建议":"无需修改"} for i in range(1,7)]
if mode == "fail":
    rows[1].update(结论="不通过", 建议="补本页目录")
if mode == "partial":
    rows.pop()
answer = json.dumps(rows) if mode != "quota" else "usage limit reached"
if cli == "codex":
    Path(args[args.index("-o")+1]).write_text(answer)
else:
    print(json.dumps({"response":answer}))
'''

# 截图打桩：写四张假图，或模拟 Playwright 不可用。
FAKE = """
import os, sys
sys.path.insert(0, {scripts!r})
import web_review
def fake(html, out_dir):
    if os.getenv("SHOTS") == "none":
        raise web_review.Unavailable("截图不可用：未安装 playwright")
    out_dir.mkdir(parents=True, exist_ok=True)
    shots = []
    for i, name in enumerate(("page1", "search", "drawer", "dark"), 1):
        path = out_dir / f"desktop-{{i:02d}}-{{name}}.png"
        path.write_bytes(b"png")
        shots.append((name, path))
    return shots
web_review.shoot = fake
web_review.TIMEOUT = int(os.getenv("REVIEW_TIMEOUT", "1800"))
sys.exit(web_review.main())
"""


def test_material():
    assert web_review.clip("原文", 2) == "原文"
    raw = html_pack.template_html("题", '<article data-page="a" data-title="甲"><p>正文</p></article>')
    data = web_review.material(raw, "源" * 4001)
    assert data["原文摘录"].endswith("〔材料截断，非页面内容〕") and data["读者"] == "未写明"
    for style_id in web_review.STYLE_IDS:
        assert web_review.style_description(style_id), style_id
    assert len(web_review.CHECKLIST) == 6


def test(folder):
    doc = folder / "test.kit.html"
    source = folder / "source.html"
    source.write_text("<p>原文</p><script>不应发送</script><p hidden>42</p>", encoding="utf-8")
    body = f"""<article data-page="q" data-title="主问题"><section><h2>为什么 42</h2><svg></svg>
        <div data-views><p data-view="甲">主线</p><p data-view="乙">次选路线</p></div>
        <details data-drawer><summary>展开</summary>收起证据{'甲' * 120}docs/order-split/{'乙' * 300}</details>
        </section></article><article data-page="ref" data-title="术语" data-ref><p>词</p></article>
        <script>不应发送</script>"""

    def pack(style):
        doc.write_text(html_pack.template_html("题", body, style, 7, "运维组长"), encoding="utf-8")
        subprocess.run([sys.executable, html_pack.__file__, "pack", doc], check=True, capture_output=True)
        return doc.read_bytes()

    report = folder / "test.kit.review.md"
    shots = folder / "test.kit.review"
    trace = folder / "trace"
    for cli in ("codex", "agy"):
        exe = folder / cli
        exe.write_text(f"#!{sys.executable}\n" + STUB, encoding="utf-8")
        exe.chmod(0o700)

    def run(codex, agy, expected, order, *args, shots_mode="ok"):
        trace.write_text("")
        report.unlink(missing_ok=True)
        env = dict(os.environ, PATH=str(folder), TRACE=str(trace), codex=codex, agy=agy, SHOTS=shots_mode,
                   TECH_DOC_CODEX_MODEL="codex-test", TECH_DOC_AGY_MODEL="agy-test",
                   REVIEW_TIMEOUT="1" if codex == "timeout" else "1800")
        command = [sys.executable, "-c", FAKE.format(scripts=str(SCRIPTS))]
        proc = subprocess.run([*command, doc, "--source", source, *args], env=env, text=True, capture_output=True)
        assert proc.returncode == expected, proc
        assert doc.read_bytes() == before
        assert trace.read_text().split() == order.split(), proc
        if expected == 3:
            assert "外审未完成" in proc.stdout and not report.exists()
        else:
            text = report.read_text(encoding="utf-8")
            assert text.count("证据：") == text.count("建议：") == 6 and "desktop-01-page1.png" in text
            assert shots.is_dir()
            if expected:
                assert "补本页目录" in text and "导航与定位" in proc.stdout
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
    assert "playwright" in run("ok", "ok", 3, "", shots_mode="none")
    (folder / "codex").unlink()
    run("ok", "ok", 0, "agy")
    (folder / "agy").unlink()
    assert "命令不存在" in run("ok", "ok", 3, "")
    print("PASS  截图打桩、codex 与 agy 参数形态、读者与阅读时间、CLI 回退、Playwright 不可用退出 3、逐项结论")


test_material()
with tempfile.TemporaryDirectory() as tmp:
    test(Path(tmp))

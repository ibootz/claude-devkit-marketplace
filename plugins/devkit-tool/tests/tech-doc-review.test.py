"""PATH 只含临时桩，任何分支都无法调用用户的 CLI；截图函数打桩，不起浏览器。"""
import json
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
if mode == "auth":
    sys.exit("https://x/?state=a429b Error: authentication timed out.")
if mode == "model":
    sys.exit("error: invalid model selection: model x is not recognized as a known model")
if mode == "timeout":
    time.sleep(4)
args = sys.argv[1:]
if cli == "codex":
    assert args[:8] == ["exec", "-s", "read-only", "--skip-git-repo-check", "-m", "codex-test", "-o", args[7]]
    prompt, flag, images = args[8], args[9], args[10:]
    assert flag == "-i" and len(images) == 4 and all(Path(x).is_absolute() and Path(x).is_file() for x in images)
    assert not prompt.startswith("工具限制")
elif cli in ("claude", "omp"):
    prompt = args[-1]
    assert not prompt.startswith("工具限制")
    if cli == "claude":
        assert args[args.index("--tools")+1] == "Read" and "disableAllHooks" in args[args.index("--settings")+1]
        assert args[args.index("--model")+1] == "claude-cfg" and "CLAUDECODE" not in os.environ
    else:
        assert args[:5] == ["-p", "--no-session", "--no-tools", "--tools", "read"] and "--model" not in args
        assert args[args.index("--thinking")+1] == "low"
else:
    assert args[:6] == ["--mode", "plan", "--sandbox", "--disable-slash-commands", "--output-format", "json"]
    assert args[args.index("--model")+1] == "agy-test"
    assert args[args.index("--print-timeout")+1] == ("1s" if os.getenv("codex") == "timeout" else "1800s")
    prompt = next(arg[8:] for arg in args if arg.startswith("--print="))
    assert prompt.startswith("工具限制：不能运行任何 shell 命令。只用读文件 / 看图片的工具。")
    images = [line.split("：", 1)[1] for line in prompt.splitlines() if line.startswith("- ") and line.endswith(".png")]
    assert len(images) == 4 and all(Path(x).is_file() for x in images)
assert "只读" in prompt and "主线与收起边界" in prompt and "可用性" in prompt
assert "未能核实" in prompt and "不得判不通过" in prompt and '"归属":"外壳"' in prompt
assert "影响拍板的风险摘要" in prompt and "风险清单收进" not in prompt
assert "待拍板项超过 5 条" in prompt and "点阶段名切换" in prompt, "规则与外审口径一致：拍板项取舍、阶段条提示"
assert "默认「适应全图」" in prompt and "data-wide" in prompt, "图库默认态与超宽图不判字小"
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
assert data["组件清单"]["抽屉"] == 1 and data["原文开头"] == "原文" and "原文摘录" not in data
assert "数字 42" in str(data["pack 警告"]) and "不应发送" not in prompt
rows = [{"编号":i, "结论":"通过", "证据":"截图 1 主线可见", "建议":"无需修改"} for i in range(1,7)]
if mode in ("fail", "shell", "mixed", "noowner"):
    rows[1].update(结论="不通过", 建议="补本页目录")
    if mode != "noowner":
        rows[1]["归属"] = "稿件" if mode == "fail" else "外壳"
if mode == "mixed":
    rows[5].update(结论="不通过", 归属="稿件", 建议="改图")
if mode == "partial":
    rows.pop()
answer = json.dumps(rows) if mode != "quota" else "usage limit reached"
if cli == "codex":
    Path(args[args.index("-o")+1]).write_text(answer)
elif cli in ("claude", "omp"):
    print(answer)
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
    data = web_review.material(raw, "源" * (web_review.SOURCE_HEAD + 1))
    assert data["原文开头"].endswith("〔材料截断，非页面内容〕") and data["读者"] == "未写明"
    soup = web_review.BeautifulSoup(html_pack.template_html("题", '<article data-page="a"><h2>为什么？</h2>'
        '<figure><svg></svg></figure></article><article data-page="b"><details><h2>收起</h2></details>'
        '<h2>订单拆分怎么做？</h2></article>'), "html.parser")
    assert web_review.search_word(soup, ["a", "b"]) == "订单拆分", "查询词取第二页首个不在折叠里的 h2"
    assert web_review.figure_page(soup, ["a", "b"]) == "a"
    wide = web_review.material(html_pack.template_html("题", '<article data-page="a"><h2>图</h2>'
        '<figure data-wide><svg aria-label="全景"></svg></figure><figure><svg aria-label="分图"></svg></figure></article>'), None)
    shown = wide["页"][0]["默认可见"]
    assert "超宽图（作者已标 data-wide）：全景" in shown and "图：分图" in shown, "豁免对得上具体的图"
    assert wide["组件清单"]["超宽图（作者已标 data-wide）"] == 1
    for style_id in web_review.STYLE_IDS:
        assert web_review.style_description(style_id), style_id
    assert len(web_review.CHECKLIST) == 6
    twin = SCRIPTS.parents[3] / "devkit-second-opinion/skills/second-opinion/scripts/reviewers_config.py"
    if twin.is_file():  # 单独安装本插件时没有另一份
        assert twin.read_bytes() == (SCRIPTS / "reviewers_config.py").read_bytes(), "两份 reviewers_config.py 要逐字一致"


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
    cfg = folder / "reviewers.json"
    for cli in ("codex", "agy", "omp", "claude"):
        exe = folder / cli
        exe.write_text(f"#!{sys.executable}\n" + STUB, encoding="utf-8")
        exe.chmod(0o700)

    def run(codex, agy, expected, order, *args, shots_mode="ok", omp="ok", claude="ok", reviewers=("codex", "agy")):
        cfg.write_text(json.dumps({"reviewers": reviewers, "models": {"claude": "claude-cfg"}, "efforts": {"omp": "low"}}))
        trace.write_text("")
        report.unlink(missing_ok=True)
        env = dict(os.environ, PATH=str(folder), TRACE=str(trace), codex=codex, agy=agy, omp=omp, claude=claude,
                   CLAUDECODE="1", DEVKIT_REVIEWERS_CONFIG=str(cfg), SHOTS=shots_mode,
                   TECH_DOC_CODEX_MODEL="codex-test", TECH_DOC_AGY_MODEL="agy-test",
                   REVIEW_TIMEOUT="1" if codex == "timeout" else "1800")
        command = [sys.executable, "-c", FAKE.format(scripts=str(SCRIPTS))]
        proc = subprocess.run([*command, doc, "--source", source, *args], env=env, text=True, capture_output=True)
        assert proc.returncode == expected, proc
        assert doc.read_bytes() == before
        assert trace.read_text().split() == order.split(), proc
        if expected == 3:
            assert "外审未完成｜退出码 3" in proc.stdout and not report.exists()
        else:
            text = report.read_text(encoding="utf-8")
            assert text.count("证据：") == text.count("建议：") == 6 and "desktop-01-page1.png" in text
            assert ("审稿方：" + order.split()[-1] + "（") in text, "回执记录实际审稿方"
            assert "非终审" not in proc.stdout and "补一轮" not in text, "只审一轮：不要求 codex 补审"
            assert f"退出码 {expected}" in text.splitlines()[2] and f"退出码 {expected}" in proc.stdout, "退出码落盘"
            assert "逐条列给用户" in proc.stdout if expected else "全部通过" in proc.stdout
            assert shots.is_dir()
            if expected:
                assert "补本页目录" in text and "导航与定位" in proc.stdout
                assert ("导航与定位（外壳）" in proc.stdout) == (codex in ("shell", "mixed"))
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
    run("shell", "ok", 4, "codex")       # 只有外壳项不通过：退出 4，不算通过
    run("mixed", "ok", 1, "codex")       # 外壳与稿件都有：按稿件退出 1
    run("noowner", "ok", 1, "codex")     # 漏标归属按稿件算
    run("ok", "fail", 1, "agy", "--cli", "agy")
    run("error", "ok", 3, "codex", "--cli", "codex")
    assert "playwright" in run("ok", "ok", 3, "", shots_mode="none")
    run("ok", "ok", 0, "omp", reviewers=("omp", "codex"))          # 顺序由配置定，停用的不调
    run("ok", "ok", 0, "claude", reviewers=("claude",))
    out = run("ok", "auth", 0, "agy omp", reviewers=("agy", "omp"))
    out = run("ok", "auth", 3, "agy", reviewers=("agy",))
    assert "登录失效或订阅不可用" in out and str(cfg) in out and "额度" not in out, "登录地址里的 429 不误判成限流"
    assert "模型不可用" in run("ok", "model", 3, "agy", reviewers=("agy",))
    cfg.write_text('{"reviewers": ["gemini"]}')
    bad = subprocess.run([sys.executable, web_review.__file__, doc], text=True, capture_output=True,
                         env=dict(os.environ, DEVKIT_REVIEWERS_CONFIG=str(cfg)))
    assert bad.returncode == 2 and "只能取" in bad.stderr, bad
    (folder / "codex").unlink()
    run("ok", "ok", 0, "agy")
    (folder / "agy").unlink()
    assert "命令不存在" in run("ok", "ok", 3, "")
    print("PASS  截图打桩、codex 与 agy 参数形态、读者与阅读时间、CLI 回退、Playwright 不可用退出 3、逐项结论")
    print("PASS  不通过项分稿件/外壳：只有外壳退出 4、漏标按稿件；回执记审稿方与退出码；只审一轮、无补审")


test_material()
with tempfile.TemporaryDirectory() as tmp:
    test(Path(tmp))

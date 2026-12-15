"""读本（views/reader.html）的内联样式与脚本（02 §19）。

排版参照 devkit-tool tech-doc 的 doc-template.html 重写：左侧常驻目录、900px 版心、表格与代码块可横向滚动；
另加封面、数据卡片、状态徽标、引用标签、强度标记与条目卡片。窄屏（≤960px）目录收进可展开的「目录」块。
不引外部 CSS、JS、字体；离线双击即开。
"""

CSS = r"""
*{box-sizing:border-box}html{scroll-behavior:smooth;-webkit-text-size-adjust:100%}
:root{--bg:#fbfbfa;--paper:#fff;--fg:#2f3437;--muted:#7d838c;--line:#ebebe8;--code:#f5f4f1;--link:#2266cc;
--accent:#2266cc;--soft:#eef3fb;--warn:#b35c00;--ok:#2b7a3d;--bad:#b42318}
body{margin:0;background:var(--bg);color:var(--fg);font-size:16px;line-height:1.8;
font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC",sans-serif;
-webkit-font-smoothing:antialiased}
a{color:var(--link);text-decoration:none}a:hover{text-decoration:underline}
.layout{display:flex;align-items:flex-start;gap:48px;padding-right:40px}
nav.toc{flex:0 0 260px;position:sticky;top:0;height:100vh;overflow:auto;padding:36px 18px 24px 26px;
border-right:1px solid var(--line);background:var(--paper)}
nav.toc summary{list-style:none;cursor:pointer;font-size:12px;font-weight:700;letter-spacing:.1em;color:var(--muted);margin-bottom:10px}
nav.toc summary::-webkit-details-marker{display:none}
nav.toc ul{list-style:none;margin:0;padding:0}
nav.toc a{display:block;color:var(--muted);padding:3px 0;font-size:13.5px;line-height:1.5}
nav.toc a:hover{color:var(--link);text-decoration:none}
nav.toc .l2>a{color:var(--fg);font-weight:600;margin-top:10px}
nav.toc .l3>a{padding-left:14px}
nav.toc .num{display:inline-block;min-width:1.9em;color:#a3a8b0;font-variant-numeric:tabular-nums}
main{flex:0 1 920px;min-width:0;margin:0 auto;padding:40px 0 120px}
h1,h2,h3,h4,h5,h6{scroll-margin-top:16px;line-height:1.35}
h2{font-size:1.55em;font-weight:700;margin:2.6em 0 .8em;padding-bottom:.35em;border-bottom:1px solid var(--line)}
h3{font-size:1.25em;font-weight:650;margin:2em 0 .6em}
h4{font-size:1.08em;font-weight:650;margin:1.7em 0 .5em}
h5,h6{font-size:1em;font-weight:650;margin:1.4em 0 .4em;color:#4a4f55}
p{margin:.7em 0}
strong{font-weight:650;color:#1f2328}
code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.86em;background:var(--code);
color:#b0315a;padding:.12em .38em;border-radius:4px;overflow-wrap:anywhere}
pre{background:var(--code);padding:16px 18px;border-radius:8px;overflow-x:auto;line-height:1.6;font-size:13.5px}
pre code{padding:0;background:none;color:inherit;font-size:1em;word-break:normal}
blockquote{margin:16px 0;padding:6px 0 6px 16px;border-left:3px solid #c9ccd1;color:#4a4f55;background:transparent}
blockquote p{margin:.35em 0}
ul,ol{padding-left:1.4em}li{margin:.25em 0}
hr{border:none;border-top:1px solid var(--line);margin:2.6em 0}
.table-wrap{overflow-x:auto;margin:16px 0;-webkit-overflow-scrolling:touch}
table{border-collapse:collapse;font-size:14.5px;min-width:100%}
th,td{padding:8px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-weight:600;color:var(--muted);font-size:13px;border-bottom:1.5px solid #d9d9d6;white-space:nowrap;background:var(--paper)}
tbody tr:hover{background:#f7f9fc}
figure{margin:24px 0;text-align:center}
figure img{max-width:100%;height:auto;border-radius:8px;border:1px solid var(--line);background:#fff}
figcaption{font-size:13px;color:var(--muted);margin-top:8px}
.missing-img{border:1.5px dashed #e0a458;background:#fff8ef;color:var(--warn);border-radius:8px;padding:14px 16px;font-size:14px;text-align:left}
/* 封面 */
.cover{background:linear-gradient(135deg,#f3f7fd 0%,#fdfcf8 100%);border:1px solid var(--line);border-radius:14px;padding:34px 34px 26px;margin-bottom:28px}
.cover .kicker{font-size:12.5px;letter-spacing:.12em;color:var(--accent);font-weight:700}
.cover h1{font-size:2.2em;line-height:1.25;margin:.25em 0 .5em;letter-spacing:-.01em}
.cover dl{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:6px 16px;margin:0;font-size:14.5px}
.cover dt{color:var(--muted)}.cover dd{margin:0}
.notice{font-size:12.5px;color:var(--muted);margin-top:16px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(128px,1fr));gap:12px;margin:22px 0 4px}
.card{background:var(--paper);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.card b{display:block;font-size:1.6em;line-height:1.2;font-variant-numeric:tabular-nums;color:#1f2328}
.card span{font-size:12.5px;color:var(--muted)}
.card.alert b{color:var(--bad)}
.lead{font-size:1.08em;background:var(--paper);border-left:4px solid var(--accent);padding:12px 18px;border-radius:0 8px 8px 0}
/* 徽标与引用 */
.badge{display:inline-block;font-size:12px;line-height:1.6;padding:0 8px;border-radius:999px;background:#eef0f3;color:#4a4f55;white-space:nowrap;vertical-align:1px;font-weight:500}
.s-探索中{background:#eef0f3;color:#4a4f55}.s-收敛中{background:#fff3dc;color:#8a5300}
.s-可交接{background:#e3f4e6;color:#1f6b33}.s-已交接{background:#dff3f1;color:#0d6b62}
.s-暂缓{background:#efe9fb;color:#5b3fa0}.s-作废{background:#f6e3e1;color:#9b2c22}
.s-已定,.s-已证实,.s-已吸收{background:#e3f4e6;color:#1f6b33}.s-待答,.s-新事项,.s-未验证{background:#fff3dc;color:#8a5300}
.s-被修正,.s-已推翻,.s-条件失效,.s-已撤题{background:#f6e3e1;color:#9b2c22}
a.ref{color:var(--link);border-bottom:1px dashed #9db8e3;text-decoration:none}
a.ref:hover{background:var(--soft);border-bottom-style:solid}
.rt{font-size:.74em;color:#6f87b0;margin-right:2px;letter-spacing:.02em}
sup.cite{font-size:.66em;line-height:0;vertical-align:super;margin:0 1px 0 1px;white-space:nowrap}
sup.cite a{color:var(--link);text-decoration:none;padding:0 1px;border-radius:3px}
sup.cite a:hover{background:#e8f0fd}
sup.cite .cn{margin-left:1px;font-weight:600}
.ref.broken,.local{color:var(--muted);border-bottom:1px dotted #c3c6cb;cursor:help}
.mark{font-size:.76em;padding:0 6px;border-radius:4px;margin-right:3px;font-weight:600;vertical-align:1px;white-space:nowrap}
.m-事实{background:#e3f4e6;color:#1f6b33}.m-假设{background:#fff3dc;color:#8a5300}.m-判断{background:#e8effb;color:#2b5fae}
/* 单元节 */
.unit-head{display:flex;flex-wrap:wrap;align-items:baseline;gap:8px 12px}
h3.unit{font-size:1.4em;margin:2.6em 0 .3em;padding-top:1.4em;border-top:2px solid #e3e6ea}
h3.unit .num{color:#a3a8b0;font-variant-numeric:tabular-nums;margin-right:.4em;font-weight:600}
.unit-meta{font-size:13.5px;color:var(--muted);margin:0 0 1.2em;display:flex;flex-wrap:wrap;gap:4px 14px}
/* 附录条目 */
.entry{background:var(--paper);border:1px solid var(--line);border-radius:10px;padding:14px 18px;margin:14px 0;scroll-margin-top:16px}
.entry:target{border-color:var(--accent);box-shadow:0 0 0 3px #dbe7fa}
.entry-head{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;font-size:13px;color:var(--muted)}
.entry h4{margin:.4em 0 .5em;font-size:1.02em;line-height:1.55}
.entry dl{display:grid;grid-template-columns:minmax(6em,max-content) minmax(0,1fr);gap:4px 14px;margin:0;font-size:14px}
.entry dt{color:var(--muted)}.entry dd{margin:0;min-width:0;overflow-wrap:anywhere}
.entry{min-width:0;overflow-wrap:anywhere}
.entry .rels{font-size:13.5px;margin-top:8px;color:#4a4f55}
.entry details{font-size:13px;margin-top:6px}.entry summary{cursor:pointer;color:var(--muted)}
.muted{color:var(--muted)}.small{font-size:13.5px}
.field-md>:first-child{margin-top:0}.field-md>:last-child{margin-bottom:0}.field-md ul,.field-md ol{margin:.2em 0}
.toplink{position:fixed;right:18px;bottom:18px;background:var(--paper);border:1px solid var(--line);border-radius:999px;
padding:6px 12px;font-size:13px;color:var(--muted);box-shadow:0 2px 8px rgba(0,0,0,.06)}
@media (max-width:960px){
.layout{display:block;padding:0 16px}
nav.toc{position:static;height:auto;max-height:none;border-right:none;border-bottom:1px solid var(--line);padding:14px 4px 10px;background:transparent}
nav.toc summary{font-size:14px;color:var(--fg);margin:0;padding:8px 12px;border:1px solid var(--line);border-radius:8px;background:var(--paper)}
nav.toc details[open] summary{margin-bottom:10px}
main{padding-top:18px}
.cover{padding:22px 18px 18px}.cover h1{font-size:1.6em}
.cover dl{grid-template-columns:minmax(0,1fr);gap:0}.cover dt{margin-top:6px}
.entry dl{grid-template-columns:minmax(0,1fr);gap:0}.entry dt{margin-top:6px}
h3.unit{font-size:1.22em}
}
@media print{nav.toc,.toplink{display:none}body{background:#fff}.layout{display:block;padding:0}main{max-width:none;padding:0}}
"""

JS = r"""
(function(){var d=document.querySelector('nav.toc details');
if(d&&window.matchMedia&&window.matchMedia('(min-width:961px)').matches){d.open=true;}
var links=document.querySelectorAll('nav.toc a');
for(var i=0;i<links.length;i++){links[i].addEventListener('click',function(){
if(window.matchMedia&&!window.matchMedia('(min-width:961px)').matches&&d){d.open=false;}});}})();
"""

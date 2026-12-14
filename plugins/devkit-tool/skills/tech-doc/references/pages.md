# 页型与组件

deck.md 第三步写页时读。每页从下面挑一个页型照抄改字；组件的样式都在模板里（相邻两块之间的间距也是），照抄类名即可，不写行内 `style`、不新增 CSS。

示例内容用的是一个虚构项目（订单库从单机 MySQL 迁到分布式库），只示范形状。

---

## 一、每页的骨架

```html
<section class="slide" data-sec="现状">
  <h2>结论句标题，≤22 字</h2>
  <p class="lead">一句话导语，≤54 字，<b>只加粗一处</b>。</p>
  <!-- 一块视觉：下面页型里的 kpis / grid + card / steps / timeline / table / figure 选一个，最多再配一个小件 -->
  <div class="src">出处：一行小字，写依据从哪来（文档名、数据口径、日期）。</div>
  <aside class="notes"><ul>
    <li>讲这页时要补的话、被追问时的回答、挪下来的细节，2～4 条。</li>
  </ul></aside>
</section>
```

- `data-sec`：本页所属段落名，2～5 个字。翻页模式顶部的段落导航按它出现的先后自动生成；封面不写。
- `.src`、`aside.notes` 可省。`aside.notes` 只在翻页模式按 N 时显示，不占页面。
- 未定、未核实的条目在原处加角标：`<span class="tbd">待定</span>`、`<span class="tbd">未核实</span>`。已证实的不标。

## 二、页型

### 封面

```html
<section class="slide cover">
  <div class="kicker">决策汇报 · 2026-03-02</div>
  <h1>订单库迁到分布式库<br>建议分两期做</h1>
  <p class="sub">一期只迁写入压力最大的两张表，6 周上线；需要您确认人力与停机窗口。</p>
  <p class="meta">讲者：XX　｜　听众：技术负责人<br>完整版：<a href="https://example.com/full-doc">迁移方案全文</a></p>
</section>
```

`h1` 写要决定的事或结论，不写主题词。`.sub` 就是一句话结论。完整版链接写在 `.meta` 里，只放读者打得开的网址。

### 一页结论（决策汇报的第一张正文页，必有）

领导可能只看这一页：结论、三个理由、要他拍板的事，全在这里。

```html
<section class="slide summary" data-sec="结论">
  <h2>一页结论</h2>
  <p class="bluf">建议<b>分两期迁移</b>：一期 6 周先迁两张大表，二期视效果再定。</p>
  <div class="grid3">
    <div class="card"><h3>为什么现在做</h3><p>大促峰值已到单机上限的 <span class="hl">92%</span>，明年翻倍就扛不住。</p></div>
    <div class="card"><h3>为什么分两期</h3><p>两张表占写入量的 <span class="hl">80%</span>，先迁它们风险小、见效快。</p></div>
    <div class="card"><h3>代价</h3><p>一期 <span class="hl">3 人 × 6 周</span>，凌晨停写 30 分钟一次。</p></div>
  </div>
  <div class="ask">
    <h3>需要您拍板</h3>
    <ol><li>同意分两期，一期 4 月底上线？</li><li>从支付组借 1 人 6 周？</li></ol>
  </div>
</section>
```

没有要拍板的事时，`.ask` 换成「下一步」三条。

### 数字页：用几个数说明现状

```html
<section class="slide" data-sec="现状">
  <h2>单机已经快扛不住</h2>
  <p class="lead">去年大促峰值写入是今年日常的 <b>3.4 倍</b>，离单机上限只剩 8%。</p>
  <div class="kpis">
    <div class="kpi rose"><div class="num">92<small>%</small></div><div class="label">大促峰值占单机写入上限</div></div>
    <div class="kpi"><div class="num">2<small>张表</small></div><div class="label">占全部写入的 80%</div></div>
    <div class="kpi amber"><div class="num">4<small>次</small></div><div class="label">近半年因写入超时降级</div></div>
  </div>
  <div class="src">出处：监控平台 2025-11 大促峰值；写入占比按 2026-01 全月统计。</div>
</section>
```

3～4 个数为宜。每个数带单位和参照（「占上限 92%」好过「92%」）。颜色只表达好坏：`rose` 坏、`green` 好、`amber` 需关注，中性数字不加颜色类。

### 三点并列：原因、原则、发现

```html
<div class="grid3">
  <div class="card blue"><div class="idx">1</div><h3>写入集中</h3><p>两张表占 80%，迁它们就解决大半压力。</p></div>
  <div class="card green"><div class="idx">2</div><h3>读写已分离</h3><p>读请求早走只读库，迁移不碰查询链路。</p></div>
  <div class="card amber"><div class="idx">3</div><h3>停写窗口短</h3><p>按双写方案，切换时只停写 30 分钟。</p></div>
</div>
```

两点用 `grid2`，四点用 `grid4`。一张卡片最多 4 条要点（`<ul><li>`），每条 ≤32 字。

### 方案对比

卡片版（2～3 个方案，各自要说的话长短相近时）：

```html
<div class="grid3">
  <div class="card"><h3>A　整库一次迁完</h3><ul><li>3 个月，6 人</li><li>停写 4 小时</li><li><span class="no">回退要整库回灌</span></li></ul></div>
  <div class="card rec"><h3>B　分两期</h3><ul><li>一期 6 周，3 人</li><li>每次停写 30 分钟</li><li><span class="yes">一期失败只回退两张表</span></li></ul></div>
  <div class="card"><h3>C　先不迁、扩容单机</h3><ul><li>2 周，1 人</li><li>只撑到明年大促前</li></ul></div>
</div>
```

表格版（比的维度一样、要逐项横着比时）：

```html
<table class="t">
  <tr><th>　</th><th>A 一次迁完</th><th class="rec">B 分两期</th><th>C 扩容单机</th></tr>
  <tr><td>人力与工期</td><td>6 人 × 3 月</td><td class="rec">3 人 × 6 周</td><td>1 人 × 2 周</td></tr>
  <tr><td>停写</td><td>4 小时</td><td class="rec">每次 30 分钟</td><td>无</td></tr>
  <tr><td>出问题怎么回退</td><td><span class="no">整库回灌</span></td><td class="rec"><span class="yes">只回退两张表</span></td><td>不涉及</td></tr>
</table>
```

推荐项用 `.card.rec` 或 `th.rec` / `td.rec` 标出，模板自动加「推荐」角标。表格 ≤6 行、≤5 列。

### 流程或阶段：从现在到目标

```html
<ol class="steps">
  <li class="on"><b>双写</b><span>新旧库同时写，2 周</span></li>
  <li><b>比对</b><span>每天对账，差异归零</span></li>
  <li><b>切读</b><span>读流量逐步切到新库</span></li>
  <li><b>停旧库</b><span>保留 30 天只读</span></li>
</ol>
```

`li.on` 标当前所在步，`li.warn` 标有风险的步，`li.bad` 标卡住的步。3～6 步。步骤之间有分支、回退或多方协作时不用它，改用 svg-diagram 出图（见「图页」）。

### 时间线与代价

```html
<div class="kpis">
  <div class="kpi"><div class="num">18<small>人周</small></div><div class="label">一期总投入（3 人 × 6 周）</div></div>
  <div class="kpi green"><div class="num">4/30</div><div class="label">一期上线</div></div>
</div>
<ol class="timeline">
  <li class="done"><span class="date">03-16</span><span class="what">开工，双写上线</span></li>
  <li><span class="date">04-03</span><span class="what">对账差异归零</span></li>
  <li class="risk"><span class="date">04-20</span><span class="what">切读（撞上月结）<span class="tbd">待定</span></span></li>
  <li><span class="date">04-30</span><span class="what">一期上线</span></li>
</ol>
```

`li.done` 已完成、`li.risk` 有风险。4～6 个节点。

### 风险与待定

```html
<div class="grid2">
  <div class="card amber"><h3>还没定 <span class="tbd">待定</span></h3><ul>
    <li><b>停写窗口</b>：凌晨 2 点还是 4 点，等业务方回复</li>
    <li><b>借调人选</b>：支付组还没给名字</li>
  </ul></div>
  <div class="card rose"><h3>风险与应对</h3><ul>
    <li><b>对账不归零</b> → 延后切读，不压缩比对期</li>
    <li><b>月结撞切读</b> → 切读挪到月结后两天</li>
  </ul></div>
</div>
```

风险写成「风险 → 应对」一行一条。

### 要拍板与下一步

```html
<section class="slide" data-sec="拍板">
  <h2>需要您拍板的两件事</h2>
  <p class="lead">两件都定了，<b>3 月 16 日</b>就能开工。</p>
  <div class="ask"><h3>需要您拍板</h3><ol>
    <li>同意方案 B 分两期，一期 4 月底上线？（推荐；不同意则按 A，工期 3 个月）</li>
    <li>从支付组借 1 人 6 周？（不借则一期顺延 3 周）</li>
  </ol></div>
  <table class="t">
    <tr><th>时间</th><th>做什么</th><th>谁</th></tr>
    <tr><td>本周</td><td>和业务方定停写窗口</td><td>XX</td></tr>
    <tr><td>03-16</td><td>开工，双写上线</td><td>迁移小组</td></tr>
  </table>
</section>
```

材料里有推荐和后果时，每个问题写清「推荐什么」和「不同意会怎样」，让领导能直接答是或否；材料里没有的不补，写「（原文未给推荐）」。

### 图页：多方关系、时序、甘特

4 方及以上之间的调用或数据流、带分支的流程、排期甘特图，交给 `devkit-readable:svg-diagram` 画（args 以「图型已定：<图型>」开头；传 `--inline --tokens <简报 HTML>`，样式跟随模板令牌，内联 SVG），再引进来：

```html
<section class="slide" data-sec="方案">
  <h2>迁移期间新旧库同时写</h2>
  <p class="lead">业务照常写旧库，<b>同步组件</b>把每条写入复制到新库，对账服务每天比一次。</p>
  <figure class="fig"><img src="/tmp/tech-doc-deck/订单库迁移/figures/01-dual-write.svg" alt="双写期间的数据流"></figure>
</section>
```

为幻灯片出图的要求（svg-diagram 的 JSON 里照这几条写）：

- 方框 ≤6 个，每个 `title` 几个字、`desc` 一行；图里的字也是给领导看的，写业务说法。
- 画面按横向 16:9 排：内容区约 1136 × 450 像素，图渲染宽度 ≤1600 像素，否则缩进页面后字小于 10 像素。
- `src` 指向本地 SVG，`html_pack.py pack` 会内联图并保留图源。打包后在实际播放尺寸检查图中文字和箭头。
- 内联 SVG 的缩放比为渲染宽度除以 `viewBox` 宽度。图内文字不计入正文预算。
- 图的原始高度不超过约 750 像素：图区最高 450 像素，缩到 60% 以下字就太小。
- 图放不下或字太小：拆成两张，或正文页放简化版、附页放完整版。

### 附页

```html
<section class="slide appendix" data-sec="附页">
  <h2>附页 A1　全量表：12 张表的迁移顺序</h2>
  <table class="t">…</table>
  <div class="src">对应第 4 页。</div>
</section>
```

附页只查溢出，不受每页预算约束；仍然一页一个主题，放不下就拆成 A1、A2。

## 三、小件

| 写法 | 效果 | 用在 |
|---|---|---|
| `<span class="tbd">待定</span>` | 待定角标（取 `--chart-4` 令牌） | 未定、未核实、等别人回复的条目 |
| `<span class="hl">92%</span>`，`hl rose` / `hl green` / `hl amber` | 加粗着色的关键词 | 卡片与表格里的关键数字，每张卡片至多一处 |
| `<span class="yes">…</span>` / `<span class="no">…</span>` | 正向 / 警示加粗（取 `--chart-3` / `--destructive` 令牌） | 对比里的优劣 |
| `<span class="tag blue">一期</span>` | 小色块标签 | 分期、负责组等分类 |
| `<div class="quote">原话<small>出处</small></div>` | 引文条 | 必须引用原话的规则、领导或客户的原话 |

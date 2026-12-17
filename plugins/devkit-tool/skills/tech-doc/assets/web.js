// 文档站外壳：正文按 article[data-page] 分页，导航、目录、搜索、批注都在运行时生成。
// 正文始终留在 HTML 里；禁用脚本时各页顺序可读。抽屉借用原节点，关闭时放回原位。
(() => {
  const $ = (s, root = document) => root.querySelector(s);
  const all = (s, root = document) => Array.from(root.querySelectorAll(s));
  const html = document.documentElement;
  html.classList.add('js', 'enhanced');
  const main = $('main');
  const header = $('header.site');
  const docTitle = ($('.brand')?.textContent || document.title).trim();
  const clean = t => (t || '').replace(/\s+/g, ' ').trim();
  const esc = t => t.replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'})[c]);
  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* 隐私模式下不保存 */ } },
  };
  const toastBox = $('.toast');
  let toastTimer;
  function toast(text) {
    toastBox.textContent = text;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toastBox.textContent = ''; }, 2400);
  }
  function copyText(text, done) {
    const fallback = () => {
      const t = document.createElement('textarea');
      t.value = text; t.style.position = 'fixed'; t.style.opacity = '0';
      document.body.append(t); t.select();
      try { document.execCommand('copy'); toast(done); } catch (e) { toast('复制失败，请手动选中复制'); }
      t.remove();
    };
    if (navigator.clipboard?.writeText) navigator.clipboard.writeText(text).then(() => toast(done), fallback);
    else fallback();
  }

  // ---------- 页面模型 ----------
  let articles = all(':scope > article[data-page]', main);
  if (!articles.length) {
    // 未经 pack 的旧稿：整个 main 当作一页。
    const a = document.createElement('article');
    a.dataset.page = 'main';
    a.dataset.title = docTitle;
    a.append(...main.childNodes);
    main.append(a);
    articles = [a];
  }
  const used = new Set(all('[id]').map(e => e.id));
  const slugify = t => clean(t).toLowerCase().replace(/[^\p{L}\p{N}_-]+/gu, '-').replace(/^-+|-+$/g, '') || 'section';
  function ensureId(el, base) {
    if (el.id) return el.id;
    let id = slugify(base), n = 2;
    while (used.has(id)) id = slugify(base) + '-' + n++;
    used.add(id);
    el.id = id;
    return id;
  }
  const pages = articles.map((el, i) => {
    const slug = el.dataset.page;
    if (!el.id) el.id = slug;
    let head = $(':scope > .page-head', el);
    const title = el.dataset.title || clean($('h1', el)?.textContent) || clean($('h2', el)?.textContent) || slug;
    if (!head) {
      head = document.createElement('header');
      head.className = 'page-head';
      head.innerHTML = '<div class="head-row"><h1></h1></div>';
      $('h1', head).textContent = title;
      el.prepend(head);
    }
    return {el, slug, title, i, tab: el.dataset.tab || '', group: el.dataset.group || '',
            ref: el.hasAttribute('data-ref'), head};
  });
  const bySlug = new Map(pages.map(p => [p.slug, p]));
  const tabs = [...new Set(pages.map(p => p.tab))];
  const tabName = t => t || '正文';
  html.classList.toggle('single', pages.length === 1);
  html.classList.toggle('one-tab', tabs.length <= 1);
  const pageOf = el => { const a = el?.closest?.('main > article[data-page]'); return a && pages.find(p => p.el === a); };

  // ---------- 页头：复制本页、折叠目录 ----------
  const chevron = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m6 8 4 4 4-4"/></svg>';
  const copyIcon = '<svg viewBox="0 0 20 20" aria-hidden="true"><rect x="6.5" y="6.5" width="10" height="11" rx="2"/><path d="M13.5 6.5V4.5a2 2 0 0 0-2-2h-6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h1"/></svg>';
  for (const p of pages) {
    const row = $('.head-row', p.head) || p.head;
    const box = document.createElement('div');
    box.className = 'copy';
    box.innerHTML = `<button type="button" data-copy-md>${copyIcon}复制本页</button>` +
      `<button type="button" aria-label="更多复制方式" aria-haspopup="menu" aria-expanded="false" data-copy-menu>${chevron}</button>` +
      '<div class="menu" role="menu" hidden><button type="button" role="menuitem" data-copy-md>复制本页（Markdown）</button>' +
      '<button type="button" role="menuitem" data-copy-ask-page>复制为提问（带进 Claude Code）</button></div>';
    row.append(box);
    const mini = document.createElement('details');
    mini.className = 'otp-mini';
    mini.innerHTML = '<summary>本页目录</summary><div></div>';
    p.head.append(mini);
    p.mini = mini;
  }

  const isOutline = h => !h.closest('.page-head,details,[data-view],dialog,figure,.cards,.flow');
  function headsOf(p) {
    return all('h2,h3', p.el).filter(isOutline).map(h => (ensureId(h, h.textContent), h));
  }
  // 摘要行、表格行、卡片等由几段并排的文字组成，子节点之间补空格。
  const blockText = el => el.matches('summary,tr,.callout,.cards>*,.flow>li,dt')
    ? Array.from(el.childNodes).map(n => clean(n.textContent)).filter(Boolean).join(' ')
    : clean(el.textContent);
  function toMd(node) {
    // 粗粒度 Markdown：标题、段落、列表、表格、代码、提示块、图注。
    const out = [];
    const walk = el => {
      for (const n of el.childNodes) {
        if (n.nodeType !== 1) continue;
        const tag = n.localName;
        if (n.matches('.page-head,.copy,.otp-mini,script,style,svg,.seg,.track,.track-hint,.fig-hint')) continue;
        if (/^h[1-6]$/.test(tag)) out.push('#'.repeat(Math.min(+tag[1], 6)) + ' ' + clean(n.textContent));
        else if (tag === 'p' || tag === 'figcaption') out.push(clean(n.textContent));
        else if (tag === 'ul' || tag === 'ol') all(':scope > li', n).forEach((li, i) => out.push((tag === 'ol' ? (i + 1) + '. ' : '- ') + clean(li.textContent)));
        else if (tag === 'pre') out.push('```\n' + n.textContent.replace(/\n$/, '') + '\n```');
        else if (tag === 'table') all('tr', n).forEach((tr, i) => {
          out.push('| ' + all('th,td', tr).map(c => clean(c.textContent)).join(' | ') + ' |');
          if (i === 0) out.push('|' + all('th,td', tr).map(() => ' --- |').join(''));
        });
        else if (n.matches('.callout,blockquote')) out.push('> ' + blockText(n));
        else if (tag === 'details') { { const s = $('summary', n); if (s) out.push('**' + blockText(s) + '**'); } walk(n); }
        else if (tag === 'img') out.push(`[图：${n.alt || ''}]`);
        else walk(n);
      }
    };
    walk(node);
    return out.filter(Boolean).join('\n\n');
  }
  const pageMd = p => `# ${p.title}\n\n` + toMd(p.el);
  function pageAsk(p) {
    return `## 关于《${docTitle}》的提问\n\n- 页面：${p.title}\n\n以下是该页内容：\n\n` +
      pageMd(p).split('\n').map(l => '> ' + l).join('\n') + '\n\n我的问题：\n';
  }

  // ---------- 导航生成 ----------
  const tabsNav = $('.tabs'), side = $('.side'), otp = $('.otp'), pager = $('.pager'), trail = $('.trail');
  const firstOf = tab => pages.find(p => p.tab === tab);
  function groupsHtml(tab, cur) {
    const groups = [];
    for (const p of pages.filter(x => x.tab === tab)) {
      let g = groups.at(-1);
      if (!g || g.name !== p.group) groups.push(g = {name: p.group, items: []});
      g.items.push(p);
    }
    return groups.map(g => '<div class="group">' + (g.name ? `<span class="gname">${esc(g.name)}</span>` : '') +
      g.items.map(p => `<a href="#${encodeURIComponent(p.slug)}"${p === cur ? ' aria-current="page"' : ''}>${esc(p.title)}</a>`).join('') +
      '</div>').join('');
  }
  let current = null, heads = [];
  function render(p) {
    tabsNav.innerHTML = tabs.map(t => `<a href="#${encodeURIComponent(firstOf(t).slug)}"${t === p.tab ? ' aria-current="true"' : ''}>${esc(tabName(t))}</a>`).join('');
    side.innerHTML = groupsHtml(p.tab, p);
    trail.innerHTML = (tabs.length > 1 ? `<span>${esc(tabName(p.tab))}</span><span class="sep" aria-hidden="true">›</span>` : '') + `<span>${esc(p.title)}</span>`;
    const prev = pages[p.i - 1], next = pages[p.i + 1];
    pager.innerHTML = (prev ? `<a class="prev" href="#${encodeURIComponent(prev.slug)}"><small>← 上一页</small>${esc(prev.title)}</a>` : '') +
      (next ? `<a class="next" href="#${encodeURIComponent(next.slug)}"><small>下一页 →</small>${esc(next.title)}</a>` : '');
    heads = headsOf(p);
    const links = heads.map(h => `<a href="#${encodeURIComponent(h.id)}" class="l${h.localName[1]}">${esc(clean(h.textContent))}</a>`).join('');
    otp.innerHTML = heads.length ? '<div class="otp-title"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 5h14M3 10h10M3 15h12"/></svg>本页目录</div>' + links : '';
    $('div', p.mini).innerHTML = links;
    p.mini.hidden = !heads.length;
    const curLink = $('a[aria-current]', side);
    if (curLink) side.scrollTop = curLink.offsetTop - side.clientHeight / 3;
    document.title = pages.length > 1 ? `${p.title} · ${docTitle}` : docTitle;
  }
  function spy() {
    if (!heads.length) return;
    const line = header.offsetHeight + 48;
    let active = heads[0];
    for (const h of heads) if (h.getBoundingClientRect().top <= line) active = h;
    if (innerHeight + scrollY >= document.documentElement.scrollHeight - 2 && scrollY > 0) active = heads.at(-1);
    for (const a of all('a', otp)) a.toggleAttribute('aria-current', decodeURIComponent(a.hash.slice(1)) === active.id);
  }
  addEventListener('scroll', spy, {passive: true});
  addEventListener('resize', spy);

  function show(p) {
    if (current !== p) {
      current?.el.classList.remove('on');
      p.el.classList.add('on');
      current = p;
      render(p);
    }
    closeMenus();
  }
  function scrollToEl(el) {
    const top = el.getBoundingClientRect().top + scrollY - header.offsetHeight - 20;
    scrollTo({top: Math.max(0, top), behavior: 'auto'});
  }
  function flash(el) {
    el.classList.remove('hit');
    void el.offsetWidth;
    el.classList.add('hit');
  }

  // ---------- 路由 ----------
  function reveal(el, {highlight = false} = {}) {
    if ($('#wiki-pop') && !$('#wiki-pop').hidden) $('#wclose')?.click();
    const p = pageOf(el);
    if (p) show(p);
    // 收起的位置逐层打开：抽屉、折叠、切换视图、筛选。
    const drawerOwner = el.closest('details[data-drawer]');
    for (let d = el.parentElement; d; d = d.parentElement) {
      if (d.matches('details:not([data-drawer])')) d.open = true;
      if (d.matches('[data-view]') && d.hidden) d.closest('[data-views]')?._select?.(d);
      if (d.matches('[data-filter] [data-group]') && d.hidden) d.closest('[data-filter]')?._select?.(d);
    }
    if (drawerOwner && !drawer.contains(el)) {
      openDrawer(drawerOwner, $('summary', drawerOwner));
      requestAnimationFrame(() => { el.scrollIntoView({block: 'center'}); if (highlight) flash(el); });
      return;
    }
    if (drawer.open && !drawer.contains(el)) closeDrawer();
    scrollToEl(el);
    if (highlight) flash(el);
  }
  function route() {
    const raw = location.hash.slice(1);
    let id = raw;
    try { id = decodeURIComponent(raw); } catch (e) { /* 保留原样 */ }
    if (!id) { show(pages[0]); scrollTo(0, 0); spy(); return; }
    const p = bySlug.get(id);
    if (p) { show(p); scrollTo(0, 0); spy(); return; }
    const el = document.getElementById(id);
    if (el && pageOf(el)) { reveal(el); spy(); return; }
    if (el) { if (!current) show(pages[0]); el.scrollIntoView(); return; }
    // 无效位置回到第一页。
    history.replaceState(null, '', '#' + encodeURIComponent(pages[0].slug));
    show(pages[0]);
    scrollTo(0, 0);
    spy();
  }
  function go(hash) {
    if (location.hash !== hash) history.pushState(null, '', hash);
    route();
  }
  addEventListener('popstate', route);
  addEventListener('hashchange', route);
  document.addEventListener('click', e => {
    const a = e.target.closest?.('a[href^="#"]');
    if (!a || e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || a.closest('#wiki-tip')) return;
    const hash = a.getAttribute('href');
    if (hash === '#') { e.preventDefault(); go('#' + encodeURIComponent(pages[0].slug)); return; }
    e.preventDefault();
    if (mnav.open) mnav.close();
    go(hash);
  });

  // ---------- 菜单与弹层 ----------
  function closeMenus(except) {
    for (const m of all('.menu')) if (m !== except && !m.hidden) {
      m.hidden = true;
      m.parentElement.querySelector('[aria-expanded]')?.setAttribute('aria-expanded', 'false');
    }
  }
  function toggleMenu(button, menu) {
    const open = menu.hidden;
    closeMenus(menu);
    menu.hidden = !open;
    button.setAttribute('aria-expanded', String(open));
    if (open) $('button', menu)?.focus();
  }
  document.addEventListener('click', e => {
    const t = e.target;
    const copyMenu = t.closest?.('[data-copy-menu]');
    if (copyMenu) return toggleMenu(copyMenu, copyMenu.nextElementSibling);
    if (t.closest?.('[data-more]')) return toggleMenu($('[data-more]'), $('.more-menu'));
    if (t.closest?.('[data-copy-md]')) { closeMenus(); return copyText(pageMd(current), '已复制本页 Markdown'); }
    if (t.closest?.('[data-copy-ask-page]')) { closeMenus(); return copyText(pageAsk(current), '已复制为提问，可粘贴到 Claude Code'); }
    if (t.closest?.('[data-toggle-theme]')) { closeMenus(); return toggleTheme(); }
    if (t.closest?.('[data-notes]')) { closeMenus(); return openNotes(t.closest('button')); }
    if (t.closest?.('[data-ask]')) { closeMenus(); return askFromButton(t.closest('button')); }
    if (t.closest?.('[data-burger]')) return openPanel(mnav, t.closest('button'), renderMnav);
    if (!t.closest?.('.menu')) closeMenus();
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && all('.menu').some(m => !m.hidden)) {
      const open = all('.menu').find(m => !m.hidden);
      closeMenus();
      open.parentElement.querySelector('[aria-expanded]')?.focus();
    }
  });

  // ---------- 深浅色 ----------
  // 首选项由 head 里的小脚本在首帧前读出；这里只负责切换与记忆。
  function toggleTheme() {
    const next = html.dataset.theme === 'dark' ? 'light' : 'dark';
    html.dataset.theme = next;
    try { localStorage.setItem('tech-doc-theme', next); } catch (e) { /* 隐私模式下不记忆 */ }
  }

  // ---------- 弹层通用 ----------
  const drawer = $('.drawer:not(.notes):not(.mnav)'), palette = $('.palette'), gallery = $('.gallery');
  const notesPanel = $('.drawer.notes'), mnav = $('.mnav');
  const restore = new Map();
  function openPanel(panel, from, fill) {
    closeMenus();
    fill?.();
    restore.set(panel, from);
    if (!panel.open) panel.showModal();
    const body = $('.dbody', panel) || $('.results', panel);
    if (body) body.scrollTop = 0;
  }
  function closePanel(panel) {
    if (!panel.open) return;
    panel.close();
    if (panel === drawer) putBack();
    if (panel === gallery) returnFigure();
    restore.get(panel)?.focus?.({preventScroll: true});
    restore.delete(panel);
  }
  for (const panel of [drawer, palette, gallery, notesPanel, mnav]) {
    $('[data-close]', panel).onclick = () => closePanel(panel);
    panel.addEventListener('cancel', e => { e.preventDefault(); closePanel(panel); });
    panel.addEventListener('click', e => {
      const r = panel.getBoundingClientRect();
      if (e.target === panel && (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)) closePanel(panel);
    });
  }
  function renderMnav() {
    $('.mnav-body').innerHTML = tabs.map(t => (tabs.length > 1 ? `<p class="mtab">${esc(tabName(t))}</p>` : '') +
      groupsHtml(t, current)).join('');
  }

  // ---------- 抽屉 ----------
  const slot = $('.content-slot', drawer), backBtn = $('[data-back]', drawer);
  let owner = null;
  const stack = [];
  function putBack() {
    if (!owner) return;
    owner.append(...slot.childNodes);
    owner = null;
  }
  function fillDrawer(details) {
    owner = details;
    const summary = $('summary', details);
    $('#drawer-title').textContent = clean(summary.textContent);
    slot.append(...Array.from(details.childNodes).filter(n => n !== summary));
    backBtn.hidden = !stack.length;
    $('.dbody', drawer).scrollTop = 0;
  }
  function openDrawer(details, from) {
    closeMenus();
    if (drawer.open && owner && owner !== details) { stack.push(owner); putBack(); }
    else if (!drawer.open) { stack.length = 0; restore.set(drawer, from); }
    fillDrawer(details);
    if (!drawer.open) drawer.showModal();
    $('[data-close]', drawer).focus({preventScroll: true});
  }
  function closeDrawer() { stack.length = 0; closePanel(drawer); }
  backBtn.onclick = () => { if (!stack.length) return; putBack(); fillDrawer(stack.pop()); };
  $('[data-close]', drawer).onclick = closeDrawer;
  drawer.addEventListener('cancel', () => { stack.length = 0; });
  for (const details of all('details[data-drawer]')) {
    const summary = $('summary', details);
    summary.setAttribute('aria-haspopup', 'dialog');
    summary.addEventListener('click', e => {
      if (details.open) return;
      e.preventDefault();
      openDrawer(details, summary);
    });
  }

  // ---------- 切换视图、筛选、柱状 ----------
  function group(box, buttons, items, matches) {
    let index = 0;
    function paint() {
      buttons.forEach((b, i) => b.setAttribute('aria-pressed', String(i === index)));
      items.forEach(item => { item.hidden = !matches(item, buttons[index]); });
      box._painted?.();
    }
    buttons.forEach((b, i) => b.addEventListener('click', () => { index = i; paint(); }));
    box._select = item => {
      const i = buttons.findIndex(b => matches(item, b));
      if (i >= 0) { index = i; paint(); }
    };
    paint();
  }
  for (const box of all('[data-filter]')) {
    const local = s => all(s, box).filter(x => x.closest('[data-filter]') === box);
    const buttons = local('[data-value]');
    if (buttons.length) group(box, buttons, local('[data-group]'), (item, b) =>
      b.dataset.value === '*' || item.dataset.group.split(/\s+/).includes(b.dataset.value));
  }
  for (const box of all('[data-views]')) {
    const views = all(':scope > [data-view]', box);
    const row = document.createElement('div');
    row.className = box.dataset.views === 'steps' ? 'track' : 'seg';
    row.setAttribute('role', 'group');
    row.setAttribute('aria-label', box.getAttribute('aria-label') || '切换视图');
    box.prepend(row);
    const buttons = views.map(view => {
      const b = document.createElement('button');
      b.type = 'button';
      if (box.dataset.views === 'steps') {
        // 阶段名做成可点的标签；textContent 不变，切换匹配照旧按名称。
        const label = document.createElement('span');
        label.className = 'lbl';
        label.textContent = view.dataset.view;
        b.append(label);
      } else b.textContent = view.dataset.view;
      row.append(b);
      return b;
    });
    group(box, buttons, views, (v, b) => v.dataset.view === b.textContent);
    if (box.dataset.views === 'steps' && buttons.length > 1) {
      // 阶段条看起来像静态进度条，读者会漏看后面几段：条下常显可点提示与当前位置。
      const hint = document.createElement('p');
      hint.className = 'track-hint';
      hint.setAttribute('aria-live', 'polite');
      const paintHint = () => {
        const i = buttons.findIndex(b => b.getAttribute('aria-pressed') === 'true');
        hint.textContent = `共 ${buttons.length} 步，点阶段名切换 · 当前第 ${i + 1} 步`;
      };
      box._painted = paintHint;  // 点按钮、搜索或 #id 跳到某一步时都会重画
      row.after(hint);
      paintHint();
    }
  }
  for (const table of all('table[data-bars]')) {
    const cells = all('tbody tr', table).map(row => row.lastElementChild).filter(Boolean);
    const values = cells.map(cell => Number(cell.textContent));
    if (values.some(x => !Number.isFinite(x) || x < 0)) continue;
    const max = Math.max(...values) || 1;
    cells.forEach((cell, i) => {
      const measure = document.createElement('div'), bar = document.createElement('i');
      const label = document.createElement('span'), track = document.createElement('div');
      measure.className = 'measure';
      bar.style.width = (100 * values[i] / max) + '%';
      label.textContent = cell.textContent;
      track.append(bar);
      measure.append(track, label);
      cell.replaceChildren(measure);
    });
  }

  // ---------- 按实际排版调整：路线折行、阶段条放不下、宽图字号 ----------
  // 都依赖真实宽度，隐藏页切出来、窗口变宽变窄、图挪进图库时由 ResizeObserver 重算。
  function layoutFlow(flow) {
    const items = all(':scope > li', flow);
    if (items.length < 2 || !flow.offsetWidth) return;
    const cols = items.filter(li => li.offsetTop === items[0].offsetTop).length;
    flow.classList.toggle('stack', cols === 1);
    items.forEach((li, i) => li.classList.toggle('row-end',
      cols > 1 && i < items.length - 1 && items[i + 1].offsetTop > li.offsetTop));
  }
  function layoutTrack(track) {
    if (!track.offsetWidth) return;
    track.classList.remove('stack');
    if (track.scrollWidth > track.clientWidth + 1) track.classList.add('stack');
  }
  // 窄屏图内文字缩到 11px 以下就改为横滑；宽屏正文栏够宽，保持整图可见，点图进图库看大图。
  const READ_PX = () => 11, NARROW = matchMedia('(max-width: 767px)');
  function readableWidth(pic) {
    if (pic.localName === 'img') {
      // 位图量不到字号：按 2 倍图算，原图宽的一半处文字约 11px；可用 data-read-width 指定。
      const w = Number(pic.dataset.readWidth) || pic.naturalWidth / 2;
      return w * READ_PX() / 11;
    }
    const box = pic.viewBox?.baseVal;
    const width = box && box.width ? box.width : pic.width?.baseVal?.value || 0;
    const sizes = all('text', pic).slice(0, 80).map(t => parseFloat(getComputedStyle(t).fontSize)).filter(x => x > 0)
      .sort((a, b) => a - b);
    if (!width || !sizes.length) return 0;
    const font = sizes[Math.floor(sizes.length / 2)];
    return width * Math.min(1, READ_PX() / font);
  }
  function layoutFigure(fig) {
    const pic = $('.fig-scroll > :is(img,svg)', fig);
    if (!pic || !fig.offsetWidth) return;
    const box = pic.parentElement;
    const need = readableWidth(pic);
    pic.style.removeProperty('width');
    const stageBox = fig.closest('.stage');
    fig.classList.remove('shrunk');
    if (stageBox) {
      // 图库「放大」态：图内文字放不下时放到可读宽度，放得下时放到 160%（至少 1100px），超出就横滑。
      const zoomed = stageBox.classList.contains('zoom');
      const width = need > box.clientWidth + 8 ? need : Math.max(1100, box.clientWidth * 1.6);
      fig.classList.toggle('wide', zoomed && width > box.clientWidth + 8);
      if (zoomed) pic.style.setProperty('width', Math.round(width) + 'px', 'important');
      return;
    }
    const wide = NARROW.matches && need > box.clientWidth + 8;
    fig.classList.toggle('wide', wide);
    // 宽屏整图缩小显示、文字小于可读字号时，提示点图看大图。
    fig.classList.toggle('shrunk', !NARROW.matches && need > box.clientWidth + 8);
    if (wide) pic.style.width = Math.round(need) + 'px';
  }
  const watch = new ResizeObserver(entries => {
    for (const {target} of entries) {
      if (target.matches('.flow')) layoutFlow(target);
      else if (target.matches('.track')) layoutTrack(target);
      else if (target.matches('figure')) layoutFigure(target);
    }
  });
  function prepareFigure(fig) {
    const pic = $('img,svg', fig);
    if (!pic || pic.closest('.fig-scroll')) return;
    const box = document.createElement('div');
    box.className = 'fig-scroll';
    pic.before(box);
    box.append(pic);
    const hint = document.createElement('p');
    hint.className = 'fig-hint';
    hint.innerHTML = '<span class="fig-swipe">← 左右滑动看全图 →</span><span class="fig-open">点图看大图</span>';
    box.before(hint);
    if (pic.localName === 'img' && !pic.complete) pic.addEventListener('load', () => layoutFigure(fig), {once: true});
    watch.observe(fig);
  }
  all('main .flow').forEach(f => watch.observe(f));
  all('main .track').forEach(t => watch.observe(t));

  // ---------- 图库 ----------
  const figures = all('main figure').filter(f => $('img,svg', f));
  const stage = $('.stage', gallery), zoom = $('[data-zoom]', gallery);
  const figSlot = document.createComment('原图位置');
  let fi = 0;
  function returnFigure() {
    const fig = stage.firstElementChild;
    if (figSlot.parentNode) { figSlot.replaceWith(fig); layoutFigure(fig); }
    else stage.replaceChildren();
  }
  function showFig(index) {
    returnFigure();
    fi = (index + figures.length) % figures.length;
    if (figures[fi].isConnected) figures[fi].before(figSlot);
    stage.append(figures[fi]);
    stage.scrollTop = stage.scrollLeft = 0;
    // 宽屏与窄屏都默认适应全图，先看全貌与图例；按「放大」切到可读宽度看细节。
    stage.classList.remove('zoom');
    layoutFigure(figures[fi]);
    zoom.textContent = '放大';
    $('.dbar span', gallery).textContent = (fi + 1) + ' / ' + figures.length;
  }
  figures.forEach((fig, i) => {
    prepareFigure(fig);
    const pic = $('img,svg', fig);
    pic.tabIndex = 0;
    pic.style.cursor = 'zoom-in';
    pic.addEventListener('click', () => gallery.open ? zoom.click() : (showFig(i), openPanel(gallery, pic)));
    pic.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pic.dispatchEvent(new MouseEvent('click')); }
    });
  });
  // 词条库在正文脚本之后注入。每张词条图只加入一次。
  function fillFigure(fig, prefix) {
    const source = all('#wiki-figs > [data-fig]').find(el => el.dataset.fig === fig.dataset.fig);
    if (!source) return false;
    const image = source.cloneNode(true);
    for (const mask of all('mask[id]', image)) {
      const old = mask.id;
      mask.id = prefix + old;
      for (const shape of all('[mask]', image))
        if (shape.getAttribute('mask') === 'url(#' + old + ')') shape.setAttribute('mask', 'url(#' + mask.id + ')');
    }
    fig.append(image);
    return true;
  }
  document.addEventListener('DOMContentLoaded', () => {
    const seen = new Set();
    for (const fig of all('#wiki-store figure[data-fig]')) {
      if (seen.has(fig.dataset.fig)) continue;
      seen.add(fig.dataset.fig);
      const copy = fig.cloneNode(true);
      if (fillFigure(copy, 'gallery-')) { prepareFigure(copy); figures.push(copy); }
    }
  });
  $('[data-prev]', gallery).onclick = () => showFig(fi - 1);
  $('[data-next]', gallery).onclick = () => showFig(fi + 1);
  zoom.onclick = () => {
    zoom.textContent = stage.classList.toggle('zoom') ? '适应全图' : '放大';
    layoutFigure(figures[fi]);
  };
  gallery.addEventListener('keydown', e => {
    if (e.key === 'ArrowLeft') showFig(fi - 1);
    if (e.key === 'ArrowRight') showFig(fi + 1);
  });

  // ---------- 搜索 ----------
  const input = $('input', palette), results = $('.results', palette);
  const BLOCK = 'p,li,h2,h3,h4,summary,tr,figcaption,pre,blockquote,.callout,dt,dd,caption,.cards>*,.flow>li';
  let index = [], hits = [], sel = 0;
  function buildIndex() {
    index = [];
    for (const p of pages) {
      let section = '';
      for (const el of all(BLOCK + ',h2,h3', p.el)) {
        if (el.closest('.page-head,.otp-mini,.copy,.seg,.track,.track-hint,.fig-hint,svg')) continue;
        const outline = el.matches('h2,h3') && isOutline(el);
        if (outline) { section = clean(el.textContent); ensureId(el, el.textContent); }
        if (el.querySelector(BLOCK)) continue;
        const text = blockText(el);
        if (text) index.push({p, section, el, text});
      }
    }
    for (const a of all('#wiki-store article')) {
      const title = clean($('h3', a)?.textContent);
      index.push({wiki: a.dataset.id, section: title, text: clean(a.textContent)});
    }
  }
  function snippet(text, query) {
    const lower = text.toLowerCase(), pos = lower.indexOf(query);
    const stops = /[。！？；!?;\n]/;
    let start = pos, end = pos + query.length;
    while (start > 0 && !stops.test(text[start - 1])) start--;
    while (end < text.length && !stops.test(text[end - 1] || '')) end++;
    let cps = Array.from(text.slice(start, end).trim());
    const before = Array.from(text.slice(start, pos).trimStart()).length;
    const qlen = Array.from(query).length;
    let pre = start > 0, post = end < text.length, a = 0, b = cps.length;
    if (cps.length > 60) {
      a = Math.max(0, before - Math.floor((60 - qlen) / 2));
      b = Math.min(cps.length, a + 60);
      a = Math.max(0, b - 60);
      pre = pre || a > 0;
      post = post || b < cps.length;
    }
    const part = cps.slice(a, b).join('');
    const at = part.toLowerCase().indexOf(query);
    const body = at < 0 ? esc(part) : esc(part.slice(0, at)) + '<mark>' + esc(part.slice(at, at + query.length)) + '</mark>' + esc(part.slice(at + query.length));
    return (pre ? '…' : '') + body + (post ? '…' : '');
  }
  function paintResults() {
    const query = input.value.trim().toLowerCase();
    results.replaceChildren();
    if (!query) {
      // 空查询：每页一行，下面列出本页的二级标题，点了直接跳到小节。
      hits = pages.flatMap(p => [{p, el: p.el, text: p.title, page: true},
        ...headsOf(p).filter(h => h.localName === 'h2').map(h => ({p, el: h, text: clean(h.textContent), head: true}))]);
    } else {
      hits = index.filter(x => x.text.toLowerCase().includes(query)).slice(0, 60);
    }
    sel = 0;
    hits.forEach((h, i) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.setAttribute('role', 'option');
      b.id = 'search-hit-' + i;
      if (h.head) {
        b.className = 'sub';
        b.innerHTML = `<span class="r-text">${esc(h.text)}</span>`;
      } else {
        const path = h.wiki ? '词条 › ' + h.section : h.page ? tabName(h.p.tab) : h.p.title + (h.section ? ' › ' + h.section : '');
        b.innerHTML = `<span class="r-path">${esc(path)}</span><span class="r-text">${h.page ? esc(h.text) : snippet(h.text, query)}</span>`;
      }
      b.addEventListener('click', () => choose(h, query));
      b.addEventListener('mousemove', () => mark(i));
      results.append(b);
    });
    if (!hits.length) results.innerHTML = '<p>没有匹配内容</p>';
    mark(0);
    results.scrollTop = 0;
  }
  function mark(i) {
    const buttons = all('button', results);
    if (!buttons.length) return;
    sel = (i + buttons.length) % buttons.length;
    buttons.forEach((b, j) => b.setAttribute('aria-selected', String(j === sel)));
    input.setAttribute('aria-activedescendant', buttons[sel].id);
    buttons[sel].scrollIntoView({block: 'nearest'});
  }
  function choose(h, query) {
    closePanel(palette);
    if (h.wiki) {
      const t = document.createElement('span');
      t.className = 'wk';
      t.dataset.k = h.wiki;
      t.hidden = true;
      document.body.append(t);
      t.click();
      t.remove();
      return;
    }
    if (h.page) return go('#' + encodeURIComponent(h.p.slug));
    if (h.head) return go('#' + encodeURIComponent(h.el.id));
    if (location.hash.slice(1) !== h.p.slug) history.pushState(null, '', '#' + encodeURIComponent(h.p.slug));
    show(h.p);
    reveal(h.el, {highlight: true});
    if (query && window.CSS?.highlights && window.Highlight) {
      const walker = document.createTreeWalker(h.el, NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) {
        const node = walker.currentNode, at = node.data.toLowerCase().indexOf(query);
        if (at < 0) continue;
        const range = new Range();
        range.setStart(node, at);
        range.setEnd(node, at + query.length);
        CSS.highlights.set('td-hit', new Highlight(range));
        setTimeout(() => CSS.highlights.delete('td-hit'), 2400);
        break;
      }
    }
  }
  function openSearch(from) {
    if (drawer.open) closeDrawer();
    if (notesPanel.open) closePanel(notesPanel);
    buildIndex();
    input.value = '';
    paintResults();
    openPanel(palette, from);
    input.focus();
  }
  input.addEventListener('input', paintResults);
  palette.onkeydown = e => {
    if (e.isComposing) return;
    // search 输入框可能先消费 Esc 清空内容，导致 dialog 收不到 cancel。
    if (e.key === 'Escape') { e.preventDefault(); closePanel(palette); return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); mark(sel + (e.key === 'ArrowDown' ? 1 : -1)); }
    if (e.key === 'Enter' && e.target === input && hits[sel]) { e.preventDefault(); choose(hits[sel], input.value.trim().toLowerCase()); }
  };
  for (const b of all('[data-search]')) b.addEventListener('click', () => openSearch(b));
  document.addEventListener('keydown', e => {
    if (palette.open || e.isComposing) return;
    const typing = e.target.isContentEditable || e.target.matches?.('input,textarea,select');
    const k = (e.key || '').toLowerCase();
    if (((e.metaKey || e.ctrlKey) && k === 'k') || (k === '/' && !typing && !e.metaKey && !e.ctrlKey && !e.altKey)) {
      if ($('#wiki-pop') && !$('#wiki-pop').hidden) return;
      e.preventDefault();
      openSearch(document.activeElement);
    }
  });

  // ---------- 提问与批注 ----------
  const NOTE_KEY = 'tech-doc-notes:' + docTitle;
  const annot = $('.annot'), floatBtn = $('.ask-float');
  const quoteBox = $('.annot-quote', annot), ctxBox = $('.annot-ctx', annot), noteBox = $('textarea', annot);
  let draft = null;
  const narrow = () => matchMedia('(max-width: 767px), (pointer: coarse)').matches;
  function sectionOf(node) {
    const p = pageOf(node.nodeType === 1 ? node : node.parentElement);
    if (!p) return {p: current, section: ''};
    let section = '';
    for (const h of headsOf(p)) {
      if (h.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING) section = clean(h.textContent);
    }
    return {p, section};
  }
  function askMd(n) {
    return `## 关于《${docTitle}》的提问\n\n- 页面：${n.pageTitle}\n` + (n.section ? `- 小节：${n.section}\n` : '') +
      (n.quote ? '\n' + n.quote.split('\n').map(l => '> ' + l).join('\n') + '\n' : '') +
      `\n我的批注：${n.note || '（未填写）'}\n`;
  }
  function placeAnnot(rect) {
    annot.hidden = false;
    if (narrow()) {
      Object.assign(annot.style, {left: '3vw', right: 'auto', top: 'auto', bottom: '12px'});
    } else {
      const w = annot.offsetWidth, h = annot.offsetHeight;
      const x = Math.min(Math.max(12, rect.left), innerWidth - w - 12);
      let y = rect.bottom + 8;
      if (y + h > innerHeight - 12) y = Math.max(12, rect.top - h - 8);
      Object.assign(annot.style, {left: x + 'px', top: y + 'px', bottom: 'auto', right: 'auto'});
    }
    noteBox.focus({preventScroll: true});
  }
  function openAnnot(quote, node, rect) {
    const {p, section} = sectionOf(node);
    draft = {page: p.slug, pageTitle: p.title, section, quote: clean(quote).slice(0, 600)};
    ctxBox.textContent = p.title + (section ? ' › ' + section : '');
    quoteBox.textContent = draft.quote;
    noteBox.value = '';
    floatBtn.hidden = true;
    placeAnnot(rect);
  }
  function closeAnnot() { annot.hidden = true; draft = null; }
  let pending = null;
  function showFloat(quote, node, rect) {
    pending = {quote, node, rect};
    floatBtn.hidden = false;
    floatBtn.style.left = Math.min(rect.right + scrollX - 40, scrollX + innerWidth - 80) + 'px';
    floatBtn.style.top = (narrow() ? rect.bottom + scrollY + 6 : rect.top + scrollY - 38) + 'px';
  }
  document.addEventListener('mouseup', e => {
    if (narrow() || annot.contains(e.target) || e.target === floatBtn) return;
    setTimeout(() => {
      const s = getSelection();
      const text = s && !s.isCollapsed ? s.toString().trim() : '';
      if (text.length < 2 || !pageOf(s.anchorNode?.parentElement)) { floatBtn.hidden = true; return; }
      showFloat(text, s.anchorNode, s.getRangeAt(0).getBoundingClientRect());
    });
  });
  main.addEventListener('click', e => {
    if (!narrow() || e.target.closest('a,button,summary,input,textarea,.wk,svg,img')) return;
    const block = e.target.closest('p,li,td,.callout,blockquote,dd');
    if (!block || !pageOf(block)) return;
    showFloat(clean(block.textContent).slice(0, 300), block, block.getBoundingClientRect());
  });
  floatBtn.addEventListener('mousedown', e => e.preventDefault());
  floatBtn.addEventListener('click', () => {
    if (!pending) return;
    const r = pending.rect;
    openAnnot(pending.quote, pending.node, narrow() ? r : floatBtn.getBoundingClientRect());
  });
  addEventListener('scroll', () => { if (!narrow()) floatBtn.hidden = true; }, {passive: true});
  function askFromButton(btn) {
    const s = getSelection();
    const text = s && !s.isCollapsed ? s.toString().trim() : '';
    if (text && pageOf(s.anchorNode?.parentElement)) return openAnnot(text, s.anchorNode, btn.getBoundingClientRect());
    const active = $('a[aria-current]', otp);
    const node = (active && document.getElementById(decodeURIComponent(active.hash.slice(1)))) || current.el;
    openAnnot('', node, btn.getBoundingClientRect());
    if (!narrow()) Object.assign(annot.style, {left: 'auto', right: '24px', top: (header.offsetHeight + 8) + 'px'});
  }
  const notes = () => store.get(NOTE_KEY, []);
  $('[data-save]', annot).onclick = () => {
    if (!draft) return;
    const list = notes();
    list.push({...draft, note: noteBox.value.trim(), id: Date.now().toString(36), at: new Date().toISOString()});
    store.set(NOTE_KEY, list);
    closeAnnot();
    toast('已保存批注，在「我的批注」里查看');
  };
  $('[data-copy-ask]', annot).onclick = () => {
    if (!draft) return;
    copyText(askMd({...draft, note: noteBox.value.trim()}), '已复制为提问，可粘贴到 Claude Code');
  };
  $('[data-cancel]', annot).onclick = closeAnnot;
  annot.addEventListener('keydown', e => { if (e.key === 'Escape') { e.stopPropagation(); closeAnnot(); } });
  document.addEventListener('mousedown', e => {
    if (!annot.hidden && !annot.contains(e.target) && !e.target.closest('[data-ask]')) closeAnnot();
  });
  function paintNotes() {
    const list = notes(), box = $('.note-list', notesPanel);
    box.innerHTML = list.length ? '' : '<p class="meta">还没有批注。选中正文后点「提问」即可添加；窄屏先点段落。</p>';
    for (const n of list.slice().reverse()) {
      const item = document.createElement('article');
      item.innerHTML = `<div class="n-where">${esc(n.pageTitle + (n.section ? ' › ' + n.section : ''))} · ${esc(new Date(n.at).toLocaleString())}</div>` +
        (n.quote ? `<blockquote>${esc(n.quote)}</blockquote>` : '') + `<p>${esc(n.note || '（未填写批注）')}</p>` +
        '<div class="n-act"><button type="button" data-locate>定位</button><button type="button" data-copy-one>复制为提问</button><button type="button" data-del>删除</button></div>';
      $('[data-locate]', item).onclick = () => locate(n);
      $('[data-copy-one]', item).onclick = () => copyText(askMd(n), '已复制为提问，可粘贴到 Claude Code');
      $('[data-del]', item).onclick = () => { store.set(NOTE_KEY, notes().filter(x => x.id !== n.id)); paintNotes(); };
      box.append(item);
    }
    $('[data-export]', notesPanel).disabled = $('[data-copy-all]', notesPanel).disabled = !list.length;
  }
  function openNotes(from) { closeAnnot(); openPanel(notesPanel, from, paintNotes); }
  function locate(n) {
    closePanel(notesPanel);
    const p = bySlug.get(n.page) || current;
    if (location.hash.slice(1) !== p.slug) history.pushState(null, '', '#' + encodeURIComponent(p.slug));
    show(p);
    const key = clean(n.quote).slice(0, 24);
    const el = key && all(BLOCK, p.el).filter(x => !x.querySelector(BLOCK)).find(x => clean(x.textContent).includes(key));
    if (el) reveal(el, {highlight: true});
    else scrollTo(0, 0);
  }
  $('[data-export]', notesPanel).onclick = () => {
    const md = `# 《${docTitle}》批注\n\n` + notes().map(askMd).join('\n---\n\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([md], {type: 'text/markdown'}));
    a.download = docTitle + '-批注.md';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  $('[data-copy-all]', notesPanel).onclick = () => copyText(notes().map(askMd).join('\n---\n\n'), '已复制全部批注');

  route();
})();

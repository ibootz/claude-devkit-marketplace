// 正文保留在 HTML 中。面板借用原节点，关闭时放回原位。
(() => {
  const $ = (s, root = document) => root.querySelector(s);
  const all = (s, root = document) => Array.from(root.querySelectorAll(s));
  const main = $('main'), drawer = $('.drawer'), palette = $('.palette'), gallery = $('.gallery');
  const expand = $('[data-expand]');
  let reading = false;
  const restore = new Map();
  function show(panel, from) {
    restore.set(panel, from);
    panel.showModal();
    panel.scrollTop = 0;
  }
  function close(panel) {
    if (!panel.open) return;
    panel.close();
    if (panel === drawer) putBack();
    if (panel === gallery) returnFigure();
    restore.get(panel)?.focus({preventScroll:true});
    restore.delete(panel);
  }
  for (const panel of [drawer, palette, gallery]) {
    $('[data-close]', panel).onclick = () => close(panel);
    panel.oncancel = e => { e.preventDefault(); close(panel); };
    panel.onclick = e => {
      const r = panel.getBoundingClientRect();
      if (e.target === panel && (e.clientX < r.left || e.clientX > r.right ||
          e.clientY < r.top || e.clientY > r.bottom)) close(panel);
    };
  }

  const nav = all('.toc a').map(link => [link, document.getElementById(link.getAttribute('href').slice(1))]);
  const top = $('.top');
  let current;
  function highlight() {
    top.classList.toggle('scrolled', scrollY > 8);
    const line = top.offsetHeight + innerHeight * .22;
    let active;
    for (const [link, section] of nav) {
      if (section && section.getBoundingClientRect().top <= line) active = link;
    }
    if (scrollY + innerHeight >= document.documentElement.scrollHeight - 2 && scrollY > 0)
      active = nav.at(-1)?.[0];
    if (current === active) return;
    current?.removeAttribute('aria-current');
    current = active;
    if (active) {
      active.setAttribute('aria-current','location');
      const box = active.parentElement;
      box.scrollLeft += active.getBoundingClientRect().left - box.getBoundingClientRect().left
        + (active.clientWidth - box.clientWidth) / 2;
    }
  }
  addEventListener('scroll', highlight, {passive:true});
  addEventListener('resize', highlight);
  addEventListener('load', highlight);

  // 筛选组和各视图独立保存选择。通读结束后恢复。
  const controls = [];
  function group(buttons, items, matches) {
    let index = 0;
    function render() {
      buttons.forEach((b,i) => b.setAttribute('aria-pressed', String(i === index)));
      items.forEach(item => item.hidden = !reading && !matches(item,buttons[index]));
    }
    buttons.forEach((button,i) => button.onclick = () => { index = i; render(); });
    controls.push(render);
    render();
  }
  for (const box of all('[data-filter]')) {
    const local = s => all(s,box).filter(x => x.closest('[data-filter]') === box);
    const buttons = local('[data-value]');
    if (buttons.length) group(buttons, local('[data-group]'), (item,b) =>
      b.dataset.value === '*' || item.dataset.group.split(/\s+/).includes(b.dataset.value));
  }
  for (const box of all('[data-views]')) {
    const views = all(':scope > [data-view]',box);
    const row = document.createElement('div');
    row.className = box.dataset.views === 'steps' ? 'track' : 'seg';
    row.setAttribute('role','group');
    row.setAttribute('aria-label',box.getAttribute('aria-label') || '切换视图');
    box.prepend(row);
    const buttons = views.map(view => {
      const b = document.createElement('button');
      b.textContent = view.dataset.view;
      row.append(b);
      return b;
    });
    group(buttons, views, (v,b) => v.dataset.view === b.textContent);
  }
  for (const table of all('table[data-bars]')) {
    const cells = all('tbody tr',table).map(row => row.lastElementChild).filter(Boolean);
    const values = cells.map(cell => Number(cell.textContent));
    if (values.some(x => !Number.isFinite(x) || x < 0)) continue;
    const max = Math.max(...values) || 1;
    cells.forEach((cell,i) => {
      const measure = document.createElement('div'), bar = document.createElement('i');
      const label = document.createElement('span'), slot = document.createElement('div');
      measure.className = 'measure';
      bar.style.width = (100 * values[i] / max) + '%';
      label.textContent = cell.textContent;
      slot.append(bar);
      measure.append(slot,label);
      cell.replaceChildren(measure);
    });
  }
  document.documentElement.classList.add('enhanced');

  let owner;
  const content = $('.content',drawer);
  function putBack() {
    owner.append(...content.childNodes);
    owner = null;
  }
  for (const details of all('details[data-drawer]')) {
    const button = $('summary',details);
    button.setAttribute('aria-haspopup','dialog');
    button.onclick = event => {
      if (reading || drawer.open || details.open) return;
      event.preventDefault();
      owner = details;
      $('#drawer-title').textContent = button.textContent;
      content.append(...Array.from(details.childNodes).filter(n => n !== button));
      show(drawer,button);
    };
  }

  const figures = all('main figure').filter(f => $('img,svg',f));
  const stage = $('.stage',gallery), zoom = $('[data-zoom]');
  const slot = document.createComment('原图位置');
  let fi = 0;
  function returnFigure() {
    if (slot.parentNode) slot.replaceWith(stage.firstElementChild);
    else stage.replaceChildren();
  }
  function showFig(index) {
    returnFigure();
    fi = (index + figures.length) % figures.length;
    if (figures[fi].isConnected) figures[fi].before(slot);
    stage.append(figures[fi]);
    stage.scrollTop = stage.scrollLeft = 0;
    stage.classList.remove('zoom');
    zoom.textContent = '放大';
    $('.bar span',gallery).textContent = (fi+1) + ' / ' + figures.length;
  }
  function openFigs(index,from) {
    showFig(index);
    show(gallery,from);
  }
  const galleryButton = $('[data-gallery]');
  galleryButton.hidden = !figures.length;
  galleryButton.onclick = () => openFigs(0,galleryButton);
  figures.forEach((fig,i) => {
    const pic = $('img,svg',fig);
    pic.tabIndex = 0;
    pic.style.cursor = 'zoom-in';
    pic.onclick = () => gallery.open ? zoom.click() : openFigs(i,pic);
    pic.onkeydown = e => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pic.onclick(); }
    };
  });
  // 词条库在正文脚本之后注入。每张词条图只加入一次。
  function fillFigure(fig, prefix) {
    const source = all('#wiki-figs > [data-fig]').find(el => el.dataset.fig === fig.dataset.fig);
    if (!source) return false;
    const image = source.cloneNode(true);
    for (const mask of all('mask[id]',image)) {
      const old = mask.id;
      mask.id = prefix + old;
      for (const shape of all('[mask]',image))
        if (shape.getAttribute('mask') === 'url(#' + old + ')') shape.setAttribute('mask','url(#' + mask.id + ')');
    }
    fig.append(image);
    return true;
  }
  document.addEventListener('DOMContentLoaded',() => {
    const seen = new Set();
    for (const fig of all('#wiki-store figure[data-fig]')) {
      if (seen.has(fig.dataset.fig)) continue;
      seen.add(fig.dataset.fig);
      const copy = fig.cloneNode(true);
      if (fillFigure(copy,'gallery-')) figures.push(copy);
    }
    galleryButton.hidden = !figures.length;
  });
  $('[data-prev]').onclick = () => showFig(fi-1);
  $('[data-next]').onclick = () => showFig(fi+1);
  zoom.onclick = () => zoom.textContent = stage.classList.toggle('zoom') ? '适应宽度' : '放大';
  gallery.onkeydown = e => {
    if (e.key === 'ArrowLeft') showFig(fi-1);
    if (e.key === 'ArrowRight') showFig(fi+1);
  };

  let opened;
  function readAll(on) {
    if (on === reading) return;
    reading = on;
    document.documentElement.classList.toggle('reading',on);
    expand.setAttribute('aria-pressed',String(on));
    expand.textContent = on ? '收起详情' : '展开全部';
    controls.forEach(render => render());
    if (on) {
      opened = all('main details[open]');
      const store = $('#wiki-store');
      if (store) {
        const appendix = document.createElement('div');
        appendix.id = 'wide-terms';
        appendix.innerHTML = '<h2>词条与出处</h2>' + store.innerHTML;
        all('figure[data-fig]',appendix).forEach((fig,i) => fillFigure(fig,'reading-' + i + '-'));
        main.append(appendix);
      }
    } else $('#wide-terms')?.remove();
    for (const d of all('main details')) d.open = on || opened.includes(d);
  }
  expand.onclick = () => readAll(!reading);
  let wasReading;
  addEventListener('beforeprint',() => {
    if ($('#wiki-pop')?.open) $('#wclose').click();
    for (const panel of [gallery,palette,drawer]) close(panel);
    wasReading = reading;
    readAll(true);
    for (const d of all('main details')) d.open = true;
  });
  addEventListener('afterprint',() => readAll(wasReading));

  // 以段落、行等为单位建索引。词条和加粗片段仍归入所在段落。
  const input = $('input',palette), results = $('.results');
  let index;
  function openPal(from) {
    const entries = new Map();
    const walker = document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode, el = node.parentElement;
      if (!node.data.trim() || !el.closest('main,footer,#wiki-store,.drawer .content') ||
          el.closest('script,style,metadata,#wide-terms')) continue;
      const target = el.closest('#wiki-store article,p,li,h1,h2,h3,h4,summary,tr,figcaption,pre,button,svg,article') || el;
      entries.set(target,(entries.get(target) || '') + node.data);
    }
    index = Array.from(entries);
    input.value = '';
    render();
    show(palette,from);
  }
  function reveal(target) {
    close(palette);
    if (drawer.open && !drawer.contains(target)) close(drawer);
    const article = target.closest('#wiki-store article');
    if (article) {
      readAll(true);
      target = all('#wide-terms article').find(a => a.dataset.id === article.dataset.id);
    }
    if (target.closest('[hidden]')) readAll(true);
    // 查找命中关闭的抽屉时原地展示，仍可用摘要将它收起。
    for (let el = target; el; el = el.parentElement)
      if (el.matches('details')) el.open = true;
    if (target.tabIndex < 0) target.tabIndex = -1;
    target.focus({preventScroll:true});
    target.scrollIntoView({block:'center'});
  }
  function render() {
    results.replaceChildren();
    const query = input.value.trim().toLowerCase();
    for (const [target,text] of index) {
      const pos = text.toLowerCase().indexOf(query);
      if (pos < 0 || (!query && !target.matches('h1,h2'))) continue;
      const button = document.createElement('button'), title = document.createElement('b');
      const section = target.closest('section,article');
      title.textContent = section && $('h2,h3',section)?.textContent || document.title;
      if (query && title.textContent !== text) button.append(title);
      button.append((pos > 24 ? '…' : '') + text.slice(Math.max(0,pos-24),pos+query.length+70));
      button.onclick = () => reveal(target);
      results.append(button);
    }
    if (!results.childElementCount) results.innerHTML = '<p>没有匹配内容</p>';
    results.scrollTop = 0;
  }
  input.oninput = render;
  palette.onkeydown = e => {
    if (e.isComposing) return;
    // search 输入框可能先消费 Esc 清空内容，导致 dialog 收不到 cancel。
    if (e.key === 'Escape') {
      e.preventDefault();
      close(palette);
      return;
    }
    const buttons = all('button',results), i = buttons.indexOf(e.target);
    if (e.key === 'Enter' && e.target === input) buttons[0]?.click();
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      (buttons[i + (e.key === 'ArrowDown' ? 1 : -1)] || input).focus();
    }
  };
  $('[data-search]').onclick = e => openPal(e.currentTarget);
  document.addEventListener('keydown',e => {
    if (e.key === '/' && !palette.open && !gallery.open && !$('#wiki-pop:not([hidden])') &&
        !e.target.isContentEditable && !e.target.matches?.('input,textarea,select') &&
        !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      openPal(document.activeElement);
    }
  });
  highlight();
})();

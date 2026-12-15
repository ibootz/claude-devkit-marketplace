/* tech-doc 简报词条，由 scripts/wiki.py build 注入。
   鼠标悬停在带虚线的词上（或 Tab 聚焦到它）弹出悬浮卡：标题、释义、第一条原文摘录；指针可以移进卡里。
   点词（或聚焦后按 Enter）打开完整词条：全部原文、出处链接、配图、相关词条；‹ 返回 / Backspace 回上一条；
   Esc 或点遮罩关闭。完整词条开着时按键不交给翻页脚本。触屏没有悬停，靠点开完整词条。 */
(function(){
  var pop=document.getElementById('wiki-pop'), body=document.getElementById('wbody');
  var back=document.getElementById('wback'), path=document.getElementById('wpath');
  if(!pop) return;
  var figs=new Map();
  document.querySelectorAll('#wiki-figs > :is(img,svg)[data-fig]').forEach(function(i){
    figs.set(i.getAttribute('data-fig'),i);
  });
  var hist=[];
  function art(k){ return document.querySelector('#wiki-store article[data-id="'+k+'"]'); }

  /* ---------- 悬浮卡 ---------- */
  var tip=document.createElement('div'); tip.id='wiki-tip'; tip.setAttribute('role','tooltip'); tip.hidden=true;
  document.body.appendChild(tip);
  var showT=0, hideT=0, cur=null;
  function clip(t,n){ t=t.replace(/\s+/g,' ').trim(); return t.length>n? t.slice(0,n)+'……' : t; }
  function fillTip(k){
    var a=art(k);
    if(!a){ tip.innerHTML='<p class="wtsum">词条 '+k+' 缺失</p>'; return; }
    var h='<div class="wttl">'+a.querySelector('h3').innerHTML+'</div>';
    var s=a.querySelector('.wsum'); if(s) h+='<div class="wtsum">'+s.innerHTML+'</div>';
    var q=a.querySelector('blockquote.wq');
    if(q){
      var c=q.querySelector('cite'), qt=q.cloneNode(true), cc=qt.querySelector('cite'); if(cc) cc.remove();
      h+='<div class="wtq">'+clip(qt.textContent,140).replace(/[&<>]/g,function(x){return {'&':'&amp;','<':'&lt;','>':'&gt;'}[x];})
        +(c?'<span class="wtsrc">'+c.textContent+'</span>':'')+'</div>';
    }
    var more=a.querySelectorAll('blockquote.wq').length>1||a.querySelector('figure.wf')||a.querySelector('.wrel');
    h+='<div class="wtmore">'+(more?'点击看完整原文、出处与相关词条':'点击看出处')+'</div>';
    tip.innerHTML=h;
  }
  function place(el){
    var r=el.getBoundingClientRect(), w=tip.offsetWidth, hh=tip.offsetHeight, m=8;
    var x=Math.max(m, Math.min(r.left, innerWidth-w-m));
    var y=r.bottom+6; if(y+hh>innerHeight-m) y=Math.max(m, r.top-hh-6);
    tip.style.left=x+'px'; tip.style.top=y+'px';
  }
  function showTip(el){
    clearTimeout(hideT); if(!pop.hidden) return;
    if(cur===el && !tip.hidden) return;
    if(pop.showModal) (el.closest('dialog') || document.body).appendChild(tip);
    cur=el; fillTip(el.getAttribute('data-k')); tip.hidden=false; place(el);
  }
  function hideTip(){ clearTimeout(showT); tip.hidden=true; cur=null; }
  function laterHide(){ clearTimeout(showT); clearTimeout(hideT); hideT=setTimeout(hideTip,180); }
  function wkOf(t){ var w=t&&t.closest&&t.closest('.wk'); return w&&!pop.contains(w)? w : null; }
  document.addEventListener('mouseover',function(e){
    var w=wkOf(e.target);
    if(w){ clearTimeout(hideT); clearTimeout(showT); showT=setTimeout(function(){ showTip(w); },120); }
    else if(tip.contains(e.target)) clearTimeout(hideT);
  });
  document.addEventListener('mouseout',function(e){
    if(wkOf(e.target)||tip.contains(e.target)){
      var to=e.relatedTarget;
      if(to&&(tip.contains(to)||wkOf(to)===cur)) return;
      laterHide();
    }
  });
  document.addEventListener('focusin',function(e){ var w=wkOf(e.target); if(w) showTip(w); });
  document.addEventListener('focusout',function(e){ if(wkOf(e.target)) laterHide(); });
  window.addEventListener('scroll',hideTip,true);
  window.addEventListener('resize',hideTip);

  /* ---------- 完整词条 ---------- */
  function render(){
    var k=hist[hist.length-1], a=art(k);
    body.innerHTML=a?a.innerHTML:'<p>词条 '+k+' 缺失</p>';
    [].forEach.call(body.querySelectorAll('figure.wf'),function(f){
      var source=figs.get(f.getAttribute('data-fig'));
      if(!source) return;
      var im=source.cloneNode(true);
      // 弹窗里的遮罩只引用克隆图内的定义。
      if(im.localName==='svg'){
        im.querySelectorAll('mask[id]').forEach(function(mask){
          var ref='url(#'+mask.id+')';
          mask.id='wiki-pop-'+mask.id;
          im.querySelectorAll('[mask]').forEach(function(el){
            if(el.getAttribute('mask')===ref) el.setAttribute('mask','url(#'+mask.id+')');
          });
        });
      }
      im.onclick=function(){ f.classList.toggle('big'); };
      f.appendChild(im);
    });
    back.disabled=hist.length<2;
    path.textContent=hist.map(function(x){var a=art(x);return a?a.querySelector('h3').textContent:x;}).join(' › ');
    body.scrollTop=0;
  }
  function open(k,push){ hideTip(); if(!push) hist=[]; hist.push(k); pop.hidden=false; render();
    if(pop.showModal && !pop.open) pop.showModal(); }
  function close(){ if(pop.close) pop.close(); pop.hidden=true; hist=[]; }
  document.addEventListener('click',function(e){
    var t=e.target.closest&&e.target.closest('.wk');
    if(t){ e.preventDefault(); e.stopPropagation(); open(t.getAttribute('data-k'), !pop.hidden); return; }
    if(tip.contains(e.target)&&cur){ e.preventDefault(); e.stopPropagation(); open(cur.getAttribute('data-k')); return; }
    if(e.target===pop) close();
  },true);
  if(pop.showModal) pop.oncancel=function(e){ e.preventDefault(); close(); };
  back.onclick=function(){ if(hist.length>1){ hist.pop(); render(); } };
  document.getElementById('wclose').onclick=close;
  window.addEventListener('keydown',function(e){
    if(pop.hidden){
      var a=document.activeElement;
      if(e.key==='Enter'&&a&&a.classList&&a.classList.contains('wk')){ open(a.getAttribute('data-k')); e.preventDefault(); e.stopImmediatePropagation(); return; }
      if(e.key==='Escape'&&!tip.hidden){ hideTip(); return; }
      hideTip();
      return;
    }
    if(e.key==='Escape'){ if(pop.close) e.preventDefault(); close(); }
    else if(e.key==='Backspace'){ back.onclick(); e.preventDefault(); }
    e.stopImmediatePropagation();
  },true);
})();

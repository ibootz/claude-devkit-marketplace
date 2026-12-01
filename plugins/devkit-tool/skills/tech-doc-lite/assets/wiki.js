/* tech-doc-lite 词条弹窗，由 scripts/wiki.py build 注入。
   点带虚线的词（或 Tab 聚焦后按 Enter）打开词条；弹窗里点相关词条接着跳，‹ 返回 / Backspace 回上一条；
   Esc 或点遮罩关闭。弹窗开着时按键不交给翻页脚本。 */
(function(){
  var pop=document.getElementById('wiki-pop'), body=document.getElementById('wbody');
  var back=document.getElementById('wback'), path=document.getElementById('wpath');
  if(!pop) return;
  var figs={}; [].forEach.call(document.querySelectorAll('#wiki-figs img'),function(i){figs[i.getAttribute('data-fig')]=i.getAttribute('src');});
  var hist=[];
  function art(k){ return document.querySelector('#wiki-store article[data-id="'+k+'"]'); }
  function render(){
    var k=hist[hist.length-1], a=art(k);
    body.innerHTML=a?a.innerHTML:'<p>词条 '+k+' 缺失</p>';
    [].forEach.call(body.querySelectorAll('figure.wf'),function(f){
      var im=document.createElement('img'); im.src=figs[f.getAttribute('data-fig')]||''; im.alt=f.textContent;
      im.onclick=function(){ f.classList.toggle('big'); };
      f.appendChild(im);
    });
    back.disabled=hist.length<2;
    path.textContent=hist.map(function(x){var a=art(x);return a?a.querySelector('h3').textContent:x;}).join(' › ');
    body.scrollTop=0;
  }
  function open(k,push){ if(!push) hist=[]; hist.push(k); pop.hidden=false; render(); }
  function close(){ pop.hidden=true; hist=[]; }
  document.addEventListener('click',function(e){
    var t=e.target.closest&&e.target.closest('.wk');
    if(t){ e.preventDefault(); e.stopPropagation(); open(t.getAttribute('data-k'), !pop.hidden); return; }
    if(e.target===pop) close();
  },true);
  back.onclick=function(){ if(hist.length>1){ hist.pop(); render(); } };
  document.getElementById('wclose').onclick=close;
  window.addEventListener('keydown',function(e){
    if(pop.hidden){
      var a=document.activeElement;
      if(e.key==='Enter'&&a&&a.classList&&a.classList.contains('wk')){ open(a.getAttribute('data-k')); e.preventDefault(); e.stopImmediatePropagation(); }
      return;
    }
    if(e.key==='Escape') close();
    else if(e.key==='Backspace'){ back.onclick(); e.preventDefault(); }
    e.stopImmediatePropagation();
  },true);
})();

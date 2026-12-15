// 在最小 DOM 上执行实际 web.js。模拟 search 吞掉 Esc、不派发原生 cancel 的浏览器。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const handlers = {};
const elements = new Map();
function find(selector) {
  if (selector.startsWith('#wiki-')) return null;
  if (!elements.has(selector)) elements.set(selector, {
    querySelector: find,
    querySelectorAll: () => [],
    classList: { add() {}, toggle() {} },
    matches: () => false,
    open: false,
    focus() { document.activeElement = this; },
    showModal() { this.open = true; find('input').focus(); },
    close() { this.open = false; },
    replaceChildren() {},
  });
  return elements.get(selector);
}
const document = {
  querySelector: find, querySelectorAll: () => [],
  documentElement: find('html'),
  createComment() { return {}; },
  createTreeWalker: () => ({ nextNode: () => false }),
  addEventListener(name, fn) { handlers[name] = fn; },
};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../skills/tech-doc/assets/web.js'), 'utf8'),
  {document, addEventListener() {}, NodeFilter: {}, scrollY: 0, innerHeight: 800});

const from = find('[data-search]'), input = find('input'), palette = find('.palette');
from.focus();
for (const value of ['', '详情']) {
  handlers.keydown({key: '/', target: from, preventDefault() {}});
  assert(palette.open && document.activeElement === input);
  input.value = value;
  const event = {key: 'Escape', target: input, preventDefault() { this.defaultPrevented = true; }};
  palette.onkeydown({...event, isComposing: true});
  assert(palette.open, '输入法组词时交给输入法处理');
  palette.onkeydown(event);
  assert(event.defaultPrevented && !palette.open, '一次 Esc 必须关闭查找面板');
  assert.equal(document.activeElement, from);
}
console.log('PASS  / → Esc 关闭查找、恢复焦点、可重开');

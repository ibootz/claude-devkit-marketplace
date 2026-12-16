// web.js 的路由与快捷键依赖真实布局，改在 Chromium 里测：转调 tech-doc-web-browser.py。
// 没有 uv 时输出 SKIP 退出 0；Chromium 不可用时由 Python 脚本输出 SKIP。
const { spawnSync } = require('node:child_process');
const path = require('node:path');

const root = path.join(__dirname, '..');
const uv = process.platform === 'win32' ? 'uv.exe' : 'uv';
const run = spawnSync(uv, ['run', '--quiet', path.join('tests', 'tech-doc-web-browser.py')],
  { cwd: root, stdio: 'inherit' });
if (run.error && run.error.code === 'ENOENT') {
  console.log('SKIP  未找到 uv，跳过浏览器用例');
  process.exit(0);
}
process.exit(run.status === null ? 1 : run.status);

# hook 边界：各道闸各自拦什么

这份是 devkit-discipline 各道 guard 的**真源**。注入文本里只留一句「闸存在、撞到照 finding 改一次、改完仍拦就报告用户」，各闸的判据、误杀面与自解除方式在这里。

每道闸命中时自己会给完整 finding 与 hint，所以这份主要供两种场合：撞闸后想知道判据边界、以及改 guard 前对照它原本承诺了什么。

<!-- SEC:guards -->

## 六、hook 在时机点强制的规则（撞到时会给出完整细则）

hook 按**拦截对象**收敛：一个对象一道闸，多条违规**一次报清**，撞到照 finding 一次改全。**判据是文本形态匹配或纯计数，而非语义判定**，每道闸都有实测过或已声明的误杀面：finding 明显对不上你的真实意图时按 hint 改一次，改完仍被拦而你确信无害就**报告用户拍板**，不要多轮试探正则边界。

- **`Bash` 的 cwd 纪律**（本插件不设闸）：写 Bash 一律用 `(cd /abs/path && cmd)` / `git -C <path> <cmd>` / 全绝对路径，别发裸 `cd`——`pushd`、`source` 含 cd 的脚本、`eval "cd …"` 同样污染会话 cwd。裸 `cd` 由独立插件 `devkit-cd-blocker` 硬拦（3.26.0 从本插件拆出，可按项目单独停用；它只认「裸 `cd` 开头」一种形态）
- **`Agent`**（`guards/agent-dispatch.js`）校验 `model` / `name` / `description` 的结构：`model` 必填且在 `sonnet` / `opus` / `fable` 内、`name` 的模型前缀与 `model` 一致且合原生正则、插件专用 agent 的 `name` 含其身份词、`description` 必填、有正文、原始串 ≤60 字符且不以角色设定句开头（防 prompt 泄露）。所有判据只读取本次 Agent input，不扫描 prompt。
- **`Write` / `Edit`**（`guards/write-guard.js`）：单一源码文件 >1000 行、当前项目内 `CLAUDE.md` >200 行会给提示；md 文件本次写入的新文本含 ```mermaid、且本会话没调过 `devkit-readable:show-me` 或画图类 skill（skill 名含 `svg-diagram` / `excalidraw`）时也提示一次（4.16.0，4.18.0 起加 `svg-diagram`；skills / references / `.claude/` 下的规约 md 与读不到 transcript 时放行），**同一会话同一文件只提醒一次**（按 `session_id` + 文件绝对路径去重，状态记在系统临时目录；读写失败时照常提醒）。**它挂 `PostToolUse`，触发时文件已经写完了**——不回滚这次写入、也不停住本轮，指望不上它兜底，动笔前就要判断该不该拆（`CLAUDE.md` 拆到 `.claude/rules/{topic}.md`，不要靠压缩正文过闸——那会丢约束）

<!-- /SEC -->

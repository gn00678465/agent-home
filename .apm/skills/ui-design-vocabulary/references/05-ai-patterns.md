# AI Patterns (#86–100)

> Source: Topinspo Design Vocabulary (https://topinspo.design/vocabulary) — Synced 2026-12-01

## 86. Prompt Composer / AI 輸入框 [AI Patterns]
- **ID**: `prompt-composer` | **Problems**: `ai-ui`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=prompt-composer
- **EN**: The multi-line AI input with attachments, model choice, and a send button built in.
- **ZH**: 多行输入，附件、模型选择和发送按钮都在框里
- **Say to AI (EN)**: Turn the one-line input into a composer: a multi-line box with Attach and model chips, plus a round send button.
- **Say to AI (ZH)**: 把单行输入框改成多行 AI 输入框，左下角放附件和模型选择两个小标签，右下角放圆形发送按钮
- **Confused with**: `suggested-prompts`, `slash-command`

## 87. Streaming Text / 流式輸出 [AI Patterns]
- **ID**: `streaming-text` | **Problems**: `ai-ui`, `stiff` | **Link**: https://topinspo.design/vocabulary?term=streaming-text
- **EN**: Showing the answer word by word as it's generated, instead of all at once.
- **ZH**: 边生成边显示回答，而不是等全部写完
- **Say to AI (EN)**: Stream the reply word by word with a blinking caret, so the first words show within 0.15s instead of a blank wait.
- **Say to AI (ZH)**: 回答改成逐字流式输出并带闪烁光标，第一批字在 0.15 秒内出现，不要先空白等很久再一次给全
- **Confused with**: `skeleton`, `thinking-disclosure`

## 88. Thinking Disclosure / 折疊思考過程 [AI Patterns]
- **ID**: `thinking-disclosure` | **Problems**: `ai-ui`, `cramped` | **Link**: https://topinspo.design/vocabulary?term=thinking-disclosure
- **EN**: Folding the model's reasoning into a small "Thought for 4s" row you can open.
- **ZH**: 把推理过程折成一行“思考了 4 秒”，想看再展开
- **Say to AI (EN)**: Fold the reasoning into a single "Thought for 4s" row above the answer that opens on click, so the answer leads.
- **Say to AI (ZH)**: 把推理过程折成回答上方的一行“思考了 4 秒”，点击才展开，让答案排在最前面先被看到
- **Confused with**: `tool-call-steps`, `streaming-text`

## 89. Citation Pill / 引用標註 [AI Patterns]
- **ID**: `citation-pill` | **Problems**: `ai-ui`, `muddy` | **Link**: https://topinspo.design/vocabulary?term=citation-pill
- **EN**: Small numbered markers in the text that link each claim to its source.
- **ZH**: 正文里的小编号，把每句话和来源连起来
- **Say to AI (EN)**: Replace raw URLs with numbered citation pills at the end of the claim and a small source card below the reply.
- **Say to AI (ZH)**: 把正文里的长网址换成句末的小编号引用，回答下方再放一张带标题和网站名的来源小卡片，方便核对
- **Confused with**: `diff-view`, `popover-vs-tooltip`

## 90. Slash Command / 斜槓指令 [AI Patterns]
- **ID**: `slash-command` | **Problems**: `ai-ui`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=slash-command
- **EN**: Typing / in an editor to open a menu of actions right where you're writing.
- **ZH**: 在编辑器里输入 /，就地弹出操作菜单
- **Say to AI (EN)**: Let people type / at the cursor to open Summarize, Translate and Rewrite right there, not under Insert ▸ AI.
- **Say to AI (ZH)**: 支持在光标处输入 / 直接弹出总结、翻译、改写菜单，不用再去顶部菜单栏的插入里一层层翻找
- **Confused with**: `command-palette`, `prompt-composer`

## 91. Diff View / 行內對比 [AI Patterns]
- **ID**: `diff-view` | **Problems**: `ai-ui`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=diff-view
- **EN**: Showing an AI edit inline: removed words struck in red, added words in green.
- **ZH**: 把 AI 的修改标在原文里：删掉的划红线，新加的标绿
- **Say to AI (EN)**: Show the AI rewrite inline in one line: strike removed words in red, tint added words green, with Accept below.
- **Say to AI (ZH)**: 把 AI 改写合成一行显示，删掉的词标红划线，新加的词标绿，下面放接受和拒绝两个按钮
- **Confused with**: `citation-pill`, `semantic-color`

## 92. Undo Toast / 可撤銷提示 [AI Patterns]
- **ID**: `undo-toast` | **Problems**: `ai-ui`, `stiff` | **Link**: https://topinspo.design/vocabulary?term=undo-toast
- **EN**: Doing the action right away and offering Undo, instead of asking "Are you sure?"
- **ZH**: 直接执行操作，再给一个撤销，而不是先问“确定吗”
- **Say to AI (EN)**: Archive the email right away and show a toast with Undo for 5 seconds instead of an "Are you sure?" modal.
- **Say to AI (ZH)**: 点归档就立刻归档，并弹出一条带撤销按钮的提示停留 5 秒，不要先弹窗问“确定要归档吗”
- **Confused with**: `modal-vs-drawer`, `press-state`

## 93. Suggested Prompts / 推薦提問 [AI Patterns]
- **ID**: `suggested-prompts` | **Problems**: `ai-ui`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=suggested-prompts
- **EN**: A few ready-made prompts shown on an empty chat, so people know what to ask.
- **ZH**: 空白对话先给几个现成提问，不用对着输入框发呆
- **Say to AI (EN)**: On an empty chat, show three suggested prompts as chips under the greeting; tapping one fills the input.
- **Say to AI (ZH)**: 空白对话时，在问候语下方放 3 个推荐提问标签，比如“总结”“规划行程”，点一下就填进输入框
- **Confused with**: `empty-state`, `prompt-composer`

## 94. Tool Call Steps / 工具調用步驟 [AI Patterns]
- **ID**: `tool-call-steps` | **Problems**: `ai-ui`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=tool-call-steps
- **EN**: Showing what an agent is doing as a short list of steps with status.
- **ZH**: 把 Agent 正在做的事列成几步，每步带状态
- **Say to AI (EN)**: Replace the spinner and raw logs with one row per tool call, each with a status icon and a plain label.
- **Say to AI (ZH)**: 把转圈和原始日志换成步骤列表，每次工具调用一行，带完成或进行中的状态图标和一句白话说明
- **Confused with**: `thinking-disclosure`, `streaming-text`

## 95. Context Chips / 上下文標籤 [AI Patterns]
- **ID**: `context-chips` | **Problems**: `ai-ui`, `cramped` | **Link**: https://topinspo.design/vocabulary?term=context-chips
- **EN**: Turning referenced files or snippets into compact removable pills above the prompt so your request stays clean.
- **ZH**: 把引用的文件收成输入框上方的可删胶囊，不挤占指令正文
- **Say to AI (EN)**: Display attached files as compact removable context chips (e.g. header.tsx ×) in a neat strip above the prompt text instead of pasting raw file paths inline.
- **Say to AI (ZH)**: 把引用的文件路径做成紧凑可一键删除的上下文小胶囊（如 header.tsx ×）排在输入框上方，让下面的核心指令保持干净一行
- **Confused with**: `prompt-composer`, `citation-pill`

## 96. Approval Gate / 人工確認節點 [AI Patterns]
- **ID**: `approval-gate` | **Problems**: `ai-ui`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=approval-gate
- **EN**: Pausing an AI agent with a structured confirmation card before irreversible or external actions run.
- **ZH**: 高危操作前弹出结构化确认卡，由人点确认再让 AI 执行
- **Say to AI (EN)**: Before the agent sends external emails or modifies data, pause with a structured approval card listing the exact impact and clear Reject / Approve buttons.
- **Say to AI (ZH)**: AI 外发或删改等高危动作前，弹出独立结构化确认卡写明影响范围，并配 Reject / Approve 按钮
- **Confused with**: `tool-call-steps`, `undo-toast`

## 97. Structured Output / 結構化輸出 [AI Patterns]
- **ID**: `structured-output` | **Problems**: `no-hierarchy`, `ai-ui` | **Link**: https://topinspo.design/vocabulary?term=structured-output
- **EN**: Rendering extracted entities as a typed UI card with direct actions instead of chatty filler prose.
- **ZH**: 把提取出的日程或数据做成结构化卡片，别吐大段客套废话
- **Say to AI (EN)**: Render extracted events or receipts as a compact typed card with a direct action button instead of chatty prose.
- **Say to AI (ZH)**: AI 提取日程、账单等结果时直接渲染成带字段层级与操作按钮的结构化卡片，去掉开头客套废话和散乱长句
- **Confused with**: `approval-gate`, `tool-call-steps`

## 98. Ghost Text / 幽靈補全 [AI Patterns]
- **ID**: `ghost-text` | **Problems**: `ai-ui`, `cramped` | **Link**: https://topinspo.design/vocabulary?term=ghost-text
- **EN**: Previewing AI text completions inline in muted gray after the caret with a quiet Tab hint instead of a blocking popup.
- **ZH**: 把 AI 续写以浅灰接在光标后配 Tab 提示，不弹框挡正文
- **Say to AI (EN)**: Show inline predictive completions in muted gray after the caret with a quiet Tab cap instead of a blocking popup.
- **Say to AI (ZH)**: AI 预测补全直接以浅灰字同基线接在光标后，末尾挂极轻 Tab 键帽提示采纳，不弹遮挡下文的下拉菜单
- **Confused with**: `streaming-text`, `combobox`

## 99. Response Versions / 生成版本切換 [AI Patterns]
- **ID**: `response-versions` | **Problems**: `ai-ui`, `cramped` | **Link**: https://topinspo.design/vocabulary?term=response-versions
- **EN**: Keeping regenerated AI drafts inside one message card with a compact ‹ 2/3 › switcher instead of flooding the thread.
- **ZH**: 重新生成时用 2/3 在原位翻看版本，不覆盖旧稿也不刷屏
- **Say to AI (EN)**: Keep regenerated AI replies inside one message card with an inline ‹ 2/3 › stepper instead of stacking duplicates.
- **Say to AI (ZH)**: AI 重新生成时保留单条回复卡，在底部放 ‹ 2/3 › 紧凑步进器原地对照，别堆叠重复消息
- **Confused with**: `undo-toast`, `structured-output`

## 100. Voice Input / 語音輸入波形 [AI Patterns]
- **ID**: `voice-input` | **Problems**: `ai-ui`, `stiff` | **Link**: https://topinspo.design/vocabulary?term=voice-input
- **EN**: Confirming live audio capture with reactive monochrome waveform bars, elapsed duration, and clear cancel/send controls.
- **ZH**: 用实时律动的单色声波、等宽计时与取消确认键，反馈语音收音状态
- **Say to AI (EN)**: Replace static Listening dots with reactive monochrome waveform bars, a tabular timer, and clear cancel/send buttons.
- **Say to AI (ZH)**: 语音输入条别只放静态红点，改成实时律动的单色微声波条，配等宽计时器和清晰的取消、确认按钮
- **Confused with**: `prompt-composer`, `streaming-text`

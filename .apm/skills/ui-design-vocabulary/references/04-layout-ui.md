# Layout & UI (#61–85)

> Source: Topinspo Design Vocabulary (https://topinspo.design/vocabulary) — Synced 2026-12-01

## 61. Button Hierarchy / 按鈕主次 [Layout & UI]
- **ID**: `button-hierarchy` | **Problems**: `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=button-hierarchy
- **EN**: One primary button per area; secondary actions step down to outline or text.
- **ZH**: 一个区域只有一个主按钮，次要操作退成描边或文字链接
- **Say to AI (EN)**: Keep Start free trial as the one solid button and turn Book a demo into a plain text link right beside it.
- **Say to AI (ZH)**: 开始试用保留为唯一的实心主按钮，预约演示改成旁边的一行文字链接，让下一步只有一个明显选择
- **Confused with**: `accent`, `hierarchy`

## 62. Touch Target / 點擊熱區 [Layout & UI]
- **ID**: `touch-target` | **Problems**: `cramped`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=touch-target
- **EN**: Keeping an icon visually small while giving its clickable hitbox at least 40×40px.
- **ZH**: 保持图标纤细，但把周围的可点击区域扩大到至少 40px
- **Say to AI (EN)**: Keep the toolbar icons crisp at 15px, but expand each icon button's hit area to 40×40px so tapping never feels cramped.
- **Say to AI (ZH)**: 顶部图标保持 15px 纤细视觉，但把每个按钮的可点击热区扩大到 40×40px，点按更顺手不容易误触
- **Confused with**: `padding`, `gap`

## 63. Empty State / 空狀態 [Layout & UI]
- **ID**: `empty-state` | **Problems**: `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=empty-state
- **EN**: What a screen shows before there's any data: what this is, and how to start.
- **ZH**: 还没有数据时的页面，说清这是什么、怎么开始
- **Say to AI (EN)**: Replace the bare empty text with a small icon, one line explaining what goes here, and a New collection button.
- **Say to AI (ZH)**: 把光秃秃的一行空提示补成小图标、一句说明这里放什么，再加一个“新建收藏夹”按钮引导下一步
- **Confused with**: `skeleton`, `inline-validation`

## 64. Inline Validation / 即時校驗 [Layout & UI]
- **ID**: `inline-validation` | **Problems**: `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=inline-validation
- **EN**: Showing an error right under the field it belongs to, as soon as it's clear.
- **ZH**: 报错直接出现在对应输入框下面，不用回头找
- **Say to AI (EN)**: Show the mismatch error right under the Confirm field and outline that field in red, not at the top of the card.
- **Say to AI (ZH)**: 把“两次密码不一致”的报错直接放到确认密码框下方，并把这个输入框描红，不要只在卡片顶部提示
- **Confused with**: `empty-state`, `proximity`

## 65. Skeleton / 骨架屏 [Layout & UI]
- **ID**: `skeleton` | **Problems**: `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=skeleton
- **EN**: Gray placeholders in the shape of the content while it loads.
- **ZH**: 加载时先按内容的形状显示灰色占位
- **Say to AI (EN)**: While the post loads, show placeholders in its final layout (avatar, name, two lines) instead of a spinner.
- **Say to AI (ZH)**: 内容加载时按最终布局显示灰色占位（头像、名字、两行正文），不要在空卡片里转圈，加载完原位替换
- **Confused with**: `empty-state`, `streaming-text`

## 66. Popover vs. Tooltip / 浮層與提示 [Layout & UI]
- **ID**: `popover-vs-tooltip` | **Problems**: `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=popover-vs-tooltip
- **EN**: A tooltip only labels something. Anything you can click belongs in a popover.
- **ZH**: 提示只放一句说明，能点的东西放进浮层
- **Say to AI (EN)**: Keep tooltips to a short label, and put the share link field and Copy button in a popover that stays open.
- **Say to AI (ZH)**: 提示只放一句短说明，分享链接和复制按钮放进点击展开、常驻不消失的浮层里
- **Confused with**: `modal-vs-drawer`, `command-palette`

## 67. Modal vs. Drawer / 彈窗與抽屜 [Layout & UI]
- **ID**: `modal-vs-drawer` | **Problems**: `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=modal-vs-drawer
- **EN**: A modal interrupts everything. A drawer slides in from the side and keeps the page in view.
- **ZH**: 弹窗会打断一切，抽屉从侧边滑出，页面还看得见
- **Say to AI (EN)**: Open task details in a drawer on the right so the task list stays readable, and save modals for confirmations.
- **Say to AI (ZH)**: 任务详情改成从右侧滑出的抽屉，左边的任务列表依然看得清，居中弹窗只留给需要确认的操作
- **Confused with**: `popover-vs-tooltip`, `shared-element`

## 68. Tabs vs. Segmented / 標籤頁與分段器 [Layout & UI]
- **ID**: `tabs-vs-segmented` | **Problems**: `hard-to-name`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=tabs-vs-segmented
- **EN**: Tabs switch between pages. A segmented control switches the view of the same data.
- **ZH**: 标签页切换不同页面，分段器切换同一份数据的视图
- **Say to AI (EN)**: Keep Overview, Reports and Settings as tabs, and make 7D, 30D and 90D a small segmented control by the number.
- **Say to AI (ZH)**: 页面切换保留为标签页，7D、30D、90D 改成数字旁边的小分段器，别让它看起来像第二排导航
- **Confused with**: `switch-vs-checkbox`, `button-hierarchy`

## 69. Switch vs. Checkbox / 開關與複選框 [Layout & UI]
- **ID**: `switch-vs-checkbox` | **Problems**: `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=switch-vs-checkbox
- **EN**: A switch takes effect immediately. A checkbox waits until you submit.
- **ZH**: 开关立刻生效，复选框要等提交才生效
- **Say to AI (EN)**: Use a switch for Auto-save because it applies right away, and a checkbox for terms that only count on Save.
- **Say to AI (ZH)**: 自动保存用开关，拨一下立刻生效；同意条款用复选框，点了保存才算数，别把控件用反
- **Confused with**: `tabs-vs-segmented`, `inline-validation`

## 70. Command Palette / 命令面板 [Layout & UI]
- **ID**: `command-palette` | **Problems**: `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=command-palette
- **EN**: A searchable list of every action, opened with ⌘K.
- **ZH**: 按 ⌘K 打开，可以搜索所有操作的列表
- **Say to AI (EN)**: Add a ⌘K command palette that filters every action as you type, so Export as PDF is one search away.
- **Say to AI (ZH)**: 加一个 ⌘K 命令面板，输入几个字就能筛出所有操作，导出 PDF 不用再一层层翻菜单
- **Confused with**: `popover-vs-tooltip`, `tabs-vs-segmented`

## 71. Bento Grid / 便當盒佈局 [Layout & UI]
- **ID**: `bento-grid` | **Problems**: `no-hierarchy`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=bento-grid
- **EN**: A grid of different-sized tiles, sized by how much each item matters.
- **ZH**: 大小不一的方块网格，越重要的格子越大
- **Say to AI (EN)**: Turn four equal tiles into a bento grid: make Revenue the large tile with a bigger number, keep the rest small.
- **Say to AI (ZH)**: 把四个一样大的格子改成便当盒布局，收入做成数字更大的主格，团队、在线率、结算做成旁边的小格
- **Confused with**: `hierarchy`, `nested-cards`

## 72. Progressive Disclosure / 漸進式披露 [Layout & UI]
- **ID**: `progressive-disclosure` | **Problems**: `cramped`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=progressive-disclosure
- **EN**: Showing only the essential choices upfront and tucking rarely used settings behind a quiet toggle.
- **ZH**: 首屏只留常用项，把低频高级选项收进折叠入口
- **Say to AI (EN)**: Keep only the 2 most common export controls upfront and fold low-frequency settings (scale, color profile, metadata) behind a clean Advanced options disclosure row.
- **Say to AI (ZH)**: 首屏只保留最常用的 2 个核心参数，把缩放、色彩配置、元数据这类低频设置收进底部的 Advanced options 折叠入口，减少首屏干扰
- **Confused with**: `thinking-disclosure`, `empty-state`

## 73. Combobox / 可搜下拉框 [Layout & UI]
- **ID**: `combobox` | **Problems**: `hard-to-name`, `cramped` | **Link**: https://topinspo.design/vocabulary?term=combobox
- **EN**: A dropdown with a live search box pinned at the top so long option lists narrow down as you type.
- **ZH**: 把搜索框放进下拉菜单顶部，选项再多也能打字秒找
- **Say to AI (EN)**: Replace the plain scrolling dropdown with a combobox: pin a live search input at the top of the panel that filters options as you type and highlights the top match.
- **Say to AI (ZH)**: 把普通长下拉列表换成可搜下拉框（Combobox），在面板顶部固定实时过滤输入框，输入关键词即时筛选选项并高亮匹配项
- **Confused with**: `command-palette`, `popover-vs-tooltip`

## 74. Input Affix / 輸入框前後綴 [Layout & UI]
- **ID**: `input-affix` | **Problems**: `cramped`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=input-affix
- **EN**: Pinning fixed prefixes or units inside an input so users only type the core value without guessing format.
- **ZH**: 在输入框内固定协议或单位前后缀，只填核心内容不猜格式
- **Say to AI (EN)**: Move format notes like (USD) or (without https://) out of the field label and into fixed muted prefix/suffix slots inside the input.
- **Say to AI (ZH)**: 把单位和协议做成输入框内固定的浅灰前后缀（$ / USD、https://），删掉标题括号备注，减少填错
- **Confused with**: `inline-validation`, `shortcut-hint`

## 75. Split Button / 組合按鈕 [Layout & UI]
- **ID**: `split-button` | **Problems**: `cramped`, `no-hierarchy`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=split-button
- **EN**: Combining a primary action and its secondary variants into one button with a dropdown chevron on the right.
- **ZH**: 保留常用次级操作，把多余的同组变体收进主按钮下拉
- **Say to AI (EN)**: Keep common secondary actions like Preview and Save draft outside, and fold extra variants (Schedule, Export) into one right-aligned split button (Publish | ▾).
- **Say to AI (ZH)**: 保留 Preview 和 Save draft，只把多余的定时与导出变体收进右侧组合主按钮（Publish | ▾）
- **Confused with**: `button-hierarchy`, `popover-vs-tooltip`

## 76. Breadcrumb / 麵包屑導航 [Layout & UI]
- **ID**: `breadcrumb` | **Problems**: `no-hierarchy`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=breadcrumb
- **EN**: Showing the clickable parent trail above nested pages so users always know where they are and can jump back up.
- **ZH**: 用轻量的层级路径标清当前位置，深层页面能一键退回上级
- **Say to AI (EN)**: Add a muted breadcrumb trail (Workspace › Billing › Permissions) to nested pages with subtle chevrons and bold current page text so users can orient and jump back up.
- **Say to AI (ZH)**: 给深层页面顶部加上面包屑路径（Workspace › Billing › Permissions），上级弱化可点、当前页加粗
- **Confused with**: `tabs-vs-segmented`, `sticky-header`

## 77. Step Indicator / 步驟條 [Layout & UI]
- **ID**: `step-indicator` | **Problems**: `no-hierarchy`, `ai-ui` | **Link**: https://topinspo.design/vocabulary?term=step-indicator
- **EN**: A multi-step progress rail that clearly separates completed, current, and upcoming states so users always know where they are.
- **ZH**: 用完成、当前与待办三态串联多步流程，一眼看清走到哪一步
- **Say to AI (EN)**: Style multi-step progress rails with 3 clear states: muted check for done, active progress ring for current, and light dashed ring for upcoming.
- **Say to AI (ZH)**: 多步流程步骤条按已完成浅灰对勾退让、当前步进度弧环聚焦、待办步虚线细环弱化拉开层级，并用 1px 细轨串联
- **Confused with**: `breadcrumb`, `tabs-vs-segmented`

## 78. Selection Card / 選項卡片 [Layout & UI]
- **ID**: `selection-card` | **Problems**: `no-hierarchy`, `hard-to-name`, `ai-ui` | **Link**: https://topinspo.design/vocabulary?term=selection-card
- **EN**: Turning radio options into full-card click targets with a crisp active ring and subtle surface tint.
- **ZH**: 把带说明的单选项做成整卡热区，用浅强调底标清当前项
- **Say to AI (EN)**: Wrap rich radio options in full-width selection cards with a soft accent tint, crisp 1px border, and filled dot.
- **Say to AI (ZH)**: 带副标题或价格的单选项做成整块可点选项卡片，选中项用浅强调底配 1px 细边与实心点，未选项白底极细边
- **Confused with**: `switch-vs-checkbox`, `nested-cards`

## 79. OTP Input / 分格驗證碼 [Layout & UI]
- **ID**: `otp-input` | **Problems**: `cramped`, `hard-to-name`, `ai-ui` | **Link**: https://topinspo.design/vocabulary?term=otp-input
- **EN**: Splitting verification codes into grouped single-character cells with a clear active slot ring.
- **ZH**: 把六位验证码拆成 3+3 独立字格并高亮当前输入位
- **Say to AI (EN)**: Split 6-digit verification codes into 3 + 3 character cells with a soft accent focus ring on the active slot.
- **Say to AI (ZH)**: 六位验证码别塞进普通单行输入框，拆成 3+3 分组的独立圆角字格，并给当前输入格加轻强调聚焦光环
- **Confused with**: `input-affix`, `tabular-numbers`

## 80. Inline Edit / 就地編輯 [Layout & UI]
- **ID**: `inline-edit` | **Problems**: `cramped`, `muddy`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=inline-edit
- **EN**: Rendering editable titles as plain text at rest and revealing a quiet focus frame only when clicked.
- **ZH**: 可改名标题平时保持干净纯文字，点击再在原位轻聚焦编辑
- **Say to AI (EN)**: Show editable titles as clean plain text at rest instead of a fixed input and Save button; focus inline on click.
- **Say to AI (ZH)**: 去掉顶栏常驻的硬边框输入框和保存钮，平时直接显示纯标题，点击原位轻聚焦编辑并自动保存
- **Confused with**: `input-affix`, `progressive-disclosure`

## 81. Secret Field / 密鑰脫敏框 [Layout & UI]
- **ID**: `secret-field` | **Problems**: `muddy`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=secret-field
- **EN**: Masking API keys and tokens in a compact monospace bar with inline reveal and copy icon controls.
- **ZH**: 用等宽掩码收起密钥中段，并把查看与复制图标集成进输入框内
- **Say to AI (EN)**: Mask sensitive keys as monospace tk_live_••••4e9a inside one compact bar with inline reveal and copy icon buttons.
- **Say to AI (ZH)**: 把明文密钥改成等宽字体并掩码隐藏中段只留首尾，把查看和复制微图标收进框内右侧，去掉外挂大按钮
- **Confused with**: `input-affix`, `middle-truncation`

## 82. Range Slider / 區間滑塊 [Layout & UI]
- **ID**: `range-slider` | **Problems**: `hard-to-name`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=range-slider
- **EN**: Showing an active track span between dual tactile thumbs with live formatted values and clear min-to-max bounds.
- **ZH**: 用双圆柄夹出高亮激活区段，配上实时等宽区间值与首尾刻度边界
- **Say to AI (EN)**: Build range sliders with a recessed track, highlighted active span, tactile thumbs, live formatted values, and bounds.
- **Say to AI (ZH)**: 区间滑块用浅凹轨道配双柄间的高亮激活段和微投影圆柄，上方放格式化实时区间值，下方标清首尾刻度
- **Confused with**: `input-affix`, `tabs-vs-segmented`

## 83. Dropzone / 文件投放區 [Layout & UI]
- **ID**: `dropzone` | **Problems**: `hard-to-name`, `cramped` | **Link**: https://topinspo.design/vocabulary?term=dropzone
- **EN**: Replacing bare native file inputs with a centered dashed target that clarifies drag support, formats, and size limits.
- **ZH**: 用居中极细虚线投放区替代原生选文件按钮，标清支持格式与上限
- **Say to AI (EN)**: Replace bare file inputs with a centered hairline dashed dropzone showing an upload icon, drag cue, and size limits.
- **Say to AI (ZH)**: 把原生选文件按钮换成居中 1.25px 极细虚线投放区，配上传图标、一句拖放引导与允许的格式体积限制
- **Confused with**: `empty-state`, `input-affix`

## 84. Split Pane / 分欄拖拽條 [Layout & UI]
- **ID**: `split-pane` | **Problems**: `hard-to-name`, `muddy` | **Link**: https://topinspo.design/vocabulary?term=split-pane
- **EN**: Keeping resizable panes on a clean 1px hairline inside an invisible grab zone, revealing the drag handle on hover.
- **ZH**: 平时保持 1px 细线，悬停热区再现拖拽微柄，告别粗分隔
- **Say to AI (EN)**: Keep resizable panes on a clean 1px hairline inside a 14px grab zone, revealing the handle pill only on hover or drag.
- **Say to AI (ZH)**: 左右分栏平时保持 1px 极细线配 14px 隐形热区，悬停或拖拽时再浮现居中微柄实时调宽
- **Confused with**: `hairline-border`, `bento-grid`

## 85. Character Counter / 字數限制提示 [Layout & UI]
- **ID**: `character-counter` | **Problems**: `hard-to-name`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=character-counter
- **EN**: Showing live remaining count inside a constrained field and softly highlighting the exact overflowing characters.
- **ZH**: 在限制字数的输入框内实时提示余量，并精准高亮超出的尾部字符
- **Say to AI (EN)**: Place a compact circular counter inside constrained text fields and tint only the exact overflowing tail characters.
- **Say to AI (ZH)**: 在限字输入框右下角放微圆环与等宽剩余字数，超限时转红显示负数并只给超出的尾部字符铺淡红底高亮
- **Confused with**: `inline-validation`, `input-affix`

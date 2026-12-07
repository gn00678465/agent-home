# Color (#21–28), Shape (#29–39) & Depth (#40–47)

> Source: Topinspo Design Vocabulary (https://topinspo.design/vocabulary) — Synced 2026-12-01

## 21. Accent / 強調色 [Color]
- **ID**: `accent` | **Problems**: `no-hierarchy`, `muddy` | **Link**: https://topinspo.design/vocabulary?term=accent
- **EN**: One color saved for the single most important action.
- **ZH**: 把颜色只留给最重要的那一个操作
- **Say to AI (EN)**: Turn secondary actions into neutral white controls and save your one accent color solely for the Publish CTA.
- **Say to AI (ZH)**: 把筛选、排序等次要按钮退成中性白底细描边，强调色只留给唯一的主按钮 Publish，一眼锁定重点
- **Confused with**: `semantic-color`, `contrast`

## 22. Contrast / 對比度 [Color]
- **ID**: `contrast` | **Problems**: `muddy` | **Link**: https://topinspo.design/vocabulary?term=contrast
- **EN**: How clearly text stands out from its background, measured as a ratio.
- **ZH**: 文字和背景能分得多清楚，用比值来衡量
- **Say to AI (EN)**: Raise text contrast on white: set titles to #171717 (18:1) and secondary meta to #737373 (4.7:1, above 4.5:1).
- **Say to AI (ZH)**: 提高白底对比度：标题用 #171717（18:1），次要文字用 #737373（4.7:1，过 4.5:1 底线）
- **Confused with**: `muted-text`, `accent`

## 23. Muted Text / 弱化文字 [Color]
- **ID**: `muted-text` | **Problems**: `no-hierarchy`, `muddy` | **Link**: https://topinspo.design/vocabulary?term=muted-text
- **EN**: Secondary text in a softer gray, so the main content leads.
- **ZH**: 次要信息用更浅的灰，让主要内容先被读到
- **Say to AI (EN)**: Keep comment body #171717, step names and Reply down to #737373, and mute timestamps and counts to #a3a3a3.
- **Say to AI (ZH)**: 评论正文保持 #171717，作者与操作降到 #737373，时间和回复数退到 #a3a3a3，让正文先跳出来
- **Confused with**: `contrast`, `hierarchy`

## 24. Semantic Color / 語義色 [Color]
- **ID**: `semantic-color` | **Problems**: `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=semantic-color
- **EN**: Colors that carry meaning: green for success, amber for warning, red for errors.
- **ZH**: 带含义的颜色：绿是成功，黄是警告，红是出错
- **Say to AI (EN)**: Color status pills by meaning: green for Passed, amber for 90% used, red for Failed; keep the rest neutral.
- **Say to AI (ZH)**: 状态标签按语义上色：通过用绿、90% 额度用琥珀黄、失败用红，卡片其余文字和结构一律保持中性灰
- **Confused with**: `accent`, `contrast`

## 25. Tint & Shade / 同色明暗階 [Color]
- **ID**: `tint-and-shade` | **Problems**: `muddy`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=tint-and-shade
- **EN**: Pairing a light tinted surface with a deep shade of the same hue instead of shouting with raw solid fills.
- **ZH**: 用同一色相的浅底配深字，替代刺眼的纯色块
- **Say to AI (EN)**: Replace heavy 100% solid fills on status pills, banners, and active tags with a light tint background (~8% hue), a faint matching hairline border, and deep shade text from the same hue.
- **Say to AI (ZH)**: 把状态标签、提示条和选中态的高饱和纯色底换成同色相的浅底、极细同色描边和深色文字，去掉刺眼色块，保证清晰好读
- **Confused with**: `accent`, `semantic-color`

## 26. Disabled State / 禁用態 [Color]
- **ID**: `disabled-state` | **Problems**: `muddy`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=disabled-state
- **EN**: Flattening inactive controls into matte muted surfaces with zero elevation so they never look clickable.
- **ZH**: 禁用按钮退为浅灰平底并去掉投影，不让人误以为能点
- **Say to AI (EN)**: Style disabled controls as a flat matte light-gray surface (#f2f2f2) with muted text and zero shadow instead of dimming dark buttons with opacity.
- **Say to AI (ZH)**: 把禁用控件改成哑光浅灰底（#f2f2f2）、弱化文字并去掉投影，不要只把深色按钮降半透明，让不可点状态与旁边可点控件一眼区分
- **Confused with**: `muted-text`, `button-hierarchy`

## 27. Destructive Action / 危險操作 [Color]
- **ID**: `destructive-action` | **Problems**: `no-hierarchy`, `ai-ui` | **Link**: https://topinspo.design/vocabulary?term=destructive-action
- **EN**: Isolating irreversible actions like Delete behind a divider with restrained crimson styling so users never click them by slip.
- **ZH**: 把删除等不可逆项用细线隔开并转克制警示红，防止手滑误点
- **Say to AI (EN)**: Isolate destructive menu items like Delete at the bottom below a hairline divider with restrained crimson text and icon instead of blending them in.
- **Say to AI (ZH)**: 把操作菜单里的删除项放到底部并用细线留白隔开，文字和图标改用克制警示红，别和常规操作黑字紧挨混排
- **Confused with**: `semantic-color`, `button-hierarchy`

## 28. Status Dot / 狀態指示點 [Color]
- **ID**: `status-dot` | **Problems**: `muddy`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=status-dot
- **EN**: Pairing a crisp 6px semantic dot with calm neutral text instead of loud full-color status pills.
- **ZH**: 用 6px 语义小圆点配中性文字，替代满屏喧闹的彩色状态胶囊
- **Say to AI (EN)**: Replace loud colored status pills with uniform 6px semantic dots, a subtle matching halo, and calm neutral text.
- **Say to AI (ZH)**: 把大块彩色状态标签换成统一的 6px 语义小圆点配淡色外晕与中性深字，让主标题更清晰
- **Confused with**: `semantic-color`, `tint-and-shade`

## 29. Border Radius / 圓角 [Shape]
- **ID**: `border-radius` | **Problems**: `muddy` | **Link**: https://topinspo.design/vocabulary?term=border-radius
- **EN**: How rounded the corners are. Smaller, consistent radii look more precise.
- **ZH**: 边角有多圆，小一点、统一一点会更利落
- **Say to AI (EN)**: Unify corners to one crisp system: 12px on the card and 8px on inputs and buttons instead of 24px and pills.
- **Say to AI (ZH)**: 把圆角收到同一套克制体系：卡片统一用 12px，输入框和按钮用 8px，去掉 24px 大圆角与胶囊
- **Confused with**: `concentric-radius`, `nested-cards`

## 30. Concentric Radius / 同心圓角 [Shape]
- **ID**: `concentric-radius` | **Problems**: `muddy` | **Link**: https://topinspo.design/vocabulary?term=concentric-radius
- **EN**: A nested corner's radius equals the outer radius minus the padding between them.
- **ZH**: 内层圆角等于外层圆角减去两者之间的间距
- **Say to AI (EN)**: Set the inner cover radius to outer radius minus padding (20 − 10 = 10px) so the corner gap stays uniform.
- **Say to AI (ZH)**: 把内图圆角设成外卡片圆角减去内边距（20 − 10 = 10px），让四角缝隙与直边一样匀称
- **Confused with**: `border-radius`, `padding`

## 31. Nested Cards / 卡片套娃 [Shape]
- **ID**: `nested-cards` | **Problems**: `muddy`, `cramped` | **Link**: https://topinspo.design/vocabulary?term=nested-cards
- **EN**: Cards inside cards inside cards. Each layer adds a border, a shadow, and lost space.
- **ZH**: 卡片里套卡片，每多一层就多一圈边框、阴影和浪费的空间
- **Say to AI (EN)**: Flatten to one card: remove the nested borders and shadows, and group the rows with space and one hairline.
- **Say to AI (ZH)**: 压平成单层卡片，去掉里面多余的嵌套边框与阴影，用留白和一条 0.5px 细线自然分开各组信息
- **Confused with**: `hairline-border`, `divider-vs-space`

## 32. Hairline Border / 極細描邊 [Shape]
- **ID**: `hairline-border` | **Problems**: `muddy` | **Link**: https://topinspo.design/vocabulary?term=hairline-border
- **EN**: A very thin, low-contrast border that outlines without weighing anything down.
- **ZH**: 很细、很淡的边框，勾出轮廓又不显得重
- **Say to AI (EN)**: Replace the heavy 1.5px #a3a3a3 border with a crisp 0.5px rgb(0 0 0 / 10%) hairline without adding shadow.
- **Say to AI (ZH)**: 把 1.5px 的 #a3a3a3 粗边框换成 0.5px、10% 黑的极细描边，不额外加阴影，轮廓更轻巧
- **Confused with**: `layered-shadow`, `divider-vs-space`

## 33. Optical Alignment / 視覺對齊 [Shape]
- **ID**: `optical-alignment` | **Problems**: `muddy` | **Link**: https://topinspo.design/vocabulary?term=optical-alignment
- **EN**: Nudging a shape so it looks centered, even if the math says it already is.
- **ZH**: 把图形挪一点点，让它看起来居中，而不只是数值上居中
- **Say to AI (EN)**: The play icon looks left-heavy in its circle; nudge it 3px right so its visual weight sits dead center.
- **Say to AI (ZH)**: 圆按钮里的播放三角看着偏左，向右微调 3px，让视觉重心而不是外框几何中心落在圆心正中
- **Confused with**: `concentric-radius`, `padding`

## 34. Avatar Stack / 疊加頭像組 [Shape]
- **ID**: `avatar-stack` | **Problems**: `cramped`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=avatar-stack
- **EN**: Overlapping collaborator avatars with a crisp white cutout ring and overflow counter to save horizontal space.
- **ZH**: 多人头像负间距叠放并加白边切割，省空间又不粘连
- **Say to AI (EN)**: Group the collaborator avatars into an overlapping stack (-8px margin) with a crisp 2px white ring around each circle and a compact +3 overflow badge at the end.
- **Say to AI (ZH)**: 把平铺的成员头像收拢成负间距（-8px）叠加头像组，每颗外圈加 2px 白色切割边避免粘连，多余人数用末尾 +3 胶囊收口
- **Confused with**: `gap`, `border-radius`

## 35. Icon Container / 圖標容器 [Shape]
- **ID**: `icon-container` | **Problems**: `muddy`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=icon-container
- **EN**: Placing varied icons inside uniform soft-tinted square tiles so list rows share a steady, grounded left edge.
- **ZH**: 把形状各异的图标装进统一圆角底托，左侧纵轴整齐稳重
- **Say to AI (EN)**: Place each list icon inside a uniform 30×30 rounded tile (8px radius, soft gray fill, hairline inner border) so varied silhouettes align cleanly down the column.
- **Say to AI (ZH)**: 把列表里裸放的图标装进统一 30×30 浅灰圆角底托（8px 圆角 + 极细内描边），让不同形状图标视觉重量统一
- **Confused with**: `optical-alignment`, `avatar-stack`

## 36. Badge Counter / 數字角標 [Shape]
- **ID**: `badge-counter` | **Problems**: `cramped`, `muddy` | **Link**: https://topinspo.design/vocabulary?term=badge-counter
- **EN**: Capping large counts at 99+ in an adaptive pill and hiding zero badges so navigation stays crisp and scannable.
- **ZH**: 数字角标超 99 封顶且自适应撑开，数量为 0 直接隐藏
- **Say to AI (EN)**: Cap notification counters at 99+ inside a height-locked adaptive pill (tabular-nums), use calm neutral tones for secondary counts, and hide the badge completely when count is 0.
- **Say to AI (ZH)**: 把数字角标改成定高自适应胶囊（等宽数字），超 99 封顶为 99+，数量为 0 直接隐藏不占噪点
- **Confused with**: `tabular-numbers`, `avatar-stack`

## 37. Aspect Ratio / 畫幅比例 [Shape]
- **ID**: `aspect-ratio` | **Problems**: `cramped`, `muddy` | **Link**: https://topinspo.design/vocabulary?term=aspect-ratio
- **EN**: Locking media frames to a consistent ratio with cover cropping so artwork never stretches and card grids stay flush.
- **ZH**: 统一卡片图片长宽比并居中无损裁切，画面不变形且底边齐平
- **Say to AI (EN)**: Lock media cards to a uniform 4:3 aspect-ratio with object-fit: cover so images never stretch and adjacent card baselines align flush.
- **Say to AI (ZH)**: 给卡片图片统一锁死 4:3 比例并加 object-fit: cover 居中裁切，别硬拉宽高导致变形与参差不齐
- **Confused with**: `line-clamp`, `border-radius`

## 38. Segmented Bar / 分段占比條 [Shape]
- **ID**: `segmented-bar` | **Problems**: `cramped`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=segmented-bar
- **EN**: Combining multiple category proportions into one segmented capsule track with crisp gaps and a compact legend.
- **ZH**: 把多项占比合进单条分段胶囊，留 2px 间隙并配一行紧凑图例
- **Say to AI (EN)**: Merge stacked bars into one 8px segmented capsule with 2px gaps, pill outer caps, 2px inner radii, and one legend row.
- **Say to AI (ZH)**: 把多条独立进度条合进单条 8px 分段胶囊，段间留 2px 间隙并配外大内小圆角与底部一行紧凑图例
- **Confused with**: `step-indicator`, `status-dot`

## 39. Sparkline / 迷你趨勢線 [Shape]
- **ID**: `sparkline` | **Problems**: `cramped`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=sparkline
- **EN**: Stripping axes and gridlines from small metric cards so one clean inline curve communicates the trend at a glance.
- **ZH**: 去掉小卡片里的坐标轴与网格线，用一条迷你曲线直观呈现走势
- **Say to AI (EN)**: Strip axes, ticks, and gridlines inside compact KPI cards, leaving a clean 1.5px monochrome sparkline with an end dot.
- **Say to AI (ZH)**: 紧凑指标卡里去掉纵横坐标轴、刻度和网格线，只保留 1.5px 单色迷你趋势线、淡灰底部渐变和末端当前点
- **Confused with**: `segmented-bar`, `bento-grid`

## 40. Layered Shadow / 多層陰影 [Depth]
- **ID**: `layered-shadow` | **Problems**: `muddy` | **Link**: https://topinspo.design/vocabulary?term=layered-shadow
- **EN**: Several faint shadows stacked together, so a lifted card looks soft instead of smudged.
- **ZH**: 几层很淡的阴影叠在一起，浮起来但不发脏
- **Say to AI (EN)**: Replace the single dark smudge with 4 faint shadow layers (1, 3, 6, 12px at 5%) plus a soft hairline ring.
- **Say to AI (ZH)**: 把单层黑影换成 4 层极淡投影（1/3/6/12px，5% 透明）加细描边，浮起更通透
- **Confused with**: `hairline-border`, `scrim`

## 41. Scrim / 遮罩層 [Depth]
- **ID**: `scrim` | **Problems**: `muddy`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=scrim
- **EN**: A translucent dark veil behind a dialog that dims the page so focus stays in front.
- **ZH**: 弹窗背后盖一层半透明深色遮罩，压暗页面让视线聚焦
- **Say to AI (EN)**: Add a 26% dark scrim behind the open modal so the page recedes and focus locks onto the dialog.
- **Say to AI (ZH)**: 给弹窗背后加一层 26% 透明度的深色遮罩，压暗底层列表，让视线一眼锁定在弹窗上
- **Confused with**: `layered-shadow`, `modal-vs-drawer`

## 42. Edge Fade / 邊緣漸隱 [Depth]
- **ID**: `edge-fade` | **Problems**: `cramped`, `muddy` | **Link**: https://topinspo.design/vocabulary?term=edge-fade
- **EN**: A soft gradient mask on scrollable edges that prevents harsh text cuts and hints at more content.
- **ZH**: 用渐隐遮罩柔化滚动边缘，既不截断文字又提示可滑动
- **Say to AI (EN)**: Fade the right 56px of the horizontal chip bar with a CSS mask-image gradient so overflowing tags never clip mid-word.
- **Say to AI (ZH)**: 给横向标签栏右侧加 56px 的 mask-image 渐隐遮罩，避免文字在边缘被生硬截断，同时暗示可以滑动
- **Confused with**: `line-clamp`, `scrim`

## 43. Sticky Header / 吸頂層級 [Depth]
- **ID**: `sticky-header` | **Problems**: `muddy`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=sticky-header
- **EN**: Adding a subtle hairline and soft downward shadow to a pinned header once content scrolls underneath.
- **ZH**: 列表滚动时顶栏固定在顶部，用细边和轻投影压住内容
- **Say to AI (EN)**: Give the pinned sticky header an opaque background, a 0.5px bottom hairline, and a soft downward shadow once scrolled so passing rows visibly tuck underneath instead of colliding.
- **Say to AI (ZH)**: 给列表顶栏加上 position: sticky 与不透明背景，在内容向下滚动时浮出 0.5px 底边线和轻柔下投影，让顶栏稳稳压住下方内容
- **Confused with**: `layered-shadow`, `edge-fade`

## 44. Floating Bar / 懸浮操作欄 [Depth]
- **ID**: `floating-bar` | **Problems**: `cramped`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=floating-bar
- **EN**: An elevated action pill that rises at the bottom on multi-select so bulk tools stay close without crowding the header.
- **ZH**: 多选时在底部浮起操作胶囊，就近批处理又不挤占顶栏
- **Say to AI (EN)**: Keep the header clean and reveal a floating dark action bar (2 selected · Archive · Delete) with a soft elevated shadow at the bottom when items are checked.
- **Say to AI (ZH)**: 多选条目时不在顶栏硬塞按钮，改为在底部浮起一层带柔和投影的深色悬浮操作胶囊（计数 + 批量操作）
- **Confused with**: `sticky-header`, `layered-shadow`

## 45. Card Stack / 層疊堆疊 [Depth]
- **ID**: `card-stack` | **Problems**: `cramped`, `muddy` | **Link**: https://topinspo.design/vocabulary?term=card-stack
- **EN**: Tucking queued cards behind the front item with stepped scale and offset instead of flat vertical piles.
- **ZH**: 多条卡片按逐级缩小收叠在后方，既省空间又有前后景深
- **Say to AI (EN)**: Stack queued alerts into a 3-layer deck scaling back cards to 0.94 and 0.88 with slight offset instead of a flat pile.
- **Say to AI (ZH)**: 把多条通知收叠成前后 3 层卡片，后两张逐级缩小到 0.94 和 0.88 并微露顶边，别平铺占满
- **Confused with**: `layered-shadow`, `floating-bar`

## 46. Drag Lift / 拖拽浮起 [Depth]
- **ID**: `drag-lift` | **Problems**: `muddy`, `stiff` | **Link**: https://topinspo.design/vocabulary?term=drag-lift
- **EN**: Elevating a grabbed row off the surface with layered shadow while exposing a recessed dashed slot underneath.
- **ZH**: 拖动条目时微微放大浮起，原位露出虚线凹槽并让邻项轻退拉开景深
- **Say to AI (EN)**: Lift dragged items with 1.03x scale and layered shadow, expose a dashed origin slot beneath, and dim sibling rows.
- **Say to AI (ZH)**: 拖拽列表行时让当前项微放大并加多层浮起阴影，原位露出浅灰虚线凹槽，其余邻项轻微降透明度拉开前后景深
- **Confused with**: `layered-shadow`, `card-stack`

## 47. Sticky Column / 凍結首列 [Depth]
- **ID**: `sticky-column` | **Problems**: `no-hierarchy`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=sticky-column
- **EN**: Pinning the leftmost identifier column during horizontal table scroll so metrics never lose their row context.
- **ZH**: 宽表横向滚动时固定首列名称并加细缝投影，数值始终有归属
- **Say to AI (EN)**: Pin the first table column with position: sticky; left: 0 and reveal a 0.5px seam and soft shadow while scrolled.
- **Say to AI (ZH)**: 宽表首列设为 sticky 固定在左侧，横向滚动时浮出 0.5px 细缝与轻柔右投影，防止名称滚出视野
- **Confused with**: `sticky-header`, `edge-fade`

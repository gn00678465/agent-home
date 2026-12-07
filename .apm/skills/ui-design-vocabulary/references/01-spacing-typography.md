# Spacing (#1–9) & Typography (#10–20)

> Source: Topinspo Design Vocabulary (https://topinspo.design/vocabulary) — Synced 2026-12-01

## 1. Padding / 內邊距 [Spacing]
- **ID**: `padding` | **Problems**: `cramped` | **Link**: https://topinspo.design/vocabulary?term=padding
- **EN**: The space between a container's edge and the content inside it.
- **ZH**: 内容到容器边缘的距离，太小文字就会贴着边
- **Say to AI (EN)**: Increase the card inner padding to 20px on all sides so text and button breathe, keeping inner gaps unchanged.
- **Say to AI (ZH)**: 把卡片四边内边距加大到 20px，让标题、说明和按钮都离开边缘，卡片里面各元素之间的间距保持不变
- **Confused with**: `gap`, `line-height`

## 2. Gap / 條目間距 [Spacing]
- **ID**: `gap` | **Problems**: `cramped` | **Link**: https://topinspo.design/vocabulary?term=gap
- **EN**: The even space between items in a list, row, or grid.
- **ZH**: 列表、横排或网格里，相邻两项之间的距离
- **Say to AI (EN)**: Set a 12px gap between the chips horizontally and vertically so each option separates cleanly without shifting padding.
- **Say to AI (ZH)**: 把标签横向和纵向的间距都设成 12px，让每颗选项清清楚楚分开，卡片四边原本的内边距保持不变
- **Confused with**: `padding`, `proximity`

## 3. Line Height / 行高 [Spacing]
- **ID**: `line-height` | **Problems**: `cramped` | **Link**: https://topinspo.design/vocabulary?term=line-height
- **EN**: The vertical distance between lines in the same paragraph.
- **ZH**: 同一段文字里，行与行之间的距离，决定读着累不累
- **Say to AI (EN)**: Set body copy line-height to 1.7 so wrapped lines never crowd each other, while keeping headings tight at 1.2.
- **Say to AI (ZH)**: 把正文行高调到 1.7，让换行文字之间留出呼吸感、长段读着不串行，标题行高继续保持紧凑的 1.2
- **Confused with**: `gap`, `padding`

## 4. Proximity / 親密性 [Spacing]
- **ID**: `proximity` | **Problems**: `cramped`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=proximity
- **EN**: Things placed close together are read as one group.
- **ZH**: 离得近的东西会被当成一组，间距要分出主次
- **Say to AI (EN)**: Place each label 6px above its input and leave 18px between field groups so labels clearly belong to one field.
- **Say to AI (ZH)**: 把每个表单标签贴近自己的输入框留 6px，不同字段组之间拉开到 18px，别让标签夹在两个框中间
- **Confused with**: `gap`, `whitespace`

## 5. Whitespace / 留白 [Spacing]
- **ID**: `whitespace` | **Problems**: `cramped`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=whitespace
- **EN**: Empty space used on purpose so the important things can stand out.
- **ZH**: 有意留出的空白，让重要的东西被看见
- **Say to AI (EN)**: Give the hero breathing room: 24px below the nav, 8px under the title, and 12px above the CTA—no extra boxes.
- **Say to AI (ZH)**: 给首屏留出呼吸感：导航到标题留 24px，标题到副标题留 8px，按钮上方留 12px，不增删任何元素
- **Confused with**: `padding`, `proximity`

## 6. Divider vs. Space / 分割線與留白 [Spacing]
- **ID**: `divider-vs-space` | **Problems**: `muddy`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=divider-vs-space
- **EN**: Separate groups with space first; reach for lines only when space isn't enough.
- **ZH**: 分组先用留白，留白不够时才用线
- **Say to AI (EN)**: Remove dividers between sibling rows; separate items with space inside a group and keep one faint hairline between.
- **Say to AI (ZH)**: 去掉同类行之间多余的分割线，组内靠留白自然分开，只在跨分组的地方留一条 0.5px 极淡细线
- **Confused with**: `hairline-border`, `proximity`

## 7. Key-Value Alignment / 鍵值對齊 [Spacing]
- **ID**: `key-value-alignment` | **Problems**: `cramped`, `no-hierarchy`, `ai-ui` | **Link**: https://topinspo.design/vocabulary?term=key-value-alignment
- **EN**: Aligning labels and values into two clean columns instead of gluing them together with inline colons.
- **ZH**: 把标签和值分成固定两列对齐，别用冒号紧贴混排
- **Say to AI (EN)**: Align metadata into two columns: fixed-width muted labels on the left and flush values on the right, no colons.
- **Say to AI (ZH)**: 详情元数据改成左右两列键值排布，去掉冒号，左侧标签固定宽度用浅灰弱化，右侧值对齐到同一纵轴
- **Confused with**: `tabular-numbers`, `proximity`

## 8. Bottom-Aligned CTA / 卡片底對齊 [Spacing]
- **ID**: `bottom-aligned-cta` | **Problems**: `cramped`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=bottom-aligned-cta
- **EN**: Pinning action buttons to the same baseline across side-by-side cards of varying text length.
- **ZH**: 并排卡片文字长短不一时，把底部按钮锁在同一水平线上
- **Say to AI (EN)**: Make sibling cards equal height with flex-direction: column and margin-top: auto on each CTA to lock one baseline.
- **Say to AI (ZH)**: 把并排卡片设为等高纵向 flex，给底部按钮加 margin-top: auto 锁齐同一条底边线
- **Confused with**: `gap`, `baseline-alignment`

## 9. Hanging Indent / 列表懸掛對齊 [Spacing]
- **ID**: `hanging-indent` | **Problems**: `cramped`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=hanging-indent
- **EN**: Keeping bullets or icons in a fixed left gutter so wrapped lines align along one clean vertical edge.
- **ZH**: 把项目符号挂进固定左侧槽位，折行文字齐平对齐到同一纵轴
- **Say to AI (EN)**: Give list items a fixed 20px left gutter for icons or bullets so wrapped lines align flush with the first line.
- **Say to AI (ZH)**: 把多行列表改为左右两列弹性布局，序号或图标固定占 20px 左侧槽位，让第二行折行文字与首行左边缘对齐
- **Confused with**: `key-value-alignment`, `line-height`

## 10. Hierarchy / 視覺層級 [Typography]
- **ID**: `hierarchy` | **Problems**: `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=hierarchy
- **EN**: Size, weight, and color tell the eye what to read first, second, and third.
- **ZH**: 用字号、字重、颜色排出先看什么、后看什么
- **Say to AI (EN)**: Make the figure 28px semibold as the hero, drop the label to 12px gray, and set the timestamp to 11px light gray.
- **Say to AI (ZH)**: 让核心数字用 28px 半粗当主角，标签降到 12px 中灰，更新时间降到 11px 浅灰，立刻排出阅读顺序
- **Confused with**: `font-weight`, `muted-text`

## 11. Font Weight / 字重 [Typography]
- **ID**: `font-weight` | **Problems**: `no-hierarchy`, `cramped` | **Link**: https://topinspo.design/vocabulary?term=font-weight
- **EN**: How thick the letters are. In tight spaces, add weight instead of size.
- **ZH**: 字的粗细，空间紧的时候，加粗比放大更合适
- **Say to AI (EN)**: The list is tight, so keep the file names at 13px and make them semibold (600) instead of enlarging them to 17px.
- **Say to AI (ZH)**: 列表空间比较紧，文件名不要放大到 17px，保持 13px 把字重加到半粗（600），层次更稳还不占地方
- **Confused with**: `hierarchy`, `tracking`

## 12. Tracking / 字距 [Typography]
- **ID**: `tracking` | **Problems**: `muddy` | **Link**: https://topinspo.design/vocabulary?term=tracking
- **EN**: The overall spacing between letters. Big type wants less, tiny caps want more.
- **ZH**: 字母之间的整体间距，大字要收，小号大写要放
- **Say to AI (EN)**: Tighten the display headline to -0.045em and open the small uppercase label to +0.12em, leaving body copy at default.
- **Say to AI (ZH)**: 把大标题字距微收到 -0.045em 让字形更紧致，小号大写标签放宽到 +0.12em，正文保持默认字距
- **Confused with**: `font-weight`, `line-height`

## 13. Tabular Numbers / 等寬數字 [Typography]
- **ID**: `tabular-numbers` | **Problems**: `muddy` | **Link**: https://topinspo.design/vocabulary?term=tabular-numbers
- **EN**: Digits that all share one width, so columns line up and live numbers don't jitter.
- **ZH**: 每个数字一样宽，列能对齐，跳动的数字不抖
- **Say to AI (EN)**: Enable font-variant-numeric: tabular-nums on price columns and live totals so decimals align without jitter.
- **Say to AI (ZH)**: 给金额列和实时合计开启 tabular-nums 等宽数字，让小数点上下严丝对齐、数字跳动时不左右晃
- **Confused with**: `tracking`, `line-clamp`

## 14. Text Balance / 標題平衡斷行 [Typography]
- **ID**: `text-balance` | **Problems**: `muddy` | **Link**: https://topinspo.design/vocabulary?term=text-balance
- **EN**: Breaking a short title into lines of similar length, so no single word is left alone.
- **ZH**: 让短标题每行差不多长，最后一行不剩一个孤字
- **Say to AI (EN)**: Add text-wrap: balance to the headline so it wraps into two even lines instead of leaving one orphan word.
- **Say to AI (ZH)**: 给短标题加上 text-wrap: balance，让多行文字自动断成长度相近的两行，最后一行不落单
- **Confused with**: `line-clamp`, `tracking`

## 15. Line Clamp / 多行截斷 [Typography]
- **ID**: `line-clamp` | **Problems**: `cramped`, `muddy` | **Link**: https://topinspo.design/vocabulary?term=line-clamp
- **EN**: Cutting text after a set number of lines and ending it with an ellipsis.
- **ZH**: 文字超过几行就截断，结尾显示省略号
- **Say to AI (EN)**: Clamp card copy to 2 lines with an ellipsis (line-clamp: 2) so every card in the row ends at the same height.
- **Say to AI (ZH)**: 给卡片简介加上 2 行截断与省略号（line-clamp: 2），超出部分收起，保证同一排卡片底边齐平
- **Confused with**: `text-balance`, `line-height`

## 16. Baseline Alignment / 基線對齊 [Typography]
- **ID**: `baseline-alignment` | **Problems**: `muddy`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=baseline-alignment
- **EN**: Lining up mixed-size numbers and units along one shared text baseline so small labels never float.
- **ZH**: 大数字和小单位对齐到同一文字基线，别做垂直居中
- **Say to AI (EN)**: Use align-items: baseline instead of align-items: center on big numbers paired with smaller units like $29 / month or 128 ms so every word rests on one reading line.
- **Say to AI (ZH)**: 把 $29 / month、128 ms 这类大数字配小单位的行改成 align-items: baseline，不要垂直居中，让单位稳稳落在同一条文字基线上
- **Confused with**: `optical-alignment`, `tabular-numbers`

## 17. Shortcut Hint / 快捷鍵徽標 [Typography]
- **ID**: `shortcut-hint` | **Problems**: `no-hierarchy`, `muddy` | **Link**: https://topinspo.design/vocabulary?term=shortcut-hint
- **EN**: Aligning keyboard shortcuts as quiet monospace keycaps on the right instead of mixing them into labels.
- **ZH**: 菜单右侧用等宽键帽标出快捷键，比行内括号更易扫读
- **Say to AI (EN)**: Move inline shortcuts like (Cmd+K) out of the menu labels and right-align them as subtle monospace keycaps (⌘ K, ⌘ E, ⌘ S) with a soft hairline border.
- **Say to AI (ZH)**: 把菜单文字后面的括号快捷键拆出来，统一右对齐放到每行末尾，做成带极细描边的等宽小键帽（⌘ K、⌘ E），扫读更利落
- **Confused with**: `command-palette`, `muted-text`

## 18. Middle Truncation / 中間截斷 [Typography]
- **ID**: `middle-truncation` | **Problems**: `cramped`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=middle-truncation
- **EN**: Ellipsizing the middle of long filenames or IDs so both the start and the distinguishing suffix stay readable.
- **ZH**: 长文件名从中间省略，保留开头和关键后缀方便分辨
- **Say to AI (EN)**: Use middle truncation instead of end ellipsis on long filenames and paths (e.g. design-sy…light.css) so users can still read the extension and version.
- **Say to AI (ZH)**: 把长文件名改成中间省略（如 design-sy…light.css），保留开头和后缀版本号，别把末尾砍光
- **Confused with**: `line-clamp`, `tabular-numbers`

## 19. Inline Code / 行內代碼 [Typography]
- **ID**: `inline-code` | **Problems**: `no-hierarchy`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=inline-code
- **EN**: Styling commands, paths, and identifiers as crisp monospace tinted pills so technical tokens stand out in prose.
- **ZH**: 正文里的命令和路径做成浅灰等宽小块，扫读一眼锁定
- **Say to AI (EN)**: Style inline commands, file paths, and tokens in monospace with a soft gray pill (#f3f4f6) and 0.5px hairline border instead of plain text.
- **Say to AI (ZH)**: 把正文里的命令、文件名和路径改成等宽字体并加浅灰底（#f3f4f6）与 0.5px 极细边，别混在普通正文里
- **Confused with**: `shortcut-hint`, `font-weight`

## 20. Relative Time / 相對時間 [Typography]
- **ID**: `relative-time` | **Problems**: `cramped`, `no-hierarchy` | **Link**: https://topinspo.design/vocabulary?term=relative-time
- **EN**: Formatting recent feed timestamps as human-scannable relative labels while keeping the exact time on hover.
- **ZH**: 用几分钟前等相对时间替代整串机器时间戳，悬停再看精确时刻
- **Say to AI (EN)**: Replace full machine timestamps in feeds with scannable relative time labels, revealing the exact timestamp on hover.
- **Say to AI (ZH)**: 动态流右侧用 3m ago、Yesterday 等相对时间替代完整时间戳，悬停时间文字再浮出精确时刻
- **Confused with**: `tabular-numbers`, `muted-text`

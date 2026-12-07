# Motion (#48–60)

> Source: Topinspo Design Vocabulary (https://topinspo.design/vocabulary) — Synced 2026-12-01

## 48. Easing / 緩動曲線 [Motion]
- **ID**: `easing` | **Problems**: `stiff` | **Link**: https://topinspo.design/vocabulary?term=easing
- **EN**: The speed curve of a motion. Things entering should start fast and settle gently.
- **ZH**: 动画速度怎么变化，进场要快起步、慢收尾
- **Say to AI (EN)**: Animate the panel with ease-out, cubic-bezier(0.32, 0.72, 0, 1), over 240ms instead of linear for a soft stop.
- **Say to AI (ZH)**: 面板进场改用 ease-out（0.32, 0.72, 0, 1）和 240ms，取代匀速让收尾更顺滑
- **Confused with**: `shared-element`, `spring`

## 49. Directional Motion / 方向過渡 [Motion]
- **ID**: `directional-motion` | **Problems**: `stiff` | **Link**: https://topinspo.design/vocabulary?term=directional-motion
- **EN**: Sliding views along the direction of navigation—forward from the right, back from the left.
- **ZH**: 进子页从右滑入、返回向右滑出，让页面层级一目了然
- **Say to AI (EN)**: Push sub-pages in from the right while shifting the parent left, and slide back out right on Back instead of fading.
- **Say to AI (ZH)**: 进入子页面时从右侧完整推入并让父页微微左退，点击返回时再向右滑出，代替原地淡入淡出
- **Confused with**: `shared-element`, `easing`

## 50. Spring / 彈簧動效 [Motion]
- **ID**: `spring` | **Problems**: `stiff` | **Link**: https://topinspo.design/vocabulary?term=spring
- **EN**: Motion driven by physics, with a tiny overshoot that makes it feel alive.
- **ZH**: 按物理规律运动，落点带一点回弹，更有生气
- **Say to AI (EN)**: Animate the active pill with a snappy spring (stiffness 400, damping 30) instead of plain ease for a settle.
- **Say to AI (ZH)**: 选中滑块的位移改用弹簧物理动效（刚度 400、阻尼 30），取代普通缓动，让落位带轻微回弹感
- **Confused with**: `easing`, `press-state`

## 51. Stagger / 錯峰出場 [Motion]
- **ID**: `stagger` | **Problems**: `stiff` | **Link**: https://topinspo.design/vocabulary?term=stagger
- **EN**: Starting each item's animation a few milliseconds after the previous one.
- **ZH**: 列表每项依次错开几十毫秒出场，更有呼吸节奏
- **Say to AI (EN)**: Stagger list item entrances by 50ms per row (0, 50, 100ms) instead of fading every row in at the same time.
- **Say to AI (ZH)**: 列表进场时给每行叠加 50ms 错峰延迟（0 / 50 / 100ms），依次轻盈出现而不是整块同时闪现
- **Confused with**: `spring`, `easing`

## 52. Press State / 按壓回饋 [Motion]
- **ID**: `press-state` | **Problems**: `stiff` | **Link**: https://topinspo.design/vocabulary?term=press-state
- **EN**: Visual feedback the moment you press, so the interface feels like it heard you.
- **ZH**: 按下去的瞬间给出反应，让人知道点到了
- **Say to AI (EN)**: Scale buttons to 0.97 on press with a 120ms ease-out and spring cleanly back to 1 on release for tactile feel.
- **Say to AI (ZH)**: 按下按钮时用 120ms ease-out 缩到 0.97，松手平滑弹回，让点击立刻有手感
- **Confused with**: `spring`, `directional-motion`

## 53. Shared Element / 共享元素過渡 [Motion]
- **ID**: `shared-element` | **Problems**: `stiff` | **Link**: https://topinspo.design/vocabulary?term=shared-element
- **EN**: The same element moves and grows from one view into the next, so you never lose track of it.
- **ZH**: 同一个元素从上一页变到下一页，视线不会断
- **Say to AI (EN)**: Grow the same thumbnail into the detail view over 520ms with ease-out instead of hard-cutting to a new screen.
- **Say to AI (ZH)**: 点开缩略图时，让同一张图用 520ms 的 ease-out 放大成详情视图，不要直接硬切到新页面
- **Confused with**: `easing`, `modal-vs-drawer`

## 54. Origin-Aware Motion / 原點縮放 [Motion]
- **ID**: `origin-aware-motion` | **Problems**: `stiff` | **Link**: https://topinspo.design/vocabulary?term=origin-aware-motion
- **EN**: Scaling a popover or menu out from its trigger button corner so movement feels connected to your click.
- **ZH**: 浮层从触发按钮的角落展开，别从屏幕正中硬弹
- **Say to AI (EN)**: Set transform-origin on the dropdown menu to match its trigger button corner (e.g. top right) and animate gently from scale(0.92) + -4px over 280ms ease-out instead of popping from center.
- **Say to AI (ZH)**: 把下拉菜单的 transform-origin 设在触发按钮对应的角落（比如右上角），配合轻微缩放（0.92 到 1）顺势展开，不要从浮层正中间生硬弹出来
- **Confused with**: `shared-element`, `directional-motion`

## 55. Hover Reveal / 懸停顯現 [Motion]
- **ID**: `hover-reveal` | **Problems**: `cramped`, `stiff` | **Link**: https://topinspo.design/vocabulary?term=hover-reveal
- **EN**: Keeping row action buttons hidden at rest and revealing them smoothly only on the active hovered row.
- **ZH**: 列表操作按钮平时隐藏，悬停到当前行再轻柔浮现
- **Say to AI (EN)**: Hide the row copy and delete icons by default so the list stays calm, and smoothly fade them in on the hovered row while keeping other rows clean.
- **Say to AI (ZH)**: 默认隐藏列表每行的复制和删除图标，只在鼠标悬停到当前行时平滑浮现操作按钮并替换时间戳，减少满屏重复图标噪音
- **Confused with**: `press-state`, `progressive-disclosure`

## 56. Loading Button / 載入態按鈕 [Motion]
- **ID**: `loading-button` | **Problems**: `stiff`, `cramped` | **Link**: https://topinspo.design/vocabulary?term=loading-button
- **EN**: Locking a button's width during async submission and swapping its label for a centered spinner so sibling buttons never jump.
- **ZH**: 提交加载时锁死按钮宽度并原地切加载环，不顶歪旁边按钮
- **Say to AI (EN)**: Lock the submit button's width while loading, fade the label up into a centered spinner, and keep sibling buttons motionless so the toolbar never jumps.
- **Say to AI (ZH)**: 按钮进入加载态时锁死原宽度，文字平滑上滑淡出、原地居中显示旋转加载环，防止文案变长把旁边按钮顶歪抖动
- **Confused with**: `press-state`, `skeleton`

## 57. Exit Motion / 退場動效 [Motion]
- **ID**: `exit-motion` | **Problems**: `stiff`, `ai-ui` | **Link**: https://topinspo.design/vocabulary?term=exit-motion
- **EN**: Fading and gliding dismissed items out before neighboring rows smoothly move up, avoiding jarring instant layout jumps.
- **ZH**: 移除条目时先轻滑淡出再让下方平滑上移，不凭空闪没硬跳
- **Say to AI (EN)**: Animate dismissed list cards out with a brief slide-and-fade before smoothly translating remaining cards upward, instead of snapping instantly.
- **Say to AI (ZH)**: 删除或关闭列表卡片时别 0ms 瞬删，先让该项轻滑微缩淡出，再让下方条目用缓动曲线平滑上移接管空间
- **Confused with**: `stagger`, `undo-toast`

## 58. Scroll Snap / 滾動吸附 [Motion]
- **ID**: `scroll-snap` | **Problems**: `stiff`, `muddy`, `ai-ui` | **Link**: https://topinspo.design/vocabulary?term=scroll-snap
- **EN**: Magnetically settling horizontal carousels onto clean card alignments instead of stopping mid-card.
- **ZH**: 横向轮播松手后自动磁吸居中，不把卡片停在半截位置
- **Say to AI (EN)**: Add scroll-snap-type: x mandatory and scroll-snap-align: center so card rails settle dead-center with even peek.
- **Say to AI (ZH)**: 横向卡片轮播加上 scroll-snap 居中磁吸回弹，松手后稳稳锁在完整卡片正中并左右对称露出邻卡边缘
- **Confused with**: `edge-fade`, `spring`

## 59. Number Ticker / 數字滾動 [Motion]
- **ID**: `number-ticker` | **Problems**: `stiff` | **Link**: https://topinspo.design/vocabulary?term=number-ticker
- **EN**: Rolling only the changed tabular digits vertically through a soft masked window instead of snapping the whole string.
- **ZH**: 数值变化时锁住不变位，只让变化的数位沿垂直遮罩顺滑滚轮切入
- **Say to AI (EN)**: Animate metric updates as per-digit tabular-nums vertical reels in a soft edge mask, keeping unchanged digits fixed.
- **Say to AI (ZH)**: 数值更新时用等宽数字做逐位垂直滚轮过渡，外层加轻微上下渐隐遮罩，未变化的数位保持原地不动
- **Confused with**: `tabular-numbers`, `stagger`

## 60. Hold to Confirm / 長按確認 [Motion]
- **ID**: `hold-to-confirm` | **Problems**: `stiff`, `hard-to-name` | **Link**: https://topinspo.design/vocabulary?term=hold-to-confirm
- **EN**: Guarding irreversible buttons with a continuous press-and-hold fill sweep so accidental taps never fire.
- **ZH**: 高危按钮用长按填充进度替代误触即发，松手取消、按满再执行
- **Say to AI (EN)**: Guard destructive buttons with a 1s press-and-hold fill sweep and crisp text inversion, resetting if released early.
- **Say to AI (ZH)**: 高危按钮改为约 1 秒长按确认，按住时按钮内横向平滑铺满进度条并反白文字，中途松手自动回退取消
- **Confused with**: `destructive-action`, `press-state`

# 複製成 repos.local.md 並把路徑改成這台機器的位置；沒有的 repo 不用列。
# 格式：- <name> (<一句話職責>) [關鍵字: ...] [remote: <url>] [docs: <資料夾>] [reference: <名稱>]: <本機路徑>
# 參考的 repo 自成一行，上面的 [reference: <名稱>] 指向它，可重複：- <name> (<說明>) [reference]: <本機路徑>
- StatusLine (Claude Code 的自訂狀態列，顯示模型、token、速率限制與 git 資訊) [關鍵字: statusline, 狀態列, token, rate limit] [remote: https://github.com/gn00678465/StatusLine.git]: ~/Desktop/projects/StatusLine
- subs-tracker (Cloudflare Workers 訂閱管理系統，追蹤續約並提醒) [關鍵字: 訂閱, 續約, 提醒, Cloudflare Workers] [remote: https://github.com/gn00678465/subs-tracker.git]: ~/Desktop/projects/subs-tracker
- handbrake-agent (用 GitHub Copilot SDK 給影片轉碼參數建議) [關鍵字: HandBrake, 轉碼, 影片, Copilot SDK] [remote: https://github.com/gn00678465/handbrake-agent.git]: ~/Desktop/projects/handbrake-agent
- coding-agent-toolkit (只放外部 skills 的 marketplace，Claude Code 與 Codex plugins 集合；自有 skills 在 agent-home) [關鍵字: marketplace, 外部 skills, plugin, apm.yml] [remote: https://github.com/gn00678465/coding-agent-toolkit.git]: ~/Desktop/projects/coding-agent-toolkit
- dotfiles (個人跨平台環境與工具設定庫，以 chezmoi 管理 shell、Claude、Codex 等配置) [關鍵字: dotfiles, chezmoi, settings, config, 環境設定] [remote: https://github.com/gn00678465/dotfiles.git]: ~/Desktop/projects/dotfiles

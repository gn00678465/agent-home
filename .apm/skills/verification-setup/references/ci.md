# 讓 CI 用固定版本的引擎

引擎不在專案裡，CI 每次從 agent-home 取得。版本用完整的 commit SHA 固定，原因有兩個：

- 用分支名稱時，agent-home 一改，所有專案的 CI 都會跟著變，而且專案裡沒有紀錄。
- 升級變成一個 PR，可以先看 CI 結果再合併。

## 步驟

1. 把 `<SKILL>/assets/gitignore.template` 的內容加進專案的 `.gitignore`。沒加時，`.verify-engine/` 會被當成專案的改動。
2. 在既有的必過 job 加上下面兩步，放在取得專案程式碼之後。專案那一步要有 `fetch-depth: 0`，引擎才找得到改動的起點。

   ```yaml
   - name: Get the verification engine
     uses: actions/checkout@v4
     with:
       repository: gn00678465/agent-home
       ref: <填寫：agent-home 的完整 commit SHA>
       path: .verify-engine
       sparse-checkout: .apm/skills/superagent
       persist-credentials: false
   - name: Judge the change
     run: python3 .verify-engine/.apm/skills/superagent/scripts/verify_engine.py classify
   ```

3. 複製 `<SKILL>/assets/.github/CODEOWNERS`，填上負責人的帳號。

`classify` 不跑測試，只判斷風險、找出被改弱的測試，並檢查設定。測試由專案原本的 CI 執行。

## 誰能改版本

PR 的 CI 用的是 PR 自己的 workflow 檔，所以 PR 可以換掉判斷自己的引擎。擋法有兩層：

- `classify` 把取得引擎的 workflow 檔列成 `rule_file: … (a person decides)`。
- `CODEOWNERS` 會自動請負責人審查。**要在分支保護打開「Require review from Code Owners」，沒有核准才真的不能合併。** 專案只有一個人時，自己不能核准自己的 PR，所以通常不打開，改由負責人合併前看 `rule_file:`。

## 本機和 CI 的版本不同

每次檢查都會印出 `engine: <版本>`，證明檔也記下來。版本是引擎檔案內容的雜湊值，和安裝在哪裡無關。

superagent 的合併關卡會讀 workflow 檔裡的 SHA，和證明檔比較。下列情況印出 `warning:`，但不擋：

| 提醒 | 怎麼辦 |
|---|---|
| 版本不同 | 更新本機的 superagent，或開 PR 更新 SHA |
| 這台機器沒有那個 commit，無法比較 | 照提醒執行 `git fetch` |
| 幾個 workflow 檔的 SHA 不同 | 改成同一個 |
| 沒有用完整的 SHA | 改成完整的 SHA |

## 升級

把所有 workflow 檔裡的 SHA 換成新的，開一個 PR。改過判斷規則的版本，合併前在本機跑一次 `replay`，確認登記過的問題仍然抓得到。

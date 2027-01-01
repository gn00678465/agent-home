# 判斷測試被改弱的樣式

引擎把測試檔切成一個個測試，比較每個測試改動前後的斷言和跳過標記各有幾行。

Preset 已經有 Go、Rust、Python 和 JavaScript／TypeScript 的樣式，見 [`presets/`](../../superagent/references/presets/)。專案寫的會加在 Preset 後面，不會取代它。

| 欄位 | 內容 |
|---|---|
| `tamper_test_files` | 哪些檔案是測試 |
| `tamper_source_files` | 哪些檔案是程式碼。停用檢查的註解在這裡面找 |
| `tamper_functions` | 測試從哪一行開始。第一個有內容的括號群組是測試名稱 |
| `tamper_assertions` | 哪一行是斷言。少了就標出來 |
| `tamper_skips` | 哪一行讓測試不執行。多了就標出來 |
| `tamper_suppressions` | 哪一行停用檢查，或把真的東西換成假的。多了就標出來 |
| `tamper_inline_tests` | 測試寫在原始碼裡時，那一段從哪裡開始。只適用大括號語言 |

專案有自己的斷言函式時，加進 `tamper_assertions`：

```yaml
tamper_assertions:
  - '\bassertSameFile\('
```

路徑樣式不支援大括號，所以每個副檔名各寫一項。

## 抓不到的情況

- 斷言還在、期望值改錯。重要的測試列進 `protected_tests`，或登記到 `replay.json`，內容一改就會標出。
- 刪掉一條有用的斷言，又補一條沒用的。
- 測試改連假的資料庫或服務。跨模型檢查的說明有請檢查者看這件事。

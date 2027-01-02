# 判斷測試被改弱的樣式

引擎把測試檔切成一個個測試，比較每個測試改動前後：

- 斷言和跳過標記各有幾行。
- 帶有期望值的行，內容還在不在。

Preset 已經有 Go、Rust、Python 和 JavaScript／TypeScript 的樣式，見 [`presets/`](../../superagent/references/presets/)。專案寫的會加在 Preset 後面，不會取代它。

| 欄位 | 內容 |
|---|---|
| `tamper_test_files` | 哪些檔案是測試 |
| `tamper_source_files` | 哪些檔案是程式碼。停用檢查的註解在這裡面找 |
| `tamper_functions` | 測試從哪一行開始。第一個有內容的括號群組是測試名稱 |
| `tamper_assertions` | 哪一行是斷言。少了就標出來 |
| `tamper_expectations` | 哪一行帶有期望值。舊的內容不見了就標出來 |
| `tamper_skips` | 哪一行讓測試不執行。多了就標出來 |
| `tamper_suppressions` | 哪一行停用檢查，或把真的東西換成假的。多了就標出來 |
| `tamper_inline_tests` | 測試寫在原始碼裡時，那一段從哪裡開始。只適用大括號語言 |

專案有自己的斷言函式時，加進 `tamper_assertions`：

```yaml
tamper_assertions:
  - '\bassertSameFile\('
```

路徑樣式不支援大括號，所以每個副檔名各寫一項。

期望值有固定寫法時，加進 `tamper_expectations`。一行沒寫完時，它底下的參數和表格列也算。比對前會先拿掉註解和字串內容，所以樣式不要寫字串裡的字。

## 期望值改了才標

| 標出來 | 不標 |
|---|---|
| 期望值換了，例如 `want` 的內容或表格的一列 | 新增測試、斷言或表格列 |
| 正負號、順序或 `not` 改了 | 改前置資料、註解或失敗訊息 |
| 刪掉表格的一列 | 改排版、變數改名，或跟著程式的函式改名 |
| 期望的文字變長 | 函式多了參數 |
| 斷言多了例外條件，例如 `&& !windows` 或外面多一層 `if` | 斷言變嚴格，例如 `assert a` 變成 `assert a and b` |

修正 bug 時，期望值本來就常常要改。照樣標出來，在 commit 寫明原因。

## 抓不到的情況

- 改了前置資料，讓測試不再碰到原本的情況。
- 期望值放在別的檔案，而且不在 `protected_tests`。
- 在期望清單多加一行。引擎分不出它和新增的表格列。
- 改寫檢查用的函式，函式裡又沒有 `tamper_assertions` 認得的斷言。
- 刪掉一條有用的斷言，又補一條沒用的。
- 測試改連假的資料庫或服務。跨模型檢查的說明有請檢查者看這件事。

# 什麼算高風險

高風險的改動要多做一次跨模型檢查，並加跑 `robust` 的測試。清單太長時，每個 PR 都是高風險，就沒有判斷力。

## 自動判定

| 情況 | 用什麼判斷 |
|---|---|
| 改到登入、權限、秘密處理，或會動到既有資料的遷移 | `high_risk_paths`：改到檔案就算 |
| 移除別人在用的函式、旗標或指令 | `removed_lines`：看有沒有名稱消失 |
| 既有測試被刪除、改弱、跳過，或改了期望值 | `tamper_*`，Preset 已經有 |
| 改了 TLA+ 模型 | 引擎內建，不用設定 |
| 改了專案自己的檢查工具 | `protected_tests`：改到檔案就算 |

`high_risk_paths` 寫檔案，不要寫整個模組。為什麼不放更多，見 [`verify-yaml.md`](../../superagent/references/verify-yaml.md#high_risk_paths-只列最少的路徑)。

Preset 的 `removed_lines` 已經涵蓋公開函式和命令列旗標。專案有別的契約時才改寫，例如 JSON 欄位。改寫會取代 Preset 的樣式，所以要保留的也要寫進來：

```yaml
removed_lines:
  - '^func ([A-Z]\w*)\('
  - pattern: 'json:"([^",]+)'
    paths:
      - 'internal/api/**'
```

括號抓到的是名稱。沒有括號時比對整行，改說明文字也會算成移除。

## 要人標的

下列情況自動判定看不出來，在驗收條件標 `risk: high`：

- 改了公開函式的參數或回傳值，但名稱沒變。
- 改了檔案格式、資料庫欄位或 API 回應的內容。
- 會刪除或覆寫使用者的內容。這一類另外用登記簿的類型規則擋，見 [`feedback-loop.md`](feedback-loop.md)。

不要為了抓這些把整個目錄列進 `high_risk_paths`。

路徑的 `*` 不跨目錄，`**` 跨目錄。測試檔不算進風險。

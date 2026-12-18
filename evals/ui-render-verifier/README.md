# UI Render Verifier (P0)

獨立於 runtime prompt 之外的 Playwright 實際渲染驗證工具，整併自消融實驗的 `render.cjs` 與 `render-mid.cjs`，預設覆蓋 P0 項目：

1. **Responsive Layout（4 斷點：`390 / 640 / 768 / 1280px`）**
   - 水平溢出偵測（`scrollWidth > viewportWidth`）
   - 通用欄位擠壓與異常折行偵測（即使無水平溢出，仍會抓出短文字折成 ≥3 行、表頭／按鈕折行或欄寬過窄等中間寬度崩潰）
2. **Functional Regression**
   - 初始資料保留檢查
   - 搜尋／篩選正反向斷言
   - 查無結果空狀態（不崩潰、不白屏、無殘留資料）
   - 清除還原（自動點擊清除／重設按鈕或清空輸入框，確認資料與列數完整還原）
3. **可選截圖輸出（`--shots`）**
   - 輸出各斷點彩色與 `filter: grayscale(1)` 灰階全頁截圖，供後續 P1 或 Finish Review 直接沿用。

## 安裝

```bash
cd evals/ui-render-verifier
npm install
```

預設會自動尋找本機 Chromium（`/usr/bin/chromium`、`/usr/bin/google-chrome` 或 macOS Chrome），也可用 `--chromium` 或 `CHROMIUM_PATH` 指定。

## 使用方式

```bash
# 使用內建案例設定（audit 或 table）
node evals/ui-render-verifier/verify.cjs \
  --project path/to/project \
  --case audit \
  --out /tmp/audit-p0.json

# 指定任意頁面與自訂探測設定，同時輸出彩色＋灰階截圖
node evals/ui-render-verifier/verify.cjs \
  --project path/to/project \
  --entry src/pages/MyPage.tsx \
  --config path/to/my-probes.json \
  --shots /tmp/shots/mypage \
  --out /tmp/mypage-p0.json
```

## 結束碼

- `0`：4 個斷點與所有 P0 檢查全部通過
- `1`：至少一項 P0 檢查失敗（詳見 stdout 與 `--out` JSON）
- `2`：編譯、掛載或參數錯誤

# 開工前的驗收條件

把下面這一節複製到工作說明，填完再寫程式。缺一段，`python verification/verify.py contract --contract <檔案>` 就不通過，不能開工。

- **檢查指令**一行一個，每個都能單獨執行，而且只有過或不過。修 bug 時，第一個指令要先在修正前失敗。
- **風險**只能往上調。檢查程式另外依改動的路徑計算，兩者取高的。路徑看不出來的風險在這裡標 `high`，例如改動會刪除或覆寫使用者的內容。
- **受保護的測試**從 `verification/config.json` 的 `protected_tests` 逐行抄來，可以加、不能減。

- **反覆發生的錯誤**每一類寫一行 `<類型>: <答案>`。類型和問題來自 `verification/replay.json` 裡有規則的 `classes`。這次碰不到就寫碰不到的原因。

開工後這一節就固定。要改時先問負責人。

## Proof Contract

- **輸入和輸出**：<填寫：輸入的範圍，和每種輸入的結果。各附一組具體的值>
- **錯誤**：<填寫：什麼情況會失敗，使用者看到什麼，哪些東西不能被改動>

```proof-commands
<填寫：驗證指令>
```

```risk
<填寫：low 或 high>
```

```protected-tests
<填寫：受保護的測試路徑>
```

```recurring-mistakes
```

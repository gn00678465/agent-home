# 判斷測試被改弱的樣式

檢查程式把測試檔切成一個個測試，比較每個測試改動前後的斷言和跳過標記各有幾行。`functions` 負責切開，第一個有內容的括號群組就是測試名稱。

每一組都是起點。專案有自己的斷言函式時，加進 `assertions`。

## Go

```json
"tamper": {
  "test_files": ["**/*_test.go", "**/testdata/**"],
  "source_files": ["**/*.go"],
  "functions": ["^func (?:\\([^)]*\\) )?(\\w+)[\\[(]"],
  "assertions": ["\\b[tbf]\\.(?:Error|Errorf|Fatal|Fatalf|Fail|FailNow)\\(", "\\b(?:assert|require)\\.\\w+\\("],
  "skips": ["\\b[tbf]\\.(?:Skip|Skipf|SkipNow)\\("],
  "suppressions": ["//\\s*nolint", "//\\s*lint:ignore"]
},
"ran_nothing": "no tests to run|no test files",
"ran_something": "^ok\\s+\\S+\\s+(?:[\\d.]+s|\\(cached\\))\\s*(?:coverage:.*)?$"
```

## JavaScript 和 TypeScript

```json
"tamper": {
  "test_files": ["**/*.test.ts", "**/*.spec.ts", "**/*.test.tsx", "**/*.spec.tsx", "**/*.test.js", "**/*.spec.js"],
  "source_files": ["**/*.ts", "**/*.tsx", "**/*.js", "**/*.jsx"],
  "functions": ["^\\s*(?:it|test)(?:\\.\\w+)*\\(\\s*(?:'([^']+)'|\"([^\"]+)\"|`([^`]+)`)"],
  "assertions": ["\\bexpect\\(", "\\bassert(?:\\.\\w+)?\\("],
  "skips": ["\\b(?:it|test|describe)\\.(?:skip|only|todo|fixme)\\b", "\\bx(?:it|describe)\\("],
  "suppressions": ["eslint-disable", "@ts-ignore", "@ts-expect-error", "@ts-nocheck", "biome-ignore", "oxlint-disable"]
},
"ran_nothing": "No test(?:s| files) found|no tests",
"ran_something": "^\\s*Tests?:?\\s+.*\\b[1-9]\\d* passed"
```

`.only` 會讓其他測試不執行，所以算成跳過。路徑樣式不支援大括號，所以每個副檔名各寫一項。快照檔 `**/__snapshots__/**` 列進 `protected_tests`。

## Python

```json
"tamper": {
  "test_files": ["**/test_*.py", "**/*_test.py", "**/conftest.py"],
  "source_files": ["**/*.py"],
  "functions": ["^\\s*(?:async )?def (\\w+)\\("],
  "assertions": ["^\\s*assert\\b", "\\bself\\.assert\\w+\\(", "\\bpytest\\.raises\\("],
  "skips": ["@pytest\\.mark\\.(?:skip|skipif|xfail)", "\\bpytest\\.skip\\(", "@unittest\\.skip", "\\bself\\.skipTest\\("],
  "suppressions": ["#\\s*type:\\s*ignore", "#\\s*noqa", "#\\s*pyright:\\s*ignore", "#\\s*nosec"]
},
"ran_nothing": "no tests ran|Ran 0 tests",
"ran_something": "\\b[1-9]\\d* passed|^Ran [1-9]\\d* tests?"
```

裝飾器寫在函式上一行，會算進前一個測試。所以新增一個帶有跳過標記的測試，會標到它前面那個測試，寫理由即可通過。

## 抓不到的情況

斷言還在、期望值改錯時抓不到。重要的測試列進 `protected_tests`，或列進 `replay.json`，內容一改就會標出。

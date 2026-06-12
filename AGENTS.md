# AGENTS.md — ragic-mcp 給 AI 的操作指南

> 如果你（AI）看到這份檔案，代表你正在透過 `ragic-mcp` 操作 Ragic。**先把這份讀完再開始下指令**，能省你很多次來回試錯。

---

## 0. AI 自助安裝流程（user 第一次叫你裝時跑這個）

User 第一次叫你「裝 ragic-mcp」或貼這個 repo URL 給你時，照以下順序跑。**每一步跑完才進下一步，不要平行。**

### 0.1 檢查工具鏈

```bash
which uv          # 沒裝就先：brew install uv（macOS）
which ragic-mcp   # 已裝 → 跳 0.3；沒裝 → 0.2
```

### 0.2 安裝 ragic-mcp 到全域

```bash
uv tool install git+https://github.com/EthanH9977/ragic-mcp.git
```

裝完用 `which ragic-mcp` 確認回 `~/.local/bin/ragic-mcp`。

### 0.3 檢查 credentials 是否已設

```bash
ragic-mcp show
```

- 回 `(no config — run ragic-mcp setup first)` → 進 0.4
- 已顯示 mask 過的 key → 跳 0.5

### 0.4 取得 user 的 credentials 並寫入 config

**先問 user 兩件事**（不要猜）：
1. 「請貼一張你 Ragic 表單的網址」（用來解 server 與 account）
2. 「請給我你的 Ragic API key」（Ragic 後台 → 個人設定 → 帳號設定 → API key）

從 URL `https://<server>/<account>/<path>/<sheet>?...` 抓出 `<server>` 與 `<account>`，再跑：

```bash
ragic-mcp setup --server <server> --account <account> --api-key <api_key>
```

例如 user 給的是 `https://ap5.ragic.com/mycompany/sales/1` 與 key `XXX`：

```bash
ragic-mcp setup --server ap5.ragic.com --account mycompany --api-key XXX
```

config 會寫到 `~/.config/ragic-mcp/config.json`，權限 0600。**寫完 `ragic-mcp show` 再驗一次**，看到 mask 過的 key 才算成功。

> 安全提醒：API key 出現在你給 user 的命令列裡 → 會進 shell history。跑完 setup 後**主動建議 user 在 terminal 跑 `history -d $(history 1)` 把該行從歷史移掉**，或 revoke 重發。

### 0.5 把 ragic 註冊到 MCP client

判斷 user 用哪個 client：

- **Claude Code**（terminal 裡有 `claude` 命令）：
  ```bash
  claude mcp add --scope user ragic ragic-mcp
  ```
- **Claude Desktop**：告訴 user 編輯 `~/Library/Application Support/Claude/claude_desktop_config.json`（macOS）或 `%APPDATA%\Claude\claude_desktop_config.json`（Windows），加入：
  ```json
  {
    "mcpServers": { "ragic": { "command": "ragic-mcp" } }
  }
  ```
  然後重啟 Claude Desktop。

### 0.6 驗證

請 user 重啟對話視窗，下次他開新 session 時你會看到 `ragic_*` 工具集。先呼叫 `ragic_list_sheets()` 拿到他所有可讀表的樹，這時就能開工。

---

## 1. 這個 MCP server 是什麼

把 Ragic（中文表單型資料庫）的 HTTP API 包成 10 個 MCP tool。你呼叫 tool，server 幫你打 Ragic。讀／寫／簽核都可以。

權限由「使用者在環境變數裡帶的 API key」決定。你不知道 key 有什麼權限——**先試試讀取類，再試寫入**，被 401 擋到就跟使用者回報。

---

## 2. 你必須知道的三個座標

每個查詢／寫入 tool 第一個參數是 `path`、第二個是 `sheet_index`。這兩個值來自 Ragic 表單網址：

```
https://{server}/{account}/<path>/<sheet_index>?PAGEID=...
                          ^^^^^^^^ ^^^^^^^^^^^^^
```

例：`https://www.ragic.com/demo/sales/1?PAGEID=xxx`
→ `path="sales"`、`sheet_index="1"`
（`PAGEID` 是 UI 用的，**不要當 sheet_index**。）

**怎麼拿到所有可用表的清單**：呼叫 **`ragic_list_sheets()`**（無參數）。會回一棵樹，列出帳號下所有 tab 與 sheet，每個 sheet 有：
- key = `sheet_index`
- value = `{name: 中文表名, type: "sheet", seq: ...}`
- 外層 tab key 例如 `/sales` 就是 `path`（去掉開頭斜線）

使用者用中文／英文表名問你（例如「幫我查 XX 表」、「OO 清單裡有沒有 YY」），**第一步先呼叫 `ragic_list_sheets()` 找對應的 path 與 sheet_index**，之後再下 `ragic_list_records` 等。不要等使用者貼 URL。

第三個座標是 `record_id`（單筆）。從 `ragic_list_records` 的回應裡找 `_ragicId`，或 JSON 物件的 key。

第三個座標是 `record_id`（單筆）。從 `ragic_list_records` 的回應裡找 `_ragicId`，或 JSON 物件的 key。

**回傳結構**：
- `ragic_list_sheets` 回 `{account: {children: {<path>: {name, children: {<sheet_index>: {name, type}}}}}}`
- `ragic_list_records` 回 `{record_id: {欄位...}}` 的 dict
- `ragic_get_record` 直接回 `{欄位...}`（已解掉外層 wrap，內含 `_ragicId`）

---

## 3. 欄位識別：**永遠用 field_id**

Ragic 的欄位有兩種身份：

- **欄位名稱（FNAME）**：人看的中文／英文標題，例如「客戶名稱」
- **欄位 ID（EID）**：6–7 位數字，例如 `2000123`，給 API 用

寫入時 body 的 key、`where` 過濾的 `field_id`，**一律用數字 ID**。

怎麼拿到 ID：
1. 先呼叫 `ragic_list_records(path, sheet_index, naming="EID", limit=1)` 看一筆，鍵就是欄位 ID
2. 或呼叫 `ragic_filter_help()` 看常用系統欄位（建立日期 105、更新日期 109 等）

不要憑欄位名稱猜 ID。猜錯了 API 不會報錯，會默默忽略。

---

## 4. 典型工作流

### 4.1 「幫我查 XXX 客戶的訂單」

```
1. ragic_filter_help()                              # 第一次操作這個 sheet 時讀一次
2. ragic_list_records(path, sheet_index,
                      naming="EID", limit=1)        # 拿欄位 ID
3. ragic_list_records(path, sheet_index,
                      where=[{"field_id": "<客戶名稱id>",
                              "op": "like",
                              "value": "XXX"}],
                      limit=20)                     # 真正查詢
```

### 4.2 「新增一筆資料」

```
1. ragic_list_records(..., naming="EID", limit=1)   # 確認欄位 ID
2. ragic_create_record(path, sheet_index,
                       fields={"2000123": "Acme",
                               "2000125": "0912345678"})
```

回應裡會有新 record 的 `_ragicId`，要更新就用它。

### 4.3 「修改某筆欄位」

```
1. ragic_list_records(...) 找到該 record 的 _ragicId
2. ragic_update_record(path, sheet_index, record_id,
                       fields={"2000125": "新號碼"})
```

只傳要改的欄位。其他欄位不會被動到。

### 4.4 「刪除」「簽核」「上鎖」

`ragic_delete_record` / `ragic_approve` / `ragic_lock` / `ragic_unlock` — 都要 `record_id`。

---

## 5. `where` 過濾完整語法

每個條件是個物件：

```json
{"field_id": "1000001", "op": "eq", "value": "Acme"}
```

| op | 意思 |
|---|---|
| `eq` | 等於（精確） |
| `like` | 包含（模糊） |
| `regex` | 正規表示法 |
| `gte` / `lte` | 大於等於／小於等於 |
| `gt` / `lt` | 大於／小於 |
| `eqeq` | 用 Ragic 內部 node id 比對 |

**布林邏輯**：

| 條件組合 | 邏輯 |
|---|---|
| 同 `field_id`、多個 `eq` / `like` / `regex` | **OR** |
| 同 `field_id`、`gte` + `lte`（或 `gt` + `lt`） | **AND**（區間） |
| 不同 `field_id`，多個條件 | **AND** |

**空值篩選**：`value=""` 或省略 → 比對空格

**日期**：`yyyy/MM/dd` 或 `yyyy/MM/dd HH:mm:ss`

**全文檢索**：用 `ragic_search` 而不是組 where

---

## 6. 子表格（subtable）寫入

新增主檔同時帶子表 row：

```json
fields = {
  "2000123": "Dunder Mifflin",
  "_subtable_2000154": {
    "-1": {"2000147": "Jim", "2000148": "Sales"},
    "-2": {"2000147": "Pam", "2000148": "Reception"}
  }
}
```

規則：
- key `_subtable_<父欄位 field_id>`
- 內層 key **負整數**＝新增 row、**正整數**＝編輯既有 row
- 刪除子表 row：在 fields 加 `"_DELSUB_<field_id>": [3, 5]`

---

## 7. 寫入時的可調參數

預設值已經是「多數情況最安全」的選擇。改之前先想想為什麼要改。

| 參數 | 預設 | 什麼時候改 |
|---|---|---|
| `do_formula` | True | 寫死資料、確定不要重算公式時改 False |
| `do_default_value` | create=True、update=False | 想讓 update 也跑預設值才開 |
| `do_workflow` | True | 大量匯入想跳過 workflow 改 False |
| `do_validation` | False | 想強制驗證欄位規則 |
| `check_lock`（update 用） | True | 確定要強制覆寫上鎖資料才改 False（**很少用**） |
| `notification` | True | 大量操作不要洗信給同事 → False |

---

## 8. 錯誤處理

任何 tool 失敗都回 `{"error": "Ragic API 4XX: ...", "status": 4XX, "body": "..."}`，不會直接拋例外。常見：

| status | 意思 | 怎麼辦 |
|---|---|---|
| 401 | API key 錯或無權限 | 跟使用者確認 key／權限 |
| 403 | 帳號或表單沒授權 | 確認 account、path、sheet_index |
| 404 | path／sheet_index／record_id 不存在 | 請使用者貼 URL 重對 |
| 429 | 限速（超過 5 req/sec） | 等一下再試，或減 `limit` |

**特殊**：Ragic 寫入端的權限／驗證失敗會回 **HTTP 200 + body `{"status":"ERROR","msg":"...","code":N}`**。本 MCP 已偵測這種回應並包成 `error` 訊息回給你。常見 `code`：

- `106` 該表單對此 API key 無讀／寫權限
- 看到 `code 106` 在寫入類 tool 失敗 = key 是 read-only，告知使用者並停止再嘗試寫入

---

## 9. 不要做的事

- 不要在沒呼叫過 `ragic_list_records(naming="EID")` 之前就硬編 field_id。
- 不要把欄位中文名當 field_id。
- 不要為了「保險」一次寫一堆 record——逐筆寫，每筆驗證再進下一筆。
- 不要在沒問過使用者前就 `ragic_delete_record`。刪了 Ragic 端沒 undo。
- 不要把 `RAGIC_API_KEY` 寫進你回給使用者的文字裡。

# HANDOFF（只留未完成項；完成即刪）

> 2026-12-08：LC Lab 已建總部私人 repo `lawrence124875/lc-lab-hub`（OWNER-CONTEXT.md 共用規則、PROJECTS.md 專案索引）。開工前先讀總部，再讀本檔。
分支：`claude/project-thread-848ddd`（PR #1 → main，draft）　規格書：https://claude.ai/artifact/QruxaMJ8gs4f6Ne5KY6nTH（用 Claude_Docs read 讀，ref project id=QruxaMJ8gs4f6Ne5KY6nTH）
規則：全免費、機械工作交 GitHub Actions 只讀摘要、回覆簡短繁中、每模組換新串、App 不下單。
已有：骨架、`cost.py`（稅費）、CI、模組1 資料抓取（`backend/src/twalert/data/`）。repo 已 Public、已有 main。

## 架構變更（使用者補充，優先於規格書）
1. 通知一律走 Telegram 機器人（iPhone 免費 Apple ID 側載，無 iOS 推播）；App 有「通知紀錄」頁（讀 Firestore `notifications`）。Android 另保留 FCM。
2. Actions 自動建 Android APK（artifact／Release 可下載）；iOS 以 macOS runner 出未簽名 IPA，供 AltStore／Sideloader 側載（待驗證）。
3. 兩 repo：公開 `tw-stock-alert`（程式＋Actions，無限分鐘）、私人 `tw-stock-data`（params/、backtest/、paper/，已建並推初始提交）。公開 repo 的 Actions 用 secret `DATA_REPO_TOKEN` 存取私人 repo。**程式與 workflow 不得含任何策略參數/結果**。
4. 金鑰僅放 GitHub Secrets：`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`、`FIREBASE_SERVICE_ACCOUNT`、`DATA_REPO_TOKEN`。程式只讀環境變數。
5. Firebase 僅 Spark，無 Cloud Functions；FCM/Firestore 皆由 Actions 內 firebase-admin 寫入。
- 影響：模組6改為「Telegram 盤中/盤前/盤後＋Android FCM＋通知紀錄」；config.py 的策略數值須改由私人 repo 載入。
- 使用者待辦：①設 4 個 Secrets（另一串處理中）②把預設分支改成 `main`（PR #1 已合併）（排程只在預設分支跑）。

## 待辦（依規格書「開發範圍與驗收」）
1. 【程式完成，驗收中】資料抓取｜待：Secrets 設好＋PR 合併＋預設分支 main 後，`data-daily` 連跑 5 交易日（看執行摘要「連續成功日」）。待補來源：ETF 受益權單位數/費用率/規模/成分股、MSCI 調整、法說會、上櫃借券與外資持股（端點待查）。歷史回補：手動跑 `data-backfill`，每次 ≤1 年。
2. 短線評分與名單（0–100、個股/ETF 各10、產業輪動）｜每日自動產出附指標明細｜**必須**對買進訊號呼叫 `twalert.signals.sp500_filter.apply()`（讀來源 `sp500` 最後一筆漲跌幅），App/Telegram 對 `sp500_ref=True` 的訊號顯示 notes「標普 500 參考」
3. 長期名單（個股/ETF 各5）｜每季自動更新
4. 回測（已有：`backtest` workflow＝資產配置＋指數趨勢法，報告寫私人 repo `backtest/latest.md`；待補：個股訊號回測 3/5/10年、進出場點、勝率、最大回撤、對比0050）｜App 可看報表
5. 盤中監控（Actions 每15分，證交所基本市況報導、台指期、美股隔夜盤、ADR溢價、資金分流）｜推播正常1週
6. 通知（Telegram 盤中/盤前/盤後＋Android FCM＋App 通知紀錄頁）｜三類都收到
7. 模擬交易（稅費、訊號紀錄、停損停利、資金控管）｜買到賣算出損益
8. 策略維運（健康度、重新回測、參數建議）｜勝率低時提醒＋新參數
（Flutter App 隨 4/6/7 逐步補；cron 用 UTC：16:30 TW=08:30 UTC）

## 下一串提示詞
「接續 tw-stock-alert，讀 docs/HANDOFF.md 與規格書，做待辦 2（短線評分與名單：0–100 分、個股/ETF 各 10、產業輪動，讀模組1 存的資料，data_ok=False 不產名單；策略參數放私人 repo `tw-stock-data/params/`，公開 repo 不得含參數），順便補模組1 待補來源中 ETF 受益權單位數；測試交給 Actions 只回報摘要；完成後更新 HANDOFF、寫下一串提示詞、開 draft PR。」

## 標普過濾＋配置/趨勢回測（2026-12-08，alert PR #2、data PR #1 已合併）
- 新來源 `sp500`（Yahoo ^GSPC，非關鍵）；打折級距在私人 `params/sp500_filter.json`（tiers），無檔不打折。
- 回測設定在私人 `params/backtest.json`；workflow 輸入可覆蓋。價格用 Yahoo 還原收盤（含分割/配息），單日變動 >35% 視為未還原而停止。
- 報告含「標普過濾檢驗」：前晚標普跌幅分組 → 0050 持有 5/20 日勝率、最大跌幅（評分模組完成前的替代驗證）。
- 趨勢法：t 日收盤判斷、t+1 收盤成交。成本：手續費 0.1425%＋ETF 稅 0.1%。
- 私人 repo 預設分支仍是 `claude/quirky-newton-1zbpuf`（無 main），params PR 需合併進它，workflow 才讀得到。

## 模組1 備忘
- 14 來源實測成功（2026-12-07，CI `live-smoke`）。異常 → `data_ok=False`（模組2+ 必須讀 Firestore `twsa_meta/latest.data_ok`，False 不發建議）＋Telegram。
- 存放：私人 repo `raw/<來源>/<年>/<日期>.csv.gz`、`raw/_health/history.jsonl`；Firestore（與 english-learning-app 等共用專案）一律加前綴 `twsa_`：`twsa_health/<日期>`、`twsa_meta/latest`；原始資料預設不進 Firestore（`FS_RAW=1` 才寫），省共用免費額度。後續模組新增 collection 也要用 `store.col()`。
- 踩坑：台銀匯率網站有機器人驗證 → 改期交所 `dailyFXRateDown`；上櫃月營收端點是 `mopsfin_t187ap05_O`；本機雲端環境連不到證交所，實測一律靠 Actions；`gh api .../actions/jobs/<id>/logs` 可讀日誌。

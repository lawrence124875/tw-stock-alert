# HANDOFF（只留未完成項；完成即刪）

> 2026-12-08：LC Lab 已建總部私人 repo `lawrence124875/lc-lab-hub`（OWNER-CONTEXT.md 共用規則、PROJECTS.md 專案索引）。開工前先讀總部，再讀本檔。
分支：`claude/quirky-newton-1zbpuf`　規格書：https://claude.ai/artifact/QruxaMJ8gs4f6Ne5KY6nTH（用 Claude_Docs read 讀，ref project id=QruxaMJ8gs4f6Ne5KY6nTH）
規則：全免費、機械工作交 GitHub Actions 只讀摘要、回覆簡短繁中、每模組換新串、App 不下單。
已有：骨架、`cost.py`（稅費）、CI。repo 無 main，需使用者先建 main 才能開 PR。

## 架構變更（使用者補充，優先於規格書）
1. 通知一律走 Telegram 機器人（iPhone 免費 Apple ID 側載，無 iOS 推播）；App 有「通知紀錄」頁（讀 Firestore `notifications`）。Android 另保留 FCM。
2. Actions 自動建 Android APK（artifact／Release 可下載）；iOS 以 macOS runner 出未簽名 IPA，供 AltStore／Sideloader 側載（待驗證）。
3. 兩 repo：公開 `tw-stock-alert`（程式＋Actions，無限分鐘）、私人 `tw-stock-data`（params/、backtest/、paper/，已建並推初始提交）。公開 repo 的 Actions 用 secret `DATA_REPO_TOKEN` 存取私人 repo。**程式與 workflow 不得含任何策略參數/結果**。
4. 金鑰僅放 GitHub Secrets：`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`、`FIREBASE_SERVICE_ACCOUNT`、`DATA_REPO_TOKEN`。程式只讀環境變數。
5. Firebase 僅 Spark，無 Cloud Functions；FCM/Firestore 皆由 Actions 內 firebase-admin 寫入。
- 影響：模組6改為「Telegram 盤中/盤前/盤後＋Android FCM＋通知紀錄」；config.py 的策略數值須改由私人 repo 載入。
- 使用者待辦：①將 `tw-stock-alert` 改為 Public（需你確認；公開前確認無機密）②建 `main` ③建 Telegram bot 與 Firebase 專案並設 Secrets ④建 DATA_REPO_TOKEN。

## 待辦（依規格書「開發範圍與驗收」）
1. 資料抓取＋異常防護｜驗收：各來源連續 5 交易日成功、異常會提醒
2. 短線評分與名單（0–100、個股/ETF 各10、產業輪動）｜每日自動產出附指標明細
3. 長期名單（個股/ETF 各5）｜每季自動更新
4. 回測（3/5/10年、進出場點、勝率、最大回撤、對比0050）｜App 可看報表
5. 盤中監控（Actions 每15分，證交所基本市況報導、台指期、美股隔夜盤、ADR溢價、資金分流）｜推播正常1週
6. 通知（Telegram 盤中/盤前/盤後＋Android FCM＋App 通知紀錄頁）｜三類都收到
7. 模擬交易（稅費、訊號紀錄、停損停利、資金控管）｜買到賣算出損益
8. 策略維運（健康度、重新回測、參數建議）｜勝率低時提醒＋新參數
（Flutter App 隨 4/6/7 逐步補；cron 用 UTC：16:30 TW=08:30 UTC）

## 下一串提示詞
「接續 tw-stock-alert，讀 docs/HANDOFF.md 與規格書，做待辦 1（資料抓取＋異常防護，後端 Python＋Actions＋Firestore），測試交給 Actions 只回報摘要；完成後刪該項、更新 HANDOFF 並寫下一串提示詞。」

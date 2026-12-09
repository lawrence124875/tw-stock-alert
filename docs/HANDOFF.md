# HANDOFF（只留未完成項；完成即刪）

> 2026-12-08：LC Lab 已建總部私人 repo `lawrence124875/lc-lab-hub`（OWNER-CONTEXT.md 共用規則、PROJECTS.md 專案索引）。開工前先讀總部，再讀本檔。
分支：`claude/project-thread-wouf6t`（PR #8 → main）　規格書：https://claude.ai/artifact/QruxaMJ8gs4f6Ne5KY6nTH（用 Claude_Docs read 讀，ref project id=QruxaMJ8gs4f6Ne5KY6nTH）
規則：全免費、機械工作交 GitHub Actions 只讀摘要、回覆簡短繁中、每模組換新串、App 不下單。
已有：骨架、`cost.py`（稅費）、CI、模組1 資料抓取（`backend/src/twalert/data/`）。repo 已 Public、已有 main。

## A/B/C 升級（2026-12-09，alert／data 分支 `claude/project-thread-cvra0o`）
### 剩餘待辦（完成即刪）
- 使用者：刪公開 repo 的 `app-latest` release（APK/IPA 已改放私人 repo；session 無刪 release 權限）。
- 排程：本 repo 內建 schedule 從未觸發（event=schedule 0 次，至 12/9 10:20 UTC）。備援 `scheduler.yml`＋`.github/scripts/dispatch_due.py`：外部 cron-job.org 每 15 分鐘 dispatch scheduler，它讀各 workflow 自己的 cron 補跑；已有執行就略過。待使用者建 PAT（Actions 寫入，限 tw-stock-alert）並設 cron-job.org。
- 回補：main 上 dispatch `data-backfill` years=2016-2025（每年一機平行，含 twse_foreign_hold、融資融券、上櫃借券／外資持股、處置／注意）；完成後跑 `b-eval`（新因子十年回測，結果＝固定評分方式）、`strategy-weekly`（含 walk-forward）。
- 使用者確認：`themes-check`（mode=check）產出私人 `themes/check.md` 的「有疑問」清單；每季 suggest 的新成員確認後才加進 `params/themes.json`。
- 驗收：各排程在 main 實跑一次並讀摘要（app-build 在 main 出 APK/IPA 已完成 12/9）。
### 架構（新增）
- 成本 `costs.py`：法定費率在 config；折扣、最低手續費（整股／零股）、滑價在私人 `params/costs.json`。signals_bt 報告並列扣前／扣後＋walk-forward（`params/backtest.json` walk_forward）。
- 虛擬帳戶 `accounts/`（book 零股成交、report 報表、bench 0050 持有／200MA、gate 上線門檻、track 事後追蹤、run 每日）：參數 `params/accounts.json`、`gate.json`；狀態 `paper/accounts/<帳戶>.json`、每日輸入按月 `paper/accounts/log/*.jsonl`（改本金重播用）；Firestore `twsa_accounts/{short,long,us_etf}`、`twsa_report/latest`。App 改本金寫 `twsa_settings/accounts`（規則只允許三個數字欄位，firebase-setup 已套用）。盤中成交記在 `twsa_intraday/<日期>.fills`。
- 風險過濾 `signals/risk.py`（處置／注意／全額交割＋`params/risk.json` 成交值門檻）。新來源：twse/tpex_margin、tpex_sbl、tpex_foreign_hold、twse_punish/notice、tpex_disposal/attention、twse/tpex_cmode、tdcc（週）、etf_nav、mops_conf、tpex_exright。重複欄名：最後一個保留原名、前面加 `_1`（MI_MARGN 融資＝`今日餘額_1`）。
- B：`bfactor/`（matrices 新因子、market 大盤燈號、evaluate 十年回測）；`score.B_KEYS` 只有 `factor/b_eval.json` valid 才計分，否則明細標「（參考）」。燈號參數 `params/market.json`（apply 只在回測有效時打折）。
- C：`signals/explore.py`（全市場評分按產業打包 `twsa_market/<產業>`＋`_index`；題材熱度 `twsa_lists/themes`）、`signals/us_etf.py`（`params/us_etf.json`，`twsa_lists/us_etf`，台股 ETF 名單排除）、`signals/themes_check.py`（MOPS 主要業務核對／每季建議）、`notify/weekly.py`（週六週報）。通知分級：`params/notify.json` min_score 以上才推 Telegram，盤後摘要合併盤中已通知者。部位大小：`params/advice.json` short.risk_pct、max_industry_pct、fcost_buffer。
- 流程：`keepalive`（每月提交＋重新啟用被停用排程）、`notify-failure`（任何 workflow 失敗 → Telegram，workflow_run 集中處理）、data-daily 18:00 補跑（`--need-retry`）、factor-live 當年度改按月切檔 `daily_<年>m<月>.parquet`。
- App：底部「今日／名單／探索／成績單／回測／通知」，盤中改由首頁「大盤」卡進入；指標「?」說明在 `widgets/help.dart`。

## 架構變更（使用者補充，優先於規格書）
1. 通知一律走 Telegram 機器人（iPhone 免費 Apple ID 側載，無 iOS 推播）；App 有「通知紀錄」頁（讀 Firestore `notifications`）。Android 另保留 FCM。
2. Actions 自動建 Android APK（artifact／Release 可下載）；iOS 以 macOS runner 出未簽名 IPA，供 AltStore／Sideloader 側載（待驗證）。
3. 兩 repo：公開 `tw-stock-alert`（程式＋Actions，無限分鐘）、私人 `tw-stock-data`（params/、backtest/、paper/，已建並推初始提交）。公開 repo 的 Actions 用 secret `DATA_REPO_TOKEN` 存取私人 repo。**程式與 workflow 不得含任何策略參數/結果**。
4. 金鑰僅放 GitHub Secrets：`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`、`FIREBASE_SERVICE_ACCOUNT`、`DATA_REPO_TOKEN`。程式只讀環境變數。
5. Firebase 僅 Spark，無 Cloud Functions；FCM/Firestore 皆由 Actions 內 firebase-admin 寫入。
- 影響：模組6改為「Telegram 盤中/盤前/盤後＋Android FCM＋通知紀錄」；config.py 的策略數值須改由私人 repo 載入。

## 待辦（模組2–8 與 App 程式已完成，2026-12-08；剩驗收與資料補齊）
1. 合併：alert PR #8 → main、data PR #2（params）→ `claude/quirky-newton-1zbpuf`。合併後排程才生效（workflow 必須在預設分支）。
2. 驗收：`data-daily` 連跑 5 交易日；`intraday` 推播正常 1 週；三類通知（盤前／盤中／盤後）都收到；`strategy-weekly` 首次手動跑一次（需先有歷史資料）。
3. 待補來源：ETF 費用率／追蹤誤差（無免費結構化來源，長期名單暫不計）、ETF 成分股與 MSCI 調整。
5. iOS：未簽章 IPA 以 Sideloadly＋免費 Apple ID 安裝，7 天需重簽；iPhone 無推播，看 Telegram 與 App 通知紀錄頁。

## 建議價位（2026-12-09，本串分支 claude/project-thread-f936ln）
- 後端 `twalert/advice/`：`short.py`（ATR 進出場＋參數格點回測）、`long_plan.py`（個股估值分批／加碼／減碼、ETF 定期定額＋均線）、`valuation.py`（估值月資料、ROE、月營收）、`run.py`（short／short-bt／long）。參數在私人 `params/advice.json`。
- 排程：`data-daily` 每日跑 short；`strategy-weekly` 跑 short-bt＋long；`valuation-backfill` 手動回補每月估值（2015 起）。
- ROE、月營收優先讀因子回測串的 `factor/panel/{fin,revenue}_*.parquet`，沒有時 ROE 用 PB÷PE 推估。
- App：名單列顯示價位摘要、個股頁「短線／長線建議」、右上角「建議價位設定」（本機覆寫參數，選項＝回測過的組合）。
- 待辦：tpex_valuation 端點以 live-smoke 確認；回補後看 advice/*.md 調預設參數。

## 十年因子比較回測＋實戰追蹤（2026-12-09，alert PR #14/#15/#17/#18、data PR #5 已合併）
- 程式 `backend/src/twalert/factor/`（fetch／panel／backtest／live）；參數只在私人 `params/factor.json`。
- 資料：私人 repo `factor/panel/`：daily_<年>（全市場含下市、管理股票；fnet/tnet/fhold）、revenue_、fin_、exright_（2015–2026）。`factor-data` workflow 每年一台機器平行抓（約 1.5 小時）；可只補某些年份／種類（fyears、kinds、daily_kind=insti）。
- 回測：`factor-backtest`（手動）→ `backtest/factor/report.md|json`、`factor/selected.json`、Firestore `twsa_backtest/factor`。驗證期分界鎖在 `factor/locked.json`（改要 --relock），每次執行記 `factor/trials.jsonl`（報告列累計組合數與驗證期被查看次數）。
- 追蹤：`factor-live` 平日 21:30 補資料＋開／結算模擬批次 → `factor/live.md`、`factor/live/state.json`、Firestore `twsa_factor/live`；滿 3 個月產 `factor/live-eval-*.md` 並 Telegram。App：回測頁 →「因子比較回測與實戰追蹤」。
- 踩坑：證交所漲跌價差在除息日對前日收盤（不含股利）→ 用 TWT49U／櫃買 exDailyQ 參考價；T86 2017/12 後欄名「外陸資買賣超股數(不含外資自營商)」含「自營」；MOPS 偶爾整台機器被擋（重跑該年即可）；勿把報告放 `backtest/*-report.json`（signals_bt 會誤讀）。

## App 外觀（2026-12-09）
- 名稱定「外資雷達」（使用者選）；圖示由 `app/tool/make_icon.py` 產生（改圖改腳本再跑）；跟隨系統深色模式（`ThemeMode.system`）；首頁「今日」儀表板（`pages/home_page.dart`：資料狀態、大盤、名單前5、最新通知，使用者選的 UI 方向 A）；名單頁可切前 10／20 名（存本機，私人 params n=20）。離線可開（推播訂閱不阻塞啟動，Firestore 本機快取＋「離線中」提示條）。

## 模組2–8 與 App 架構（2026-12-08）
- 每日 16:30 `data-daily`：抓資料 → `twalert.signals.run`（短線名單＋標普過濾 → 自動模擬交易 → App 圖表資料 `twsa_stock/<代號>` → 盤後摘要）。
- 08:30 `premarket`：昨晚美股、用最新標普重算買進分數、事件日曆（`twsa_meta/events`）。
- 09:00–13:30 每 15 分 `intraday`：名單分數 ≥ 門檻且盤中確認數達標 → 推播（同檔一天一次，記在 `twsa_intraday/<日期>`）。
- 每季 `long-list`；每週六 `strategy-weekly`（訊號回測＋健康度／參數建議 → `params/suggested/`，使用者跑 `adopt-params` 採用）；每週一 09:00 `weekly-health`（Telegram 摘要，不需 Claude）。
- 參數全在私人 `params/`：scoring、paper、intraday、long、maintenance、sp500_filter、backtest。程式沒有任何數值預設。
- Firestore（App 讀）：`twsa_lists/{short,long}`、`twsa_paper/auto`、`twsa_backtest/{signals,alloc}`、`twsa_strategy/health`、`twsa_intraday/latest`、`twsa_notifications`、`twsa_stock/<代號>`。規則只附加「twsa_ 開頭可讀」段落（`firebase-setup` workflow；舊版規則可在 Firebase 主控台還原）。
- App：`app/`（Flutter 3.50，material_ui 套件、syncfusion 圖表；K 線從 Yahoo、法人從 Firestore；「我的模擬」存手機本機）。`app-build` 由服務帳戶產生 Firebase 用戶端設定（`--dart-define-from-file`，不進 repo），Android 簽章金鑰存私人 repo `_setup/`，產物只在 main 直接上傳到私人 repo tw-stock-data 的 Release `app-latest`（不放公開 repo Release／Artifacts；用 DATA_REPO_TOKEN）。

## 下一串提示詞
「接續 tw-stock-alert＋tw-stock-data，先讀 lc-lab-hub 總部規則再讀 docs/HANDOFF.md。處理「A/B/C 升級 → 剩餘待辦」：確認 10 年回補完成後跑 b-eval 與 strategy-weekly，讀 Actions 摘要確認 data-daily（含 18:00 補跑）／intraday／premarket／weekly-report／keepalive 在 main 正常，回報 themes-check 疑問清單。測試交給 Actions 只回報摘要。」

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

# HANDOFF（只留未完成項；完成即刪）

> 2026-12-08：LC Lab 已建總部私人 repo `lawrence124875/lc-lab-hub`（OWNER-CONTEXT.md 共用規則、PROJECTS.md 專案索引）。開工前先讀總部，再讀本檔。
分支：`claude/project-thread-wouf6t`（PR #8 → main）　規格書：https://claude.ai/artifact/QruxaMJ8gs4f6Ne5KY6nTH（用 Claude_Docs read 讀，ref project id=QruxaMJ8gs4f6Ne5KY6nTH）
規則：全免費、機械工作交 GitHub Actions 只讀摘要、回覆簡短繁中、每模組換新串、App 不下單。
已有：骨架、`cost.py`（稅費）、CI、模組1 資料抓取（`backend/src/twalert/data/`）。repo 已 Public、已有 main。

## 本串待辦（A→B→C，2026-12-09 起，分支 `claude/project-thread-cvra0o`；完成一項刪一項）
規則：全免費；App 不下單；策略參數／結果只放私人 repo（params/ 等），公開 repo 無數值；Firestore 加 twsa_ 前綴、按群組打包寫入。
- A1 signals_bt 計入手續費（折扣參數）、證交稅（股 0.3%／ETF 0.1%）、滑價；樣本外／walk-forward；報告並列扣成本前後
- A2 data-backfill 逐年往前補滿 10 年；twse_foreign_hold 改 history=True 並回補
- A3 三個虛擬帳戶（短線／長期名單／美股 ETF，各 30 萬，App 可改本金→封存重算、門檻重計時）；盤中通知價＋滑價、盤後隔日開盤；零股（最低手續費＋稅）；分數排序、單檔上限、最多檔數；報表（淨值、已實現／未實現、總／年化、勝率、獲利因子、MDD、對比 0050 持有與 200MA 趨勢；依階段／題材／訊號組合）；真實成交輸入欄位
- A4 短線通知 5／20／60 日後報酬追蹤
- A5 上線門檻 params/gate.json：模擬→虛擬小額→虛擬正常，自動升降級＋Telegram
- A6 每月保活提交；workflow 失敗發 Telegram；data-daily 18:00 補跑（data_ok=False 才跑）；私人 repo 預設分支改 main；修 parquet 每日整檔重寫
- A7 排除處置／注意／全額交割；成交值門檻（params）
- B1 大盤風險燈號（台指期外資未平倉、標普、匯率）
- B2 新來源：集保大戶週變化、融資融券、上櫃借券、上櫃外資持股（注意公布時間／lag）
- B3 外資持有成本估算（連買期加權均價、現價距成本%、可調建議進場價）
- B4 事件日曆：月營收公布日、除權息、法說會、FOMC；營收年增＋外資買超篩選
- B5 新台幣升值＋外資買超加分
- B 規則：新因子先回測，有效才進評分，無效只顯示；之後固定評分方式
- C1 全市場每日評分＋建議價，按產業打包寫 Firestore；App「探索」頁
- C2 題材／產業排行（themes.json 在私人 params；MOPS 主要業務核對、每季建議新成員；熱度排行；前 10/20＋流動性門檻）
- C3 美股 ETF 獨立分類＋獨立虛擬帳戶（00646、00662、00757、00830、00668、00924）
- C4 App：首頁燈號、個股「籌碼」分頁＋題材標籤、「成績單」頁、回測頁扣成本前後＋樣本外、指標「?」說明
- C5 部位大小建議（ATR 停損、固定風險比例）＋產業集中提示
- C6 Telegram 分級（高分／異常／升降級）、盤後摘要、週報、同檔合併
- 驗收：CI 全過；各排程在 main 實跑並讀摘要；app-build 產出 APK／IPA
- 總部規則待確認：OWNER-CONTEXT 規定 APK/IPA 發佈到私人 repo Release，目前在公開 repo Release `app-latest`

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
3. 歷史回補：12/8 已跑 2025-12-01~2026-12-07；回測 3/5/10 年需再手動跑 `data-backfill` 逐年往前（每次 ≤1 年，同時只能排一個）。`twse_foreign_hold` 尚未設 history=True（長期名單外資持股趨勢目前只靠每日累積）。
4. 待補來源：ETF 費用率／追蹤誤差（無免費結構化來源，長期名單暫不計）、ETF 成分股與 MSCI 調整、法說會、上櫃借券與外資持股。ETF「成分股外資動向」暫以大盤外資與 ETF 本身外資買超代替。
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
- App：`app/`（Flutter 3.50，material_ui 套件、syncfusion 圖表；K 線從 Yahoo、法人從 Firestore；「我的模擬」存手機本機）。`app-build` 由服務帳戶產生 Firebase 用戶端設定（`--dart-define-from-file`，不進 repo），Android 簽章金鑰存私人 repo `_setup/`，產物發布到 Release `app-latest`。

## 下一串提示詞
「接續 tw-stock-alert，讀 docs/HANDOFF.md。確認 PR 已合併、各排程已在 main 跑過；讀 Actions 摘要檢查 data-daily／premarket／intraday／strategy-weekly 是否正常並修正；繼續逐年回補歷史資料後跑 strategy-weekly；補待補來源。測試交給 Actions 只回報摘要。」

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

// 「?」新手白話說明：每個指標旁放一個小問號，點了跳出解釋。
import 'package:material_ui/material_ui.dart';

const helpText = <String, String>{
  '淨值': '帳戶現在值多少錢：現金＋持股用最新收盤價算的市值。',
  '已實現損益': '已經賣掉的股票賺或賠的錢（已扣手續費、證交稅、滑價）。',
  '未實現損益': '還沒賣的股票，用今天收盤價算的帳面賺賠。',
  '總報酬': '從開始到現在，淨值比本金多（少）了幾 %。',
  '年化報酬': '把總報酬換算成「平均每年」賺幾 %，方便跟定存或 0050 比較。',
  '勝率': '已結算的交易裡，賺錢的筆數占幾 %。勝率高不代表一定賺，還要看賺賠比。',
  '獲利因子': '全部賺的錢 ÷ 全部賠的錢。大於 1 才是整體賺錢；1.3 以上比較穩。',
  '最大回撤': '淨值從最高點往下跌最多跌了幾 %，代表最慘時要忍受的虧損。',
  '0050 買進持有': '同一段時間如果只買 0050 放著不動，報酬是多少。用來檢查策略有沒有比大盤好。',
  '200 日均線趨勢法': '0050 收盤站上 200 日均線就持有、跌破就賣出換現金的簡單方法，當作第二個比較基準。',
  '上線門檻': '虛擬帳戶要先連續達標一段時間，才會從「模擬」升到「虛擬小額」再到「虛擬正常資金」；這是練習用，App 不會下單。',
  '模擬': '第一階段：用全部虛擬本金照通知自動進出，累積績效紀錄。',
  '虛擬小額': '第二階段：只動用一小部分資金、每筆最多虧本金 1%，確認實際表現跟模擬一致。',
  '虛擬正常資金': '第三階段：門檻都達標後用全部虛擬本金運作；回撤太大或健康度連續紅燈會自動降級。',
  '健康度': '每週檢查最近訊號的勝率有沒有明顯比回測差；連續紅燈代表策略可能失效。',
  '訊號事後追蹤': '每則短線通知發出後 5、20、60 個交易日，股價漲跌了多少（未扣成本），用來檢查通知準不準。',
  '扣成本前後': '扣成本前＝只看股價漲跌；扣成本後＝再扣手續費（含折扣）、證交稅（股票 0.3%、ETF 0.1%）與滑價，才是真的能拿到的報酬。',
  '樣本外': '用過去一段資料挑參數，再拿「之後、沒用來挑參數」的資料檢驗；樣本外還有效才比較可信。',
  'walk-forward': '一段一段往前滾：每次用前幾年挑門檻，下一年驗證，再往後移，全部驗證段合起來看。',
  '大盤燈號': '把外資台指期未平倉、美股標普 500、新台幣匯率三項合成紅黃綠燈。綠燈偏多、紅燈偏空；回測有效時紅黃燈會把買進分數打折。',
  '外資成本': '外資最近一段連續買超期間的平均買價（估算）。股價接近或略高於這個價位，常被視為支撐。',
  '融資': '散戶借錢買股票的餘額。短時間大增代表追價的人多，籌碼較亂。',
  '借券賣出': '借股票來賣（看空）的餘額。增加代表看空的人變多。',
  '大戶持股': '集保資料中持有 400 張以上的大戶，合計持股占比；每週更新。',
  '題材': '依公司主要業務分類的熱門主題。「主業」＝主要營收來源；「沾邊」＝有相關但非主力；「早期題材」＝還在發展初期，波動大。',
  '題材熱度': '題材內所有成員近 5 日外資＋投信買超金額加總；「加速」表示比前 5 日更多；「相對大盤」是成員近 20 日平均漲幅減 0050。',
  '分數': '0–100 分，綜合外資買超、投信同步、營收、股價動能等指標；新指標要先通過十年回測才會計分，否則標「參考」。',
  '建議股數': '用 ATR 停損算出「如果停損，最多只虧帳戶固定比例」時可以買幾股（零股）；同產業太集中會提醒。',
  '折溢價': 'ETF 市價比淨值貴（溢價）或便宜（折價）幾 %。溢價太高時買進等於多付錢。',
  '受益權單位數': 'ETF 流通在外的單位數。增加代表有資金申購流入。',
  '真實成交紀錄': '自己在券商實際成交的紀錄（手動輸入、只存在手機），可以跟虛擬帳戶的報酬並排比較。',
};

class Help extends StatelessWidget {
  final String term;
  const Help(this.term, {super.key});
  @override
  Widget build(BuildContext context) => InkWell(
        customBorder: const CircleBorder(),
        onTap: () => showDialog<void>(
          context: context,
          builder: (c) => AlertDialog(
            title: Text(term),
            content: Text(helpText[term] ?? '尚無說明'),
            actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('知道了'))],
          ),
        ),
        child: const Padding(
          padding: EdgeInsets.all(2),
          child: Icon(Icons.help_outline, size: 16, color: Colors.grey),
        ),
      );
}

/// 文字＋問號
Widget labelHelp(String label, {String? term, TextStyle? style}) => Row(mainAxisSize: MainAxisSize.min, children: [
      Flexible(child: Text(label, style: style)),
      Help(term ?? label),
    ]);

/// 統計格：數值＋標籤＋問號
class HelpStat extends StatelessWidget {
  final String label, value;
  final Color? color;
  final String? term;
  const HelpStat(this.label, this.value, {super.key, this.color, this.term});
  @override
  Widget build(BuildContext context) => Column(children: [
        Text(value, style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold, color: color)),
        const SizedBox(height: 2),
        labelHelp(label, term: term, style: const TextStyle(fontSize: 12, color: Colors.grey)),
      ]);
}

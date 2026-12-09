import 'package:material_ui/material_ui.dart';

import '../data.dart';
import '../widgets/advice_view.dart';
import '../widgets/charts.dart';
import '../widgets/common.dart';
import '../widgets/help.dart';

class StockPage extends StatefulWidget {
  final Map<String, dynamic> item;
  const StockPage({super.key, required this.item});
  @override
  State<StockPage> createState() => _StockPageState();
}

class _StockPageState extends State<StockPage> {
  String range = '3M';
  late Future<List<Candle>> candles;
  Map<String, dynamic> get x => widget.item;

  @override
  void initState() {
    super.initState();
    candles = fetchCandles('${x['code']}', '${x['market'] ?? ''}').catchError((_) => <Candle>[]);
  }

  @override
  Widget build(BuildContext context) {
    final det = (x['details'] as List? ?? []).cast<String>();
    final notes = (x['notes'] as List? ?? []).cast<String>();
    final themes = (x['themes'] as List? ?? []).map((e) => Map<String, dynamic>.from(e as Map)).toList();
    final head = [
      ListTile(
        leading: x['score'] == null ? null : ScoreBadge(numOf(x['score'])!),
        title: Text('收盤 ${x['close'] ?? '-'}'),
        subtitle: Text([x['industry'], x['market']].where((e) => e != null && '$e'.isNotEmpty).join('・')),
        trailing: const Help('分數'),
      ),
      if (themes.isNotEmpty)
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12),
          child: Wrap(spacing: 6, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
            for (final t in themes)
              Chip(
                visualDensity: VisualDensity.compact,
                label: Text('${t['theme']}・${t['role']}${t['early'] == true ? '・早期題材' : ''}', style: const TextStyle(fontSize: 12)),
              ),
            const Help('題材'),
          ]),
        ),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 12), child: RangeBar(value: range, onChanged: (r) => setState(() => range = r))),
    ];
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: Text('${x['code']} ${x['name']}'),
          bottom: const TabBar(tabs: [Tab(text: '走勢'), Tab(text: '籌碼')]),
        ),
        floatingActionButton: FloatingActionButton.extended(
          onPressed: () => buyDialog(context, x),
          icon: const Icon(Icons.add_shopping_cart),
          label: const Text('模擬買進'),
        ),
        body: TabBarView(children: [
          ListView(padding: const EdgeInsets.only(bottom: 90), children: [
            ...head,
            const Padding(padding: EdgeInsets.fromLTRB(16, 8, 16, 0), child: Text('雙指縮放、左右滑動、長按看數值', style: TextStyle(fontSize: 12, color: Colors.grey))),
            section('K 線'),
            FutureBuilder<List<Candle>>(
              future: candles,
              builder: (_, s) => s.hasData ? KLineChart(data: s.data!, range: range) : const SizedBox(height: 280, child: Center(child: CircularProgressIndicator())),
            ),
            if (det.isNotEmpty) section('指標明細'),
            for (final d in det) ListTile(dense: true, leading: const Icon(Icons.check_circle_outline, size: 18), title: Text(d)),
            for (final n in notes) ListTile(dense: true, leading: const Icon(Icons.warning_amber, color: Colors.orange, size: 18), title: Text(n)),
            AdvicePanel(code: '${x['code']}'),
            const Padding(
              padding: EdgeInsets.all(16),
              child: Text('僅供研究參考，非投資建議。App 不會下單。', style: TextStyle(fontSize: 12, color: Colors.grey)),
            ),
          ]),
          StreamBuilder<Map<String, dynamic>?>(
            stream: watchDoc('stock', '${x['code']}'),
            builder: (_, s) {
              final flows = s.data?['flows'] as List?;
              return ListView(padding: const EdgeInsets.only(bottom: 90), children: [
                ...head,
                if (x['fcost'] != null || (x['features'] as Map?)?['fcost'] != null)
                  ListTile(
                    dense: true,
                    title: labelHelp('外資成本約 ${x['fcost'] ?? (x['features'] as Map)['fcost']}', term: '外資成本'),
                    subtitle: Text('現價距成本 ${pct(x['fcost_gap'] ?? (x['features'] as Map?)?['fcost_gap'])}'),
                  ),
                section('外資／投信買賣超'),
                FlowChart(data: parseFlows(flows), range: range),
                ListTile(dense: true, title: labelHelp('融資餘額（張）', term: '融資')),
                SimpleLine(data: parseSeries(flows, 'm'), name: '融資', unit: '張', range: range),
                ListTile(dense: true, title: labelHelp('借券賣出餘額（張）', term: '借券賣出')),
                SimpleLine(data: parseSeries(flows, 's'), name: '借券', unit: '張', range: range),
                ListTile(dense: true, title: labelHelp('400 張以上大戶持股（%）', term: '大戶持股')),
                SimpleLine(data: parseSeries(s.data?['big'] as List?, 'v'), name: '大戶', unit: '%', range: range),
                if (s.data == null)
                  const Padding(padding: EdgeInsets.all(16), child: Text('這檔不在名單或持股內，籌碼歷史只提供名單標的', style: TextStyle(color: Colors.grey))),
              ]);
            },
          ),
        ]),
      ),
    );
  }
}

Future<void> buyDialog(BuildContext context, Map<String, dynamic> x) async {
  final code = '${x['code']}', market = '${x['market'] ?? ''}';
  final px = await fetchQuote(code, market) ?? numOf(x['close']);
  if (!context.mounted) return;
  if (px == null) {
    ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('取不到價格，請稍後再試')));
    return;
  }
  final ctl = TextEditingController(text: '1000');
  final ok = await showDialog<bool>(
    context: context,
    builder: (c) => AlertDialog(
      title: Text('模擬買進 $code ${x['name']}'),
      content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('目前價格 $px（以此價鎖定）'),
        const SizedBox(height: 8),
        TextField(controller: ctl, keyboardType: TextInputType.number, decoration: const InputDecoration(labelText: '股數（1 張 = 1000 股）')),
        const SizedBox(height: 8),
        const Text('會計入手續費 0.1425%，賣出時再扣證交稅', style: TextStyle(fontSize: 12, color: Colors.grey)),
      ]),
      actions: [
        TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('取消')),
        FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('買進')),
      ],
    ),
  );
  final qty = int.tryParse(ctl.text) ?? 0;
  if (ok != true || qty <= 0) return;
  await MyTrades.add(Trade(code, '${x['name']}', market, qty, px, DateTime.now(), (x['details'] as List? ?? []).cast<String>()));
  if (context.mounted) {
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('已模擬買進 $code $qty 股 @ $px，可到「模擬」頁查看')));
  }
}

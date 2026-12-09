import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../advice.dart';
import '../data.dart';
import '../widgets/advice_view.dart';
import '../widgets/common.dart';
import 'stock_page.dart';

class ListsPage extends StatefulWidget {
  const ListsPage({super.key});
  @override
  State<ListsPage> createState() => _ListsPageState();
}

class _ListsPageState extends State<ListsPage> {
  String kind = 'short';
  int topN = 10; // 顯示前幾名（10／20），存手機本機

  @override
  void initState() {
    super.initState();
    SharedPreferences.getInstance().then((p) {
      if (mounted) setState(() => topN = p.getInt('list_top_n') ?? 10);
    });
  }

  void _setTopN(int v) {
    setState(() => topN = v);
    SharedPreferences.getInstance().then((p) => p.setInt('list_top_n', v));
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      Padding(
        padding: const EdgeInsets.all(12),
        child: Row(children: [
          Expanded(child: SegmentedButton<String>(
          segments: const [
            ButtonSegment(value: 'short', label: Text('短線名單'), icon: Icon(Icons.flash_on)),
            ButtonSegment(value: 'long', label: Text('長期名單'), icon: Icon(Icons.savings)),
          ],
          selected: {kind},
          onSelectionChanged: (s) => setState(() => kind = s.first),
          )),
          const SizedBox(width: 8),
          PopupMenuButton<int>(
            tooltip: '顯示筆數',
            initialValue: topN,
            onSelected: _setTopN,
            itemBuilder: (_) => [for (final v in [10, 20]) PopupMenuItem(value: v, child: Text('前 $v 名'))],
            child: Chip(label: Text('前 $topN')),
          ),
        ]),
      ),
      Expanded(
        child: StreamBuilder<Map<String, dynamic>?>(
          stream: watchDoc('lists', kind),
          builder: (context, snap) {
            final d = snap.data;
            if (!firebaseReady) return const Empty('尚未連線資料庫');
            if (snap.connectionState == ConnectionState.waiting) return const Center(child: CircularProgressIndicator());
            if (d == null) return const Empty('名單尚未產生');
            if (d['data_ok'] == false) return Empty('${ymdText(d['date'])} 資料異常，今日不發建議');
            return StreamBuilder<Map<String, dynamic>?>(
              stream: watchDoc('advice', kind),
              builder: (_, a) => ValueListenableBuilder(
                valueListenable: advicePrefs,
                builder: (_, _, _) => _ListBody(d: d, isShort: kind == 'short', topN: topN, advice: a.data),
              ),
            );
          },
        ),
      ),
    ]);
  }
}

class _ListBody extends StatelessWidget {
  final Map<String, dynamic> d;
  final bool isShort;
  final int topN;
  final Map<String, dynamic>? advice;
  const _ListBody({required this.d, required this.isShort, required this.topN, this.advice});
  @override
  Widget build(BuildContext context) {
    final tabs = ['個股', 'ETF', if (isShort) '產業輪動'];
    return DefaultTabController(
      length: tabs.length,
      child: Column(children: [
        ListTile(
          dense: true,
          title: Text('資料日 ${ymdText(d['date'])}'),
          subtitle: isShort && d['sp500_chg'] != null ? Text('前晚標普 500 ${pct(d['sp500_chg'])}') : null,
          trailing: isShort && d['push_threshold'] != null ? Text('推播門檻 ${d['push_threshold']} 分') : null,
        ),
        TabBar(tabs: [for (final t in tabs) Tab(text: t)]),
        Expanded(
          child: TabBarView(children: [
            _items(context, d['stocks']),
            _items(context, d['etfs']),
            if (isShort) _sectors(d['sectors']),
          ]),
        ),
      ]),
    );
  }

  Widget _items(BuildContext context, List? items) {
    if (items == null || items.isEmpty) return const Empty('今日沒有符合條件的標的');
    final shown = items.take(topN).toList();
    return ListView.separated(
      itemCount: shown.length,
      separatorBuilder: (_, _) => const Divider(height: 1),
      itemBuilder: (_, i) {
        final x = Map<String, dynamic>.from(shown[i]);
        final det = (x['details'] as List? ?? []).cast<String>();
        final adv = adviceSummary(advice, '${x['code']}', isShort);
        return ListTile(
          leading: ScoreBadge(numOf(x['score']) ?? 0),
          title: Text('${x['code']}  ${x['name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
          subtitle: Text([
            if (x['sp500_ref'] == true) '⚠️ 標普 500 參考',
            ...det.take(adv == null ? 2 : 1),
            ?adv,
          ].join('\n')),
          trailing: x['close'] == null ? null : Text('${x['close']}'),
          isThreeLine: det.length > 1 || adv != null,
          onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => StockPage(item: x))),
        );
      },
    );
  }

  Widget _sectors(List? s) {
    if (s == null || s.isEmpty) return const Empty('無產業資料');
    return ListView(children: [
      const ListTile(dense: true, title: Text('外資買超依產業加總（億元）'), trailing: Text('今日 ／ 近5日')),
      for (final e in s)
        ListTile(
          dense: true,
          title: Text('${e['industry']}'),
          trailing: Text.rich(TextSpan(children: [
            TextSpan(text: '${numOf(e['net_1d'])?.toStringAsFixed(1)}', style: TextStyle(color: pnlColor(numOf(e['net_1d'])))),
            const TextSpan(text: '  ／  '),
            TextSpan(
                text: '${numOf(e['net_5d'])?.toStringAsFixed(1)}',
                style: TextStyle(color: pnlColor(numOf(e['net_5d'])), fontWeight: FontWeight.bold)),
          ])),
        ),
    ]);
  }
}

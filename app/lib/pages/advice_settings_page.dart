import 'package:material_ui/material_ui.dart';

import '../advice.dart';
import '../data.dart';
import '../widgets/common.dart';

/// 建議價位參數（存手機本機）：選項來自伺服器回測過的組合，旁邊即時顯示該組合的回測結果
class AdviceSettingsPage extends StatelessWidget {
  const AdviceSettingsPage({super.key});

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('建議價位設定'), actions: [
          TextButton(onPressed: resetAdvicePrefs, child: const Text('恢復預設')),
        ]),
        body: ValueListenableBuilder(
          valueListenable: advicePrefs,
          builder: (_, _, _) => StreamBuilder<Map<String, dynamic>?>(
            stream: watchDoc('advice', 'short'),
            builder: (_, s) => StreamBuilder<Map<String, dynamic>?>(
              stream: watchDoc('advice', 'long'),
              builder: (_, l) {
                if (!firebaseReady) return const Empty('尚未連線資料庫');
                return ListView(padding: const EdgeInsets.only(bottom: 32), children: [
                  ..._short(context, s.data),
                  ..._stock(context, l.data),
                  ..._etf(context, l.data),
                  const Padding(
                    padding: EdgeInsets.all(16),
                    child: Text('選項為每週回測過的組合；調整後名單與個股頁的價位立即重算。僅供研究參考。',
                        style: TextStyle(fontSize: 12, color: Colors.grey)),
                  ),
                ]);
              },
            ),
          ),
        ),
      );

  Widget _pick(BuildContext context, String group, String key, String label, List opts, Map<String, dynamic> q,
      {String Function(dynamic)? fmt}) {
    if (opts.isEmpty) return ListTile(dense: true, title: Text(label), trailing: Text('${q[key] ?? '-'}'));
    final f = fmt ?? ((v) => '$v');
    final cur = opts.firstWhere((o) => sameVal(o, q[key]), orElse: () => null);
    return ListTile(
      dense: true,
      title: Text(label),
      trailing: DropdownButton<dynamic>(
        value: cur,
        hint: Text('${q[key] ?? '-'}'),
        items: [for (final o in opts) DropdownMenuItem(value: o, child: Text(f(o)))],
        onChanged: (v) => setAdvicePref(group, key, v),
      ),
    );
  }

  Widget _table(List<String> head, List<List<String>> rows, int? hl) => SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 12),
        child: DataTable(
          columnSpacing: 14,
          headingRowHeight: 32,
          dataRowMinHeight: 28,
          dataRowMaxHeight: 32,
          columns: [for (final h in head) DataColumn(label: Text(h, style: const TextStyle(fontSize: 12)))],
          rows: [
            for (var i = 0; i < rows.length; i++)
              DataRow(
                selected: i == hl,
                cells: [for (final c in rows[i]) DataCell(Text(c, style: const TextStyle(fontSize: 12)))],
              ),
          ],
        ),
      );

  List<Widget> _short(BuildContext context, Map<String, dynamic>? d) {
    if (d == null) return [section('短線'), const ListTile(title: Text('短線建議尚未產生'))];
    final q = effParams(mapOf(d['params']), 'short');
    final bt = mapOf(d['bt']);
    final grid = listOf(bt['grid']).map(mapOf).toList();
    final keys = listOf(bt['grid_keys']).map((e) => '$e').toList();
    String n(dynamic v) => '$v';
    grid.sort((a, b) => (numOf(mapOf(b['all'])['avg_ret']) ?? -99).compareTo(numOf(mapOf(a['all'])['avg_ret']) ?? -99));
    final cur = gridRow(grid, keys, q);
    final names = {'atr_days': 'ATR 天數', 'low_days': '低點天數', 'stop_atr': '停損 ATR', 'tp_atr': '停利 ATR', 'hold_days': '持有日'};
    return [
      section('短線', trailing: Text(bt.isEmpty ? '尚無回測' : '回測 ${ymdText(bt['from'])}–${ymdText(bt['to'])}',
          style: const TextStyle(fontSize: 12, color: Colors.grey))),
      _pick(context, 'short', 'atr_days', 'ATR 計算天數', gridOptions(grid, 'atr_days'), q, fmt: (v) => '$v 日'),
      _pick(context, 'short', 'stop_atr', '停損：ATR 倍數', gridOptions(grid, 'stop_atr'), q, fmt: (v) => '$v 倍'),
      _pick(context, 'short', 'tp_atr', '停利：ATR 倍數', gridOptions(grid, 'tp_atr'), q, fmt: (v) => '$v 倍'),
      _pick(context, 'short', 'hold_days', '時間出場', gridOptions(grid, 'hold_days'), q, fmt: (v) => '$v 日'),
      _pick(context, 'short', 'low_days', '近期低點天數', gridOptions(grid, 'low_days'), q, fmt: (v) => '$v 日'),
      _pick(context, 'short', 'stop_mode', '停損取法', const ['tighter', 'wider', 'atr', 'low'], q,
          fmt: (v) => const {'tighter': '較近者', 'wider': '較遠者', 'atr': '只用 ATR', 'low': '只用低點'}[v] ?? n(v)),
      _pick(context, 'short', 'tp_mode', '停利取法', const ['min', 'max', 'atr', 'hist'], q,
          fmt: (v) => const {'min': '較近者', 'max': '較遠者', 'atr': '只用 ATR', 'hist': '只用歷史漲幅'}[v] ?? n(v)),
      ListTile(
        dense: true,
        leading: const Icon(Icons.analytics_outlined, size: 20),
        title: Text(cur == null ? '此組合未回測（只有表中組合有結果）' : '目前組合：${statLine(mapOf(cur['all']))}'),
        subtitle: cur == null ? null : Text('後段驗證：${statLine(mapOf(cur['valid']))}・進場成功 ${cur['entry_rate']}%'),
      ),
      if (grid.isNotEmpty)
        _table([for (final k in keys) names[k] ?? k, '筆數', '勝率', '平均', '風報比', '後段平均'], [
          for (final g in grid)
            [
              for (final k in keys) n(g[k]),
              n(mapOf(g['all'])['n']),
              '${mapOf(g['all'])['win_rate'] ?? '-'}%',
              '${mapOf(g['all'])['avg_ret'] ?? '-'}%',
              n(mapOf(g['all'])['rr'] ?? '-'),
              '${mapOf(g['valid'])['avg_ret'] ?? '-'}%',
            ]
        ], cur == null ? null : grid.indexOf(cur)),
    ];
  }

  List<Widget> _stock(BuildContext context, Map<String, dynamic>? d) {
    if (d == null) return [section('長線個股'), const ListTile(title: Text('長線建議尚未產生'))];
    final q = effParams(mapOf(mapOf(d['params'])['stock']), 'stock');
    final g = mapOf(mapOf(d['bt'])['stock']);
    final grid = listOf(g['grid']).map(mapOf).toList();
    final keys = listOf(g['grid_keys']).map((e) => '$e').toList();
    grid.sort((a, b) => (numOf(b['xirr_median']) ?? -99).compareTo(numOf(a['xirr_median']) ?? -99));
    final cur = gridRow(grid, keys, q);
    final names = {'years': '估值年數', 'entry_pct': '進場百分位', 'n_batches': '批數', 'reduce_pct': '減碼百分位'};
    return [
      section('長線個股', trailing: Text('回測 ${g['universe'] ?? 0} 檔', style: const TextStyle(fontSize: 12, color: Colors.grey))),
      _pick(context, 'stock', 'years', '估值歷史年數', gridOptions(grid, 'years'), q, fmt: (v) => '$v 年'),
      _pick(context, 'stock', 'entry_pct', '低於百分位才進場', gridOptions(grid, 'entry_pct'), q, fmt: (v) => '$v'),
      _pick(context, 'stock', 'n_batches', '分批數', gridOptions(grid, 'n_batches'), q, fmt: (v) => '$v 批'),
      _pick(context, 'stock', 'reduce_pct', '估值高於百分位減碼', gridOptions(grid, 'reduce_pct'), q, fmt: (v) => '$v'),
      _pick(context, 'stock', 'metric', '估值指標', const ['either', 'pe', 'yield'], q,
          fmt: (v) => const {'either': '本益比或殖利率', 'pe': '只看本益比', 'yield': '只看殖利率'}[v] ?? '$v'),
      ListTile(
        dense: true,
        leading: const Icon(Icons.analytics_outlined, size: 20),
        title: Text(cur == null ? '此組合未回測' : '目前組合（中位數）：${longLine(cur)}'),
        subtitle: cur == null ? null : Text('獲利檔數 ${cur['profitable'] ?? '-'}%・最差跌幅 ${cur['mdd_worst'] ?? '-'}%'),
      ),
      if (grid.isNotEmpty)
        _table([for (final k in keys) names[k] ?? k, '勝率', '年化', '最大跌幅', '獲利檔%'], [
          for (final r in grid)
            [for (final k in keys) '${r[k]}', '${r['win_rate'] ?? '-'}%', '${r['xirr_median'] ?? '-'}%', '${r['mdd_median'] ?? '-'}%', '${r['profitable'] ?? '-'}']
        ], cur == null ? null : grid.indexOf(cur)),
      if (g['note'] != null) ListTile(dense: true, title: Text('${g['note']}', style: const TextStyle(fontSize: 12, color: Colors.grey))),
    ];
  }

  List<Widget> _etf(BuildContext context, Map<String, dynamic>? d) {
    if (d == null) return const [];
    final q = effParams(mapOf(mapOf(d['params'])['etf']), 'etf');
    final g = mapOf(mapOf(d['bt'])['etf']);
    final grid = listOf(g['grid']).map(mapOf).toList();
    final keys = listOf(g['grid_keys']).map((e) => '$e').toList();
    final cur = gridRow(grid, keys, q);
    return [
      section('長線 ETF', trailing: Text('回測 ${g['universe'] ?? 0} 檔', style: const TextStyle(fontSize: 12, color: Colors.grey))),
      _pick(context, 'etf', 'ma_days', '跌破幾日均線才賣', gridOptions(grid, 'ma_days'), q, fmt: (v) => '$v 日'),
      _pick(context, 'etf', 'dip_mult', '下跌加碼倍數', gridOptions(grid, 'dip_mult'), q, fmt: (v) => '$v 倍'),
      if (cur != null)
        for (final v in const [('dca', '純定期定額'), ('dip', '＋下跌加碼'), ('ma', '＋跌破均線賣出')])
          ListTile(dense: true, title: Text(v.$2), subtitle: Text(longLine(mapOf(cur[v.$1])))),
      if (cur == null) const ListTile(dense: true, title: Text('此組合未回測')),
    ];
  }
}

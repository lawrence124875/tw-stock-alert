import 'package:material_ui/material_ui.dart';

import '../data.dart';
import '../widgets/charts.dart';
import '../widgets/common.dart';
import 'factor_page.dart';

class BacktestPage extends StatefulWidget {
  const BacktestPage({super.key});
  @override
  State<BacktestPage> createState() => _BacktestPageState();
}

class _BacktestPageState extends State<BacktestPage> {
  String? period;
  String range = '5Y';

  @override
  Widget build(BuildContext context) => StreamBuilder<Map<String, dynamic>?>(
        stream: watchDoc('backtest', 'signals'),
        builder: (_, s) {
          final d = s.data;
          return ListView(children: [
            ListTile(
              leading: const Icon(Icons.science_outlined),
              title: const Text('因子比較回測與實戰追蹤'),
              subtitle: const Text('十年回測、驗證期是否仍有效、模擬與回測落差'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const FactorPage())),
            ),
            if (d == null) const Empty('訊號回測每週六更新，尚無報表') else ..._signals(d),
            StreamBuilder<Map<String, dynamic>?>(stream: watchDoc('strategy', 'health'), builder: (_, h) => _health(h.data)),
            StreamBuilder<Map<String, dynamic>?>(stream: watchDoc('backtest', 'alloc'), builder: (_, a) => _alloc(a.data)),
          ]);
        },
      );

  List<Widget> _signals(Map<String, dynamic> d) {
    final ps = Map<String, dynamic>.from(d['periods'] ?? {});
    if (ps.isEmpty) return [const Empty('資料不足，尚無回測期間')];
    period ??= ps.keys.first;
    final p = Map<String, dynamic>.from(ps[period] ?? ps.values.first);
    final m = Map<String, dynamic>.from(p['portfolio'] ?? {});
    final s5 = Map<String, dynamic>.from(p['signals_5d'] ?? {});
    final s20 = Map<String, dynamic>.from(p['signals_20d'] ?? {});
    final tv = Map<String, dynamic>.from(d['train_valid'] ?? {});
    return [
      section('訊號回測（門檻 ${d['threshold']} 分）'),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12),
        child: Wrap(spacing: 8, children: [
          for (final k in ps.keys)
            ChoiceChip(label: Text('${ps[k]['label']}'), selected: k == period, onSelected: (_) => setState(() => period = k)),
        ]),
      ),
      const SizedBox(height: 8),
      Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
        Stat('策略總報酬', pct(m['total_return']), color: pnlColor(numOf(m['total_return']))),
        Stat('年化', pct(m['cagr'])),
        Stat('最大回撤', pct(m['max_drawdown'])),
      ]),
      const SizedBox(height: 8),
      Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
        Stat('0050 同期', pct(m['bench_return']), color: pnlColor(numOf(m['bench_return']))),
        Stat('0050 年化', pct(m['bench_cagr'])),
        Stat('0050 回撤', pct(m['bench_mdd'])),
      ]),
      const SizedBox(height: 8),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 12), child: RangeBar(value: range, onChanged: (r) => setState(() => range = r))),
      EquityChart(data: parseCurve(p['curve'], 1), range: range),
      ListTile(dense: true, title: Text('訊號 5 日後：勝率 ${s5['win_rate'] ?? '-'}%、平均 ${pct(s5['avg_ret'])}（${s5['n'] ?? 0} 次）'),
          subtitle: Text('訊號 20 日後：勝率 ${s20['win_rate'] ?? '-'}%、平均 ${pct(s20['avg_ret'])}；交易 ${m['trades']} 筆、勝率 ${m['win_rate'] ?? '-'}%')),
      section('前段找條件／後段驗證'),
      for (final k in ['train', 'valid'])
        if (tv[k] != null)
          ListTile(dense: true, title: Text('${k == 'train' ? '前段' : '後段'}（${ymdText(tv[k]['from'])} 起）'),
              trailing: Text('5日勝率 ${tv[k]['d5']['win_rate'] ?? '-'}%｜20日 ${tv[k]['d20']['win_rate'] ?? '-'}%')),
      section('分數級距歷史表現'),
      for (final b in (d['buckets'] as List?) ?? [])
        ListTile(dense: true, title: Text('${b['range']} 分（${b['d5']['n'] ?? 0} 次）'),
            trailing: Text('5日 ${b['d5']['win_rate'] ?? '-'}%／${pct(b['d5']['avg_ret'])}\n20日 ${b['d20']['win_rate'] ?? '-'}%／${pct(b['d20']['avg_ret'])}', textAlign: TextAlign.right)),
    ];
  }

  Widget _health(Map<String, dynamic>? h) {
    if (h == null) return const SizedBox.shrink();
    final r = Map<String, dynamic>.from(h['recent_5d'] ?? {}), f = Map<String, dynamic>.from(h['backtest_5d'] ?? {});
    final sug = h['suggestion'] as Map?;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      section('策略健康度（${ymdText(h['date'])}）'),
      ListTile(
        leading: Icon(h['alert'] == true ? Icons.warning_amber : Icons.verified, color: h['alert'] == true ? Colors.orange : Colors.green),
        title: Text('近 ${h['window']} 日 5 日勝率 ${r['win_rate'] ?? '-'}%（回測 ${f['win_rate'] ?? '-'}%）'),
        subtitle: h['improves'] == true && sug != null
            ? Text('建議：門檻 ${sug['threshold']}、停損 ${(numOf(sug['stop_loss'])! * 100).toStringAsFixed(0)}%、停利 ${(numOf(sug['take_profit'])! * 100).toStringAsFixed(0)}%（到 GitHub 執行 adopt-params 採用）')
            : const Text('目前參數不需調整'),
      ),
    ]);
  }

  Widget _alloc(Map<String, dynamic>? a) {
    if (a == null) return const SizedBox.shrink();
    final al = (a['alloc'] as List?) ?? [];
    final tr = (a['trend'] as List?) ?? [];
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      section('資產配置回測（${a['years']} 年）'),
      for (final r in al)
        ListTile(dense: true, title: Text('${r['mix']}・${r['rule']}'),
            trailing: Text('年化 ${pct(r['cagr'])}｜回撤 ${pct(r['max_drawdown'])}')),
      if (tr.isNotEmpty) section('指數均線趨勢法'),
      for (final r in tr)
        ListTile(dense: true, title: Text('${r['trend']?['ma'] ?? ''} 日均線'),
            trailing: Text('年化 ${pct(r['trend']?['cagr'])}｜回撤 ${pct(r['trend']?['max_drawdown'])}')),
    ]);
  }
}

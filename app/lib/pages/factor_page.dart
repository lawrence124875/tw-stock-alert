import 'package:material_ui/material_ui.dart';

import '../data.dart';
import '../widgets/common.dart';

/// 因子比較回測（十年，前 7 年找參數、後 3 年驗證）＋實戰追蹤（模擬 vs 回測預期）。
class FactorPage extends StatefulWidget {
  const FactorPage({super.key});
  @override
  State<FactorPage> createState() => _FactorPageState();
}

class _FactorPageState extends State<FactorPage> {
  String h = '20';

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('因子回測與實戰追蹤')),
        body: SafeArea(
          child: ListView(children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
              child: SegmentedButton<String>(
                segments: const [ButtonSegment(value: '20', label: Text('持有 20 日')), ButtonSegment(value: '60', label: Text('持有 60 日'))],
                selected: {h},
                onSelectionChanged: (s) => setState(() => h = s.first),
              ),
            ),
            StreamBuilder<Map<String, dynamic>?>(stream: watchDoc('backtest', 'factor'), builder: (_, s) => _bt(s.data)),
            StreamBuilder<Map<String, dynamic>?>(stream: watchDoc('factor', 'live'), builder: (_, s) => _live(s.data)),
          ]),
        ),
      );

  Widget _bt(Map<String, dynamic>? d) {
    if (d == null) return const Empty('因子回測尚未執行');
    final m = Map<String, dynamic>.from(d['meta'] ?? {});
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      section('驗證期 ${m['split']} ~ ${m['end']}'),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16),
        child: Text('扣稅費滑價後；驗證期資料鎖定。測試 ${d['tested']} 組參數（累計 ${d['total_tested']} 組，驗證結果被查看 ${d['views']} 次）',
            style: const TextStyle(fontSize: 12, color: Colors.grey)),
      ),
      for (final r in (d['rows'] as List?) ?? [])
        Builder(builder: (_) {
          final v = Map<String, dynamic>.from(r['val']?[h] ?? {});
          final t = Map<String, dynamic>.from(r['train']?[h] ?? {});
          return ListTile(
            dense: true,
            title: Text('${r['label']}　${r['verdict']}'),
            subtitle: Text('報酬 ${pct(v['ret'])}｜勝率 ${v['win'] ?? '-'}%｜最大跌幅 ${pct(v['mdd'])}\n'
                '0050 ${pct(v['b_ret'])}／跌幅 ${pct(v['b_mdd'])}｜找參數期 ${pct(t['ret'])}\n${r['desc'] ?? ''}'),
            isThreeLine: true,
            trailing: Text('超額\n${pct(v['excess'])}', textAlign: TextAlign.right, style: TextStyle(color: pnlColor(numOf(v['excess'])))),
          );
        }),
    ]);
  }

  Widget _live(Map<String, dynamic>? d) {
    if (d == null || d['start'] == null) return const Empty('實戰追蹤尚未開始（回測完成後的下一個交易日開始）');
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      section('實戰追蹤（${d['start']} 起，更新 ${ymdText(d['date'])}）'),
      for (final r in (d['rows'] as List?) ?? [])
        Builder(builder: (_) {
          final x = Map<String, dynamic>.from(r['h']?[h] ?? {});
          final closed = (x['closed'] ?? 0) as num;
          return ListTile(
            dense: true,
            title: Text('${r['label']}'),
            subtitle: Text(closed == 0
                ? '已開 ${x['open'] ?? 0} 批，尚未結算；浮動 ${pct(x['open_mtm'])}'
                : '已結算 $closed 批：實際 ${pct(x['ret'])}／預期 ${pct(x['exp_ret'])}｜勝率 ${x['win'] ?? '-'}%（預期 ${x['exp_win'] ?? '-'}%）'),
            trailing: Text(closed == 0 ? '' : '落差\n${pct(x['gap'])}',
                textAlign: TextAlign.right, style: TextStyle(color: pnlColor(numOf(x['gap'])))),
          );
        }),
    ]);
  }
}

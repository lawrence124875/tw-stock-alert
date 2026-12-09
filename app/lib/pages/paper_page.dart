import 'package:material_ui/material_ui.dart';

import '../data.dart';
import '../widgets/charts.dart';
import '../widgets/common.dart';

class PaperPage extends StatefulWidget {
  const PaperPage({super.key});
  @override
  State<PaperPage> createState() => _PaperPageState();
}

class _PaperPageState extends State<PaperPage> {
  String tab = 'auto';
  @override
  Widget build(BuildContext context) => Column(children: [
        Padding(
          padding: const EdgeInsets.all(12),
          child: SegmentedButton<String>(
            segments: const [
              ButtonSegment(value: 'auto', label: Text('自動模擬'), icon: Icon(Icons.smart_toy)),
              ButtonSegment(value: 'mine', label: Text('我的模擬'), icon: Icon(Icons.person)),
            ],
            selected: {tab},
            onSelectionChanged: (s) => setState(() => tab = s.first),
          ),
        ),
        Expanded(child: tab == 'auto' ? const _Auto() : const MinePaper()),
      ]);
}

class _Auto extends StatefulWidget {
  const _Auto();
  @override
  State<_Auto> createState() => _AutoState();
}

class _AutoState extends State<_Auto> {
  String range = '3M';
  @override
  Widget build(BuildContext context) => StreamBuilder<Map<String, dynamic>?>(
        stream: watchDoc('paper', 'auto'),
        builder: (_, s) {
          final d = s.data;
          if (d == null) return const Empty('自動模擬交易於每日盤後依名單執行，尚無資料');
          final st = Map<String, dynamic>.from(d['stats'] ?? {});
          final pos = (d['positions'] as List?) ?? [];
          final tr = ((d['trades'] as List?) ?? []).reversed.toList();
          return ListView(children: [
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
                Stat('總資產', money(numOf(d['equity']) ?? 0)),
                Stat('累計報酬', pct(st['total_return']), color: pnlColor(numOf(st['total_return']))),
                Stat('同期 0050', pct(st['bench_return']), color: pnlColor(numOf(st['bench_return']))),
              ]),
            ),
            Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
              Stat('勝率', st['win_rate'] == null ? '-' : '${st['win_rate']}%'),
              Stat('交易數', '${st['trades'] ?? 0}'),
              Stat('最大回撤', pct(st['max_drawdown'])),
            ]),
            const SizedBox(height: 8),
            Padding(padding: const EdgeInsets.symmetric(horizontal: 12), child: RangeBar(value: range, onChanged: (r) => setState(() => range = r))),
            EquityChart(data: parseCurve(d['curve'], 1), range: range),
            section('持股（${pos.length}）'),
            for (final p in pos)
              ListTile(
                dense: true,
                title: Text('${p['code']} ${p['name']}  ${p['qty']} 股'),
                subtitle: Text('買進 ${p['buy_date']} @ ${p['price']}｜${(p['signals'] as List? ?? []).take(2).join('、')}'),
                trailing: Text(pct(((numOf(p['last']) ?? 0) / (numOf(p['price']) ?? 1) - 1) * 100),
                    style: TextStyle(color: pnlColor((numOf(p['last']) ?? 0) - (numOf(p['price']) ?? 0)))),
              ),
            section('已實現交易'),
            for (final t in tr.take(50))
              ListTile(
                dense: true,
                title: Text('${t['code']} ${t['name']}  ${t['reason']}'),
                subtitle: Text('${t['buy_date']} @ ${t['price']} → ${t['sell_date']} @ ${t['sell_price']}'),
                trailing: Text('${money(numOf(t['pnl']) ?? 0)}\n${pct(t['ret_pct'])}', textAlign: TextAlign.right,
                    style: TextStyle(color: pnlColor(numOf(t['pnl'])))),
              ),
            if ((st['combos'] as List?)?.isNotEmpty ?? false) section('訊號組合成效'),
            for (final c in (st['combos'] as List?) ?? [])
              ListTile(dense: true, title: Text('${c['combo']}'), trailing: Text('${c['n']} 筆｜勝率 ${c['win_rate']}%｜平均 ${pct(c['avg_ret'])}')),
          ]);
        },
      );
}

class MinePaper extends StatefulWidget {
  const MinePaper({super.key});
  @override
  State<MinePaper> createState() => _MineState();
}

class _MineState extends State<MinePaper> {
  List<Trade> trades = [];
  Map<String, double> quotes = {};
  bool loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final t = await MyTrades.load();
    final q = <String, double>{};
    for (final x in t.where((e) => e.sellPrice == null)) {
      final p = await fetchQuote(x.code, x.market);
      if (p != null) q[x.code] = p;
    }
    if (mounted) setState(() { trades = t; quotes = q; loading = false; });
  }

  Future<void> _sell(Trade t) async {
    final px = await fetchQuote(t.code, t.market);
    if (!mounted) return;
    if (px == null) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('取不到價格，請稍後再試')));
      return;
    }
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text('模擬賣出 ${t.code} ${t.name}'),
        content: Text('以 $px 賣出 ${t.qty} 股\n扣手續費與證交稅後損益：${money(t.pnl(px))} 元'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('取消')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('賣出')),
        ],
      ),
    );
    if (ok != true) return;
    t.sellPrice = px;
    t.sellAt = DateTime.now();
    await MyTrades.save(trades);
    setState(() {});
  }

  Future<void> _delete(Trade t) async {
    trades.remove(t);
    await MyTrades.save(trades);
    setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    if (loading) return const Center(child: CircularProgressIndicator());
    if (trades.isEmpty) return const Empty('還沒有模擬交易\n到「名單」點進個股，按「模擬買進」');
    final open = trades.where((t) => t.sellPrice == null).toList();
    final closed = trades.where((t) => t.sellPrice != null).toList();
    final realized = closed.fold<double>(0, (a, t) => a + t.pnl(t.sellPrice!));
    final unreal = open.fold<double>(0, (a, t) => a + (quotes[t.code] == null ? 0 : t.pnl(quotes[t.code]!)));
    final wins = closed.where((t) => t.pnl(t.sellPrice!) > 0).length;
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(children: [
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 8),
          child: Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
            Stat('已實現損益', money(realized), color: pnlColor(realized)),
            Stat('未實現損益', money(unreal), color: pnlColor(unreal)),
            Stat('勝率', closed.isEmpty ? '-' : '${(wins / closed.length * 100).toStringAsFixed(0)}%'),
          ]),
        ),
        const Padding(padding: EdgeInsets.symmetric(horizontal: 16), child: Text('下拉可更新報價；損益已扣手續費與證交稅', style: TextStyle(fontSize: 12, color: Colors.grey))),
        section('持有中'),
        for (final t in open)
          ListTile(
            title: Text('${t.code} ${t.name}  ${t.qty} 股'),
            subtitle: Text('買 ${t.buyPrice}｜現 ${quotes[t.code] ?? '-'}'),
            trailing: Row(mainAxisSize: MainAxisSize.min, children: [
              if (quotes[t.code] != null)
                Text(money(t.pnl(quotes[t.code]!)), style: TextStyle(color: pnlColor(t.pnl(quotes[t.code]!)))),
              TextButton(onPressed: () => _sell(t), child: const Text('賣出')),
            ]),
          ),
        section('已賣出'),
        for (final t in closed.reversed)
          ListTile(
            dense: true,
            title: Text('${t.code} ${t.name}  ${t.qty} 股'),
            subtitle: Text('${t.buyPrice} → ${t.sellPrice}｜${t.signals.take(2).join('、')}'),
            trailing: Text(money(t.pnl(t.sellPrice!)), style: TextStyle(color: pnlColor(t.pnl(t.sellPrice!)))),
            onLongPress: () => _delete(t),
          ),
      ]),
    );
  }
}

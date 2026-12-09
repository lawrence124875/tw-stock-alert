// 成績單：三個虛擬帳戶績效（對比 0050 持有與 200 日均線趨勢法）、上線門檻檢查清單與進度、訊號事後追蹤、
// 真實成交紀錄對比、我的模擬。
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../data.dart';
import '../widgets/charts.dart';
import '../widgets/common.dart';
import '../widgets/help.dart';
import 'paper_page.dart';

const accounts = {'short': '短線', 'long': '長期名單', 'us_etf': '美股 ETF'};

class ReportPage extends StatefulWidget {
  const ReportPage({super.key});
  @override
  State<ReportPage> createState() => _ReportPageState();
}

class _ReportPageState extends State<ReportPage> {
  String tab = 'short';

  /// 本機紀錄（真實成交、我的模擬、設定）備份到剪貼簿；重新安裝或換手機後貼回來還原
  Future<void> _backup(BuildContext context) async {
    final msg = ScaffoldMessenger.of(context);
    final act = await showDialog<String>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('備份／還原本機紀錄'),
        content: const Text('更新 App 請直接覆蓋安裝，紀錄與設定會保留。\n'
            '若要刪除重裝或換手機：先按「備份」，把複製的文字存到記事本或傳給自己；裝好後複製那段文字，再按「還原」。\n'
            '（虛擬帳戶與本金設定存在雲端，不受影響）'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, 'import'), child: const Text('還原')),
          FilledButton(onPressed: () => Navigator.pop(c, 'export'), child: const Text('備份')),
        ],
      ),
    );
    try {
      if (act == 'export') {
        await Clipboard.setData(ClipboardData(text: await exportLocal()));
        msg.showSnackBar(const SnackBar(content: Text('已複製備份文字，請貼到記事本保存')));
      } else if (act == 'import') {
        final t = (await Clipboard.getData('text/plain'))?.text ?? '';
        final n = await importLocal(t);
        msg.showSnackBar(SnackBar(content: Text('已還原 $n 項，重新開啟 App 後生效')));
        setState(() {});
      }
    } catch (e) {
      msg.showSnackBar(SnackBar(content: Text('失敗：$e')));
    }
  }
  @override
  Widget build(BuildContext context) => Column(children: [
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
          child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            for (final e in {...accounts, 'real': '真實紀錄', 'mine': '我的模擬'}.entries)
              ChoiceChip(label: Text(e.value), selected: tab == e.key, onSelected: (_) => setState(() => tab = e.key)),
            IconButton(tooltip: '備份／還原本機紀錄', icon: const Icon(Icons.backup_outlined), onPressed: () => _backup(context)),
          ]),
        ),
        Expanded(
            child: switch (tab) {
          'real' => const RealTradesView(),
          'mine' => const MinePaper(),
          _ => AccountView(key: ValueKey(tab), account: tab),
        }),
      ]);
}

Map<String, dynamic> _m(dynamic v) => v is Map ? Map<String, dynamic>.from(v) : <String, dynamic>{};

class AccountView extends StatelessWidget {
  final String account;
  const AccountView({super.key, required this.account});

  Future<void> _editCapital(BuildContext context, num cur) async {
    final ctl = TextEditingController(text: '${cur.round()}');
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text('修改「${accounts[account]}」本金'),
        content: Column(mainAxisSize: MainAxisSize.min, children: [
          TextField(controller: ctl, keyboardType: TextInputType.number, decoration: const InputDecoration(labelText: '本金（元）')),
          const SizedBox(height: 8),
          const Text('改本金後：舊紀錄封存、以新本金重新計算，上線門檻重新計時（下一次盤後生效）。', style: TextStyle(fontSize: 12, color: Colors.grey)),
        ]),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('取消')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('儲存')),
        ],
      ),
    );
    final v = double.tryParse(ctl.text.replaceAll(',', ''));
    if (ok != true || v == null) return;
    if (v < 10000 || v > 1e9) {
      if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('本金需介於 1 萬～10 億')));
      return;
    }
    try {
      await setCapital(account, v);
      if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('已送出，下一次盤後重新計算')));
    } catch (e) {
      if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('儲存失敗：$e')));
    }
  }

  @override
  Widget build(BuildContext context) => StreamBuilder<Map<String, dynamic>?>(
        stream: watchDoc('accounts', account),
        builder: (context, s) {
          final d = s.data;
          if (d == null) return const Empty('虛擬帳戶每日盤後更新，尚無資料');
          final sm = _m(d['summary']);
          final bh = _m(sm['bench_bh']), tr = _m(sm['bench_trend']);
          final ck = _m(d['checklist']);
          final pos = (d['positions'] as List?) ?? [];
          final trades = (d['trades'] as List?) ?? [];
          return ListView(padding: const EdgeInsets.only(bottom: 24), children: [
            ListTile(
              title: Row(children: [
                Chip(label: Text('${d['stage_label']}'), visualDensity: VisualDensity.compact),
                const Help('上線門檻'),
              ]),
              subtitle: Text('起算 ${ymdText('${sm['start']}')}｜門檻計時自 ${ymdText('${d['gate_start']}')}'),
              trailing: TextButton.icon(
                onPressed: () => _editCapital(context, numOf(sm['capital']) ?? 300000),
                icon: const Icon(Icons.edit, size: 16),
                label: Text('本金 ${money(numOf(sm['capital']) ?? 0)}'),
              ),
            ),
            Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
              HelpStat('淨值', money(numOf(sm['equity']) ?? 0)),
              HelpStat('總報酬', pct(sm['total_return']), color: pnlColor(numOf(sm['total_return']))),
              HelpStat('年化報酬', pct(sm['cagr'])),
            ]),
            const SizedBox(height: 8),
            Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
              HelpStat('已實現損益', money(numOf(sm['realized']) ?? 0), color: pnlColor(numOf(sm['realized']))),
              HelpStat('未實現損益', money(numOf(sm['unrealized']) ?? 0), color: pnlColor(numOf(sm['unrealized']))),
              HelpStat('最大回撤', pct(sm['max_drawdown'])),
            ]),
            const SizedBox(height: 8),
            Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
              HelpStat('勝率', sm['trade_win_rate'] == null ? '-' : '${sm['trade_win_rate']}%'),
              HelpStat('獲利因子', '${sm['trade_profit_factor'] ?? '-'}'),
              Stat('已結算', '${sm['trade_n'] ?? 0} 筆'),
            ]),
            section('同期比較'),
            ListTile(dense: true, title: labelHelp('0050 買進持有'),
                trailing: Text('${pct(bh['total_return'])}｜年化 ${pct(bh['cagr'])}｜回撤 ${pct(bh['max_drawdown'])}')),
            ListTile(dense: true, title: labelHelp('200 日均線趨勢法'),
                trailing: Text('${pct(tr['total_return'])}｜年化 ${pct(tr['cagr'])}｜回撤 ${pct(tr['max_drawdown'])}')),
            AccountChart(data: parseAccCurve(d['curve'] as List?)),
            for (final e in ck.entries) ..._checklist(e.key, (e.value as List?) ?? []),
            if (account == 'short') const TrackView(),
            ..._groups('依階段', sm['by_stage']),
            ..._groups('依題材', sm['by_theme']),
            ..._groups('依訊號組合', sm['by_combo']),
            ..._groups('盤中／盤後', sm['by_src']),
            section('持股（${pos.length}）'),
            for (final p in pos)
              ListTile(
                dense: true,
                title: Text('${p['code']} ${p['name']}  ${p['qty']} 股'),
                subtitle: Text('${p['src']}｜${ymdText('${p['buy_date']}')} @ ${p['price']}'),
                trailing: Text(pct(((numOf(p['last']) ?? 0) / (numOf(p['price']) ?? 1) - 1) * 100),
                    style: TextStyle(color: pnlColor((numOf(p['last']) ?? 0) - (numOf(p['price']) ?? 0)))),
              ),
            section('最近交易'),
            for (final t in trades.take(40))
              ListTile(
                dense: true,
                title: Text('${t['code']} ${t['name']}  ${t['reason']}'),
                subtitle: Text('${ymdText('${t['buy_date']}')} @ ${t['price']} → ${ymdText('${t['sell_date']}')} @ ${t['sell_price']}'),
                trailing: Text('${money(numOf(t['pnl']) ?? 0)}\n${pct(t['ret_pct'])}', textAlign: TextAlign.right,
                    style: TextStyle(color: pnlColor(numOf(t['pnl'])))),
              ),
            for (final e in ((d['events'] as List?) ?? []).reversed.take(5))
              ListTile(dense: true, leading: const Icon(Icons.history, size: 18),
                  title: Text('${ymdText('${e['d']}')} ${e['why'] ?? (e['reasons'] as List?)?.join('、') ?? ''}')),
            const Padding(
              padding: EdgeInsets.all(16),
              child: Text('虛擬帳戶依通知自動進出（零股、含手續費、稅與滑價），App 不會下單。', style: TextStyle(fontSize: 12, color: Colors.grey)),
            ),
          ]);
        },
      );

  List<Widget> _checklist(String name, List items) {
    final ok = items.where((e) => e['ok'] == true).length;
    return [
      section('上線門檻 $name（$ok/${items.length}）', trailing: const Help('上線門檻')),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16),
        child: LinearProgressIndicator(value: items.isEmpty ? 0 : ok / items.length),
      ),
      for (final e in items)
        ListTile(
          dense: true,
          leading: Icon(e['ok'] == true ? Icons.check_circle : Icons.radio_button_unchecked,
              color: e['ok'] == true ? Colors.green : Colors.grey, size: 18),
          title: Text('${e['item']}'),
          trailing: Text('${e['value']}', style: const TextStyle(fontSize: 12)),
        ),
    ];
  }

  List<Widget> _groups(String title, dynamic raw) {
    final l = (raw as List?) ?? [];
    if (l.isEmpty) return [];
    return [
      section(title),
      for (final g in l.take(10))
        ListTile(dense: true, title: Text('${g['key']}'),
            trailing: Text('${g['n']} 筆｜勝率 ${g['win_rate'] ?? '-'}%｜平均 ${pct(g['avg_ret'])}｜PF ${g['profit_factor'] ?? '-'}')),
    ];
  }
}

class TrackView extends StatelessWidget {
  const TrackView({super.key});
  @override
  Widget build(BuildContext context) => StreamBuilder<Map<String, dynamic>?>(
        stream: watchDoc('report', 'latest'),
        builder: (_, s) {
          final t = _m(s.data?['track']);
          if (t.isEmpty) return const SizedBox.shrink();
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            section('訊號事後追蹤（${t['n']} 則）', trailing: const Help('訊號事後追蹤')),
            Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
              for (final h in [5, 20, 60])
                Stat('$h 日（${_m(t['d$h'])['n'] ?? 0}）', '${_m(t['d$h'])['win_rate'] ?? '-'}%｜${pct(_m(t['d$h'])['avg'])}'),
            ]),
            for (final r in ((t['recent'] as List?) ?? []).take(15))
              ListTile(
                dense: true,
                title: Text('${ymdText('${r['d']}')} ${r['code']} ${r['name'] ?? ''}（${r['src']}）'),
                trailing: Text('5日 ${pct(r['r5'])}｜20日 ${pct(r['r20'])}｜60日 ${pct(r['r60'])}', style: const TextStyle(fontSize: 12)),
              ),
          ]);
        },
      );
}

class RealTradesView extends StatefulWidget {
  const RealTradesView({super.key});
  @override
  State<RealTradesView> createState() => _RealTradesViewState();
}

class _RealTradesViewState extends State<RealTradesView> {
  List<Trade> trades = [];
  bool loading = true;

  @override
  void initState() {
    super.initState();
    RealTrades.load().then((t) {
      if (mounted) setState(() { trades = t; loading = false; });
    });
  }

  Future<void> _edit([Trade? t]) async {
    final code = TextEditingController(text: t?.code ?? ''), name = TextEditingController(text: t?.name ?? '');
    final qty = TextEditingController(text: '${t?.qty ?? ''}'), buy = TextEditingController(text: '${t?.buyPrice ?? ''}');
    final date = TextEditingController(text: (t?.buyAt ?? DateTime.now()).toIso8601String().substring(0, 10));
    final sell = TextEditingController(text: t?.sellPrice == null ? '' : '${t!.sellPrice}');
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(t == null ? '新增真實成交' : '編輯真實成交'),
        content: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            TextField(controller: code, decoration: const InputDecoration(labelText: '代號')),
            TextField(controller: name, decoration: const InputDecoration(labelText: '名稱')),
            TextField(controller: qty, keyboardType: TextInputType.number, decoration: const InputDecoration(labelText: '股數（零股可）')),
            TextField(controller: buy, keyboardType: TextInputType.number, decoration: const InputDecoration(labelText: '買進價')),
            TextField(controller: date, decoration: const InputDecoration(labelText: '買進日 YYYY-MM-DD')),
            TextField(controller: sell, keyboardType: TextInputType.number, decoration: const InputDecoration(labelText: '賣出價（未賣出留空）')),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('取消')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('儲存')),
        ],
      ),
    );
    final q = int.tryParse(qty.text), b = double.tryParse(buy.text), d = DateTime.tryParse(date.text);
    if (ok != true || q == null || b == null || d == null || code.text.isEmpty) return;
    final n = Trade(code.text.trim(), name.text.trim(), '', q, b, d, const [],
        sellPrice: double.tryParse(sell.text), sellAt: double.tryParse(sell.text) == null ? null : DateTime.now());
    setState(() {
      if (t != null) trades.remove(t);
      trades.add(n);
    });
    await RealTrades.save(trades);
  }

  @override
  Widget build(BuildContext context) {
    if (loading) return const Center(child: CircularProgressIndicator());
    final closed = trades.where((t) => t.sellPrice != null).toList();
    final pnl = closed.fold<double>(0, (a, t) => a + t.pnl(t.sellPrice!));
    final cost = closed.fold<double>(0, (a, t) => a + t.buyCost);
    final wins = closed.where((t) => t.pnl(t.sellPrice!) > 0).length;
    return Scaffold(
      floatingActionButton: FloatingActionButton.extended(onPressed: _edit, icon: const Icon(Icons.add), label: const Text('新增成交')),
      body: ListView(padding: const EdgeInsets.only(bottom: 90), children: [
        ListTile(title: labelHelp('真實成交紀錄'), subtitle: const Text('只存在這支手機；長按刪除、點一下編輯')),
        Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
          HelpStat('已實現損益', money(pnl), color: pnlColor(pnl)),
          Stat('報酬率', cost == 0 ? '-' : pct(pnl / cost * 100), color: pnlColor(pnl)),
          HelpStat('勝率', closed.isEmpty ? '-' : '${(wins / closed.length * 100).toStringAsFixed(0)}%'),
        ]),
        StreamBuilder<Map<String, dynamic>?>(
          stream: watchDoc('accounts', 'short'),
          builder: (_, s) {
            final sm = _m(s.data?['summary']);
            if (sm.isEmpty) return const SizedBox.shrink();
            return ListTile(
              dense: true,
              leading: const Icon(Icons.compare_arrows),
              title: Text('對比虛擬短線帳戶：總報酬 ${pct(sm['total_return'])}｜勝率 ${sm['trade_win_rate'] ?? '-'}%'),
            );
          },
        ),
        for (final t in trades.reversed)
          ListTile(
            title: Text('${t.code} ${t.name}  ${t.qty} 股'),
            subtitle: Text('${t.buyAt.toIso8601String().substring(0, 10)} 買 ${t.buyPrice}${t.sellPrice == null ? '（持有中）' : ' → 賣 ${t.sellPrice}'}'),
            trailing: t.sellPrice == null ? null : Text(money(t.pnl(t.sellPrice!)), style: TextStyle(color: pnlColor(t.pnl(t.sellPrice!)))),
            onTap: () => _edit(t),
            onLongPress: () async {
              setState(() => trades.remove(t));
              await RealTrades.save(trades);
            },
          ),
      ]),
    );
  }
}

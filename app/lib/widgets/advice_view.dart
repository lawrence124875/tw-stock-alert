import 'package:material_ui/material_ui.dart';

import '../advice.dart';
import '../data.dart';
import 'common.dart';
import 'help.dart';

const _red = Color(0xFFE53935), _green = Color(0xFF43A047);

/// 名單列下方的一行價位摘要
String? adviceSummary(Map<String, dynamic>? doc, String code, bool isShort) {
  if (doc == null) return null;
  if (isShort) {
    final x = listOf(doc['items']).map(mapOf).where((it) => it['code'] == code).firstOrNull;
    if (x == null) return null;
    final l = shortLevels(x, effParams(mapOf(doc['params']), 'short'));
    if (l == null) return null;
    return '進 ${px(l.entryLo)}–${px(l.entryHi)}｜損 ${px(l.stop)}｜利 ${px(l.target)}';
  }
  final s = listOf(doc['stocks']).map(mapOf).where((it) => it['code'] == code).firstOrNull;
  if (s != null) {
    final l = stockLevels(s, effParams(mapOf(mapOf(doc['params'])['stock']), 'stock'));
    return '${s['action']}｜進場 ≤ ${px(l.entryBelow)}｜減碼 ≥ ${px(l.reduceAbove)}';
  }
  final e = listOf(doc['etfs']).map(mapOf).where((it) => it['code'] == code).firstOrNull;
  if (e != null) {
    final q = effParams(mapOf(mapOf(doc['params'])['etf']), 'etf');
    final ma = numOf(mapOf(mapOf(e['raw'])['ma'])['${q['ma_days']}']);
    final below = ma != null && (numOf(e['close']) ?? 0) < ma;
    return '${below ? '跌破均線：建議賣出' : '定期定額'}｜${q['ma_days']}日線 ${px(ma)}';
  }
  return null;
}

/// 個股頁「建議價位」：短線＋長線兩套
class AdvicePanel extends StatelessWidget {
  final String code;
  const AdvicePanel({super.key, required this.code});

  @override
  Widget build(BuildContext context) => ValueListenableBuilder(
        valueListenable: advicePrefs,
        builder: (_, _, _) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          StreamBuilder<Map<String, dynamic>?>(stream: watchDoc('advice', 'short'), builder: (_, s) => _short(s.data)),
          StreamBuilder<Map<String, dynamic>?>(stream: watchDoc('advice', 'long'), builder: (_, s) => _long(s.data)),
        ]),
      );

  Widget _short(Map<String, dynamic>? d) {
    final x = listOf(d?['items']).map(mapOf).where((it) => it['code'] == code).firstOrNull;
    if (d == null || x == null) return const SizedBox.shrink();
    final q = effParams(mapOf(d['params']), 'short');
    final l = shortLevels(x, q);
    if (l == null) return const SizedBox.shrink();
    final bt = mapOf(d['bt']);
    final keys = listOf(bt['grid_keys']).map((e) => '$e');
    final row = gridRow(listOf(bt['grid']), keys, q);
    final custom = (advicePrefs.value['short'] ?? {}).isNotEmpty;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      section('短線建議價位', trailing: Text('資料日 ${ymdText(d['date'])}', style: const TextStyle(fontSize: 12, color: Colors.grey))),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16),
        child: Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
          Stat('進場區間', '${px(l.entryLo)}–${px(l.entryHi)}'),
          Stat('停損', px(l.stop), color: _green),
          Stat('停利', px(l.target), color: _red),
          Stat('風報比', l.rr == null ? '-' : l.rr!.toStringAsFixed(2)),
        ]),
      ),
      ListTile(
        dense: true,
        title: Text('隔日開盤不超過前收 ${((numOf(q['entry_gap']) ?? 0) * 100).toStringAsFixed(0)}%（${px(l.entryHi)}），'
            '或回測 ${q['ma_days']} 日均線（${px(numOf(x['ma']))}）'),
        subtitle: Text('出場：停損 ${q['stop_atr']} 倍 ATR(${q['atr_days']}) 或近 ${q['low_days']} 日低點、'
            '停利 ${q['tp_atr']} 倍 ATR 或歷史平均漲幅；持有滿 ${q['hold_days']} 日、'
            '外資連賣 ${q['exit_foreign_sell_days']} 日或評分跌破 ${q['exit_score']} 分即出場'),
      ),
      if (x['fcost'] != null)
        ListTile(
          dense: true,
          leading: const Icon(Icons.shield_outlined, size: 20),
          title: labelHelp('外資成本 ${px(numOf(x['fcost']))}（現價距成本 ${pct(x['fcost_gap'])}）', term: '外資成本'),
          subtitle: x['entry_fcost'] == null ? null : Text('依外資成本調整的進場價：≤ ${px(numOf(x['entry_fcost']))}（接近支撐再進場）'),
        ),
      if (x['size'] is Map)
        ListTile(
          dense: true,
          leading: const Icon(Icons.pie_chart_outline, size: 20),
          title: labelHelp('建議 ${(x['size'] as Map)['shares']} 股（約 ${money(numOf((x['size'] as Map)['amount']) ?? 0)} 元，'
              '停損最多虧 ${money(numOf((x['size'] as Map)['risk']) ?? 0)} 元）', term: '建議股數'),
          subtitle: (x['size'] as Map)['warn'] == null
              ? null
              : Text('⚠️ ${(x['size'] as Map)['warn']}', style: const TextStyle(color: Colors.orange)),
        ),
      ListTile(
        dense: true,
        leading: const Icon(Icons.analytics_outlined, size: 20),
        title: Text(custom
            ? '自訂參數回測：${row == null ? '此組合未回測' : statLine(mapOf(row['all']))}'
            : '${x['stats_from'] == 'code' ? '本檔' : '同分數級距 ${x['bucket']}'}回測：${statLine(mapOf(x['stats']))}'),
        subtitle: row == null ? null : Text('全部訊號：${statLine(mapOf(row['all']))}\n後段驗證：${statLine(mapOf(row['valid']))}'),
      ),
    ]);
  }

  Widget _long(Map<String, dynamic>? d) {
    if (d == null) return const SizedBox.shrink();
    final s = listOf(d['stocks']).map(mapOf).where((it) => it['code'] == code).firstOrNull;
    final e = listOf(d['etfs']).map(mapOf).where((it) => it['code'] == code).firstOrNull;
    if (s == null && e == null) return const SizedBox.shrink();
    final pr = mapOf(d['params']);
    final bt = mapOf(d['bt']);
    if (s != null) {
      final q = effParams(mapOf(pr['stock']), 'stock');
      final l = stockLevels(s, q);
      final g = mapOf(bt['stock']);
      final row = gridRow(listOf(g['grid']), listOf(g['grid_keys']).map((e) => '$e'), q);
      final dips = listOf(s['dip_prices']).map(numOf).toList();
      final bad = s['bad'] == true;
      final action = s['roe_down'] == true || s['rev_down'] == true || l.expensive ? '建議減碼' : (l.cheap ? '可分批進場' : '等待');
      return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        section('長線建議（個股）', trailing: Chip(label: Text(action))),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16),
          child: Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
            Stat('進場 ≤', px(l.entryBelow)),
            Stat('加碼', dips.map(px).join(' / '), color: bad ? Colors.grey : null),
            Stat('減碼 ≥', px(l.reduceAbove), color: _red),
          ]),
        ),
        ListTile(
          dense: true,
          title: Text('本益比 ${s['pe'] ?? '-'}（${q['years']} 年百分位 ${s['pe_pct'] ?? '-'}）、殖利率 ${s['yld'] ?? '-'}%（百分位 ${s['yld_pct'] ?? '-'}）'),
          subtitle: Text('低於 ${q['entry_pct']} 百分位分 ${q['n_batches']} 批、每 ${q['batch_gap_months']} 個月一批；'
              '自高點跌 ${listOf(q['dips']).map((d) => '${((numOf(d) ?? 0) * 100).round()}%').join('、')} 各加碼一次'
              '${bad ? '（基本面轉差，暫停加碼）' : ''}；不設停損，ROE 連兩季下滑、營收連 ${q['rev_decline_months']} 月衰退或估值 ≥ ${q['reduce_pct']} 百分位時減碼'),
        ),
        ListTile(dense: true, title: Text('ROE（近四季）${listOf(s['roe']).join(' → ')}　營收年增 ${listOf(s['rev_yoy']).join('、')}')),
        ListTile(
          dense: true,
          leading: const Icon(Icons.analytics_outlined, size: 20),
          title: Text('本檔回測：${longLine(mapOf(s['stats']))}'),
          subtitle: row == null ? null : Text('同參數 ${row['n']} 檔中位數：${longLine(row)}'),
        ),
      ]);
    }
    final q = effParams(mapOf(pr['etf']), 'etf');
    final ee = e!;
    final ma = numOf(mapOf(mapOf(ee['raw'])['ma'])['${q['ma_days']}']);
    final below = ma != null && (numOf(ee['close']) ?? 0) < ma;
    final st = mapOf(ee['stats']);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      section('長線建議（ETF）', trailing: Chip(label: Text(below ? '跌破均線：建議賣出' : '持續定期定額'))),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16),
        child: Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
          Stat('${q['ma_days']} 日線', px(ma)),
          Stat('加碼', listOf(ee['dip_prices']).map((v) => px(numOf(v))).join(' / ')),
          Stat('近一年高點', px(numOf(ee['high']))),
        ]),
      ),
      ListTile(
        dense: true,
        title: Text('每月定期定額；自高點跌 ${listOf(q['dips']).map((d) => '${((numOf(d) ?? 0) * 100).round()}%').join('、')} '
            '各加碼 ${q['dip_mult']} 倍；除非跌破 ${q['ma_days']} 日線，不建議賣出'),
      ),
      for (final v in const [('dca', '純定期定額'), ('dip', '＋下跌加碼'), ('ma', '＋跌破均線賣出')])
        ListTile(dense: true, title: Text('${v.$2}：${longLine(mapOf(st[v.$1]))}')),
    ]);
  }
}

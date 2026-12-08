import 'package:material_ui/material_ui.dart';

import '../data.dart';
import '../widgets/common.dart';

class IntradayPage extends StatelessWidget {
  const IntradayPage({super.key});
  @override
  Widget build(BuildContext context) {
    return ListView(children: [
      StreamBuilder<Map<String, dynamic>?>(
        stream: watchDoc('intraday', 'latest'),
        builder: (_, s) {
          final d = s.data;
          if (d == null) return const Empty('盤中資料於交易日 09:00–13:30 每 15 分鐘更新');
          final fut = d['fut'] as Map?;
          final us = (d['us'] as Map?) ?? {};
          final fs = (d['flow_split'] as Map?) ?? {};
          final items = (d['items'] as List?) ?? [];
          const usName = {'TSM': '台積電 ADR', 'NVDA': '輝達', '^SOX': '費半'};
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            section('大盤（更新 ${'${d['time'] ?? ''}'.replaceFirst('T', ' ')}）'),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 8),
              child: Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
                Stat('加權指數 ${numOf(d['taiex'])?.toStringAsFixed(0) ?? '-'}', pct(d['taiex_chg_pct']), color: pnlColor(numOf(d['taiex_chg_pct']))),
                Stat('台指期 ${numOf(fut?['price'])?.toStringAsFixed(0) ?? '-'}', pct(fut?['chg_pct']), color: pnlColor(numOf(fut?['chg_pct']))),
                Stat('ADR 溢價', pct(d['adr_premium_pct']), color: pnlColor(numOf(d['adr_premium_pct']))),
              ]),
            ),
            section('美股（含盤前盤後）'),
            for (final e in us.entries)
              ListTile(
                dense: true,
                title: Text(usName[e.key] ?? '${e.key}'),
                trailing: Text(e.value == null ? '-' : '${numOf(e.value['price'])?.toStringAsFixed(2)}  ${pct(e.value['chg_pct'])}',
                    style: TextStyle(color: pnlColor(numOf(e.value?['chg_pct'])))),
              ),
            section('資金分流觀察'),
            ListTile(
              dense: true,
              title: Text('名單台股量能：平常的 ${fs['tw_pace'] ?? '-'} 倍'),
              subtitle: Text('台積電 ADR 今日成交量：${fs['adr_volume'] == null ? '-' : money(numOf(fs['adr_volume'])!)} 股'),
            ),
            section('名單盤中確認'),
            for (final it in items)
              ListTile(
                title: Text('${it['code']} ${it['name']}'),
                subtitle: Text((it['confirm'] as List? ?? []).isEmpty ? '尚無確認訊號' : (it['confirm'] as List).join('、')),
                trailing: Text('${it['price'] ?? '-'}\n${pct(it['chg_pct'])}', textAlign: TextAlign.right,
                    style: TextStyle(color: pnlColor(numOf(it['chg_pct'])))),
              ),
          ]);
        },
      ),
      StreamBuilder<Map<String, dynamic>?>(
        stream: watchDoc('meta', 'events'),
        builder: (_, s) {
          final d = s.data;
          if (d == null) return const SizedBox.shrink();
          final ex = (d['exright'] as List?) ?? [];
          final fomc = (d['fomc_next'] as List?) ?? [];
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            section('事件日曆（兩週內）'),
            if (fomc.isNotEmpty) ListTile(dense: true, leading: const Icon(Icons.account_balance), title: Text('FOMC 利率決議：${fomc.join('、')}')),
            for (final e in ex.take(30))
              ListTile(dense: true, leading: const Icon(Icons.event), title: Text('${e['date']}  ${e['code']} ${e['name']}'), trailing: Text('除${e['type'] ?? ''}')),
          ]);
        },
      ),
    ]);
  }
}

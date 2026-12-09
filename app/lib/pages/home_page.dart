// 「今日」首頁：一打開就看到大盤、今日名單前幾名、最新通知。
import 'package:material_ui/material_ui.dart';

import '../data.dart';
import '../widgets/common.dart';
import '../widgets/help.dart';
import 'intraday_page.dart';
import 'stock_page.dart';

class HomePage extends StatelessWidget {
  /// 切換到底部其他分頁（1 名單、2 探索、3 成績單、5 通知）
  final ValueChanged<int> go;
  const HomePage({super.key, required this.go});

  @override
  Widget build(BuildContext context) {
    if (!firebaseReady) return const Empty('尚未連線資料庫');
    return ListView(padding: const EdgeInsets.only(bottom: 16), children: [
      _status(),
      _light(context),
      _market(context),
      _topList(context),
      _latestNotify(context),
      const Padding(
        padding: EdgeInsets.fromLTRB(16, 12, 16, 0),
        child: Text('僅供研究參考，非投資建議。App 不會下單。', style: TextStyle(fontSize: 12, color: Colors.grey)),
      ),
    ]);
  }

  Widget _card(BuildContext context, {required String title, String? action, VoidCallback? onAction, required Widget child}) =>
      Card(
        margin: const EdgeInsets.fromLTRB(12, 8, 12, 4),
        clipBehavior: Clip.antiAlias,
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 4, 0),
            child: Row(children: [
              Text(title, style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.bold)),
              const Spacer(),
              if (action != null) TextButton(onPressed: onAction, child: Text(action)),
            ]),
          ),
          child,
        ]),
      );

  // 資料狀態列：今日資料是否正常
  Widget _status() => StreamBuilder<Map<String, dynamic>?>(
        stream: watchDoc('meta', 'latest'),
        builder: (context, s) {
          final d = s.data;
          if (d == null) return const SizedBox.shrink();
          final ok = d['data_ok'] != false;
          final cs = Theme.of(context).colorScheme;
          return Container(
            margin: const EdgeInsets.fromLTRB(12, 12, 12, 0),
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            decoration: BoxDecoration(
                color: ok ? cs.secondaryContainer : cs.errorContainer, borderRadius: BorderRadius.circular(12)),
            child: Row(children: [
              Icon(ok ? Icons.check_circle : Icons.error, size: 18,
                  color: ok ? cs.onSecondaryContainer : cs.onErrorContainer),
              const SizedBox(width: 8),
              Expanded(
                  child: Text(ok ? '資料日 ${ymdText(d['date'])}，資料正常' : '資料日 ${ymdText(d['date'])} 資料異常，今日不發建議',
                      style: TextStyle(color: ok ? cs.onSecondaryContainer : cs.onErrorContainer))),
            ]),
          );
        },
      );

  // B1 大盤風險燈號（紅黃綠）
  Widget _light(BuildContext context) => StreamBuilder<Map<String, dynamic>?>(
        stream: watchDoc('lists', 'short'),
        builder: (context, s) {
          final lt = (s.data?['market'] as Map?)?['light'] as Map?;
          if (lt == null) return const SizedBox.shrink();
          final c = switch ('${lt['color']}') { 'green' => Colors.green, 'red' => Colors.red, _ => Colors.amber };
          final parts = ((lt['parts'] as Map?) ?? {}).values.map((e) => '${(e as Map)['text']}').toList();
          return _card(context,
              title: '大盤風險燈號',
              child: ListTile(
                leading: Icon(Icons.circle, color: c, size: 36),
                title: Row(children: [Text('${lt['label']}', style: TextStyle(fontWeight: FontWeight.bold, color: c)), const Help('大盤燈號')]),
                subtitle: Text([...parts, if (lt['valid'] != true) '（回測未達標，僅供參考，不影響分數）'].join('\n')),
              ));
        },
      );

  Widget _market(BuildContext context) => StreamBuilder<Map<String, dynamic>?>(
        stream: watchDoc('intraday', 'latest'),
        builder: (context, s) {
          final d = s.data;
          final fut = d?['fut'] as Map?;
          final tsm = (d?['us'] as Map?)?['TSM'] as Map?;
          return _card(context,
              title: '大盤',
              action: '盤中',
              onAction: () => Navigator.push(context, MaterialPageRoute(
                  builder: (_) => Scaffold(appBar: AppBar(title: const Text('盤中監控')), body: const IntradayPage()))),
              child: d == null
                  ? const Padding(padding: EdgeInsets.all(16), child: Text('交易日 09:00 後更新', style: TextStyle(color: Colors.grey)))
                  : Padding(
                      padding: const EdgeInsets.fromLTRB(8, 8, 8, 4),
                      child: Column(children: [
                        Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: [
                          Stat('加權 ${numOf(d['taiex'])?.toStringAsFixed(0) ?? '-'}', pct(d['taiex_chg_pct']),
                              color: pnlColor(numOf(d['taiex_chg_pct']))),
                          Stat('台指期 ${numOf(fut?['price'])?.toStringAsFixed(0) ?? '-'}', pct(fut?['chg_pct']),
                              color: pnlColor(numOf(fut?['chg_pct']))),
                          Stat('台積電 ADR', pct(tsm?['chg_pct']), color: pnlColor(numOf(tsm?['chg_pct']))),
                        ]),
                        Padding(
                          padding: const EdgeInsets.only(top: 6, bottom: 8),
                          child: Text('更新 ${'${d['time'] ?? ''}'.replaceFirst('T', ' ')}',
                              style: const TextStyle(fontSize: 12, color: Colors.grey)),
                        ),
                      ]),
                    ));
        },
      );

  Widget _topList(BuildContext context) => StreamBuilder<Map<String, dynamic>?>(
        stream: watchDoc('lists', 'short'),
        builder: (context, s) {
          final d = s.data;
          final items = [...(d?['stocks'] as List? ?? []), ...(d?['etfs'] as List? ?? [])]
              .map((e) => Map<String, dynamic>.from(e))
              .toList()
            ..sort((a, b) => (numOf(b['score']) ?? 0).compareTo(numOf(a['score']) ?? 0));
          return _card(context,
              title: '今日短線名單',
              action: '全部',
              onAction: () => go(1),
              child: d == null || d['data_ok'] == false || items.isEmpty
                  ? const Padding(padding: EdgeInsets.all(16), child: Text('今日沒有符合條件的標的', style: TextStyle(color: Colors.grey)))
                  : Column(children: [
                      if (d['sp500_chg'] != null)
                        Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 16),
                          child: Text('前晚標普 500 ${pct(d['sp500_chg'])}',
                              style: TextStyle(fontSize: 12, color: pnlColor(numOf(d['sp500_chg'])))),
                        ),
                      for (final x in items.take(5))
                        ListTile(
                          leading: ScoreBadge(numOf(x['score']) ?? 0),
                          title: Text('${x['code']}  ${x['name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                          subtitle: Text(((x['details'] as List?) ?? []).take(1).join(), maxLines: 1, overflow: TextOverflow.ellipsis),
                          trailing: x['close'] == null ? const Icon(Icons.chevron_right) : Text('${x['close']}'),
                          onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => StockPage(item: x))),
                        ),
                    ]));
        },
      );

  Widget _latestNotify(BuildContext context) => StreamBuilder<List<Map<String, dynamic>>>(
        stream: notifications(),
        builder: (context, s) {
          final l = s.data ?? [];
          return _card(context,
              title: '最新通知',
              action: '全部',
              onAction: () => go(5),
              child: l.isEmpty
                  ? const Padding(padding: EdgeInsets.all(16), child: Text('還沒有通知', style: TextStyle(color: Colors.grey)))
                  : Column(children: [
                      for (final n in l.take(3))
                        ListTile(
                          dense: true,
                          title: Text('${n['title']}', maxLines: 1, overflow: TextOverflow.ellipsis),
                          subtitle: Text('${n['kind_label'] ?? ''}・${'${n['ts'] ?? ''}'.replaceFirst('T', ' ').split('+').first}'),
                          onTap: () => go(5),
                        ),
                    ]));
        },
      );
}

// 探索：全市場（約 1,800 檔）搜尋代號或名稱，即時看分數、理由與建議價；題材熱度、產業排行、美股 ETF。
import 'package:material_ui/material_ui.dart';

import '../data.dart';
import '../widgets/common.dart';
import '../widgets/help.dart';
import 'stock_page.dart';

String _docId(String s) => (s.isEmpty ? '其他' : s).replaceAll(RegExp(r'[/\s.]'), '_');

class ExplorePage extends StatefulWidget {
  const ExplorePage({super.key});
  @override
  State<ExplorePage> createState() => _ExplorePageState();
}

class _ExplorePageState extends State<ExplorePage> {
  String tab = 'search';
  @override
  Widget build(BuildContext context) => Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
          child: SegmentedButton<String>(
            segments: const [
              ButtonSegment(value: 'search', label: Text('搜尋')),
              ButtonSegment(value: 'themes', label: Text('題材')),
              ButtonSegment(value: 'sectors', label: Text('產業')),
              ButtonSegment(value: 'us', label: Text('美股ETF')),
            ],
            selected: {tab},
            showSelectedIcon: false,
            onSelectionChanged: (s) => setState(() => tab = s.first),
          ),
        ),
        Expanded(
            child: switch (tab) {
          'themes' => const ThemesView(),
          'sectors' => const _Sectors(),
          'us' => const _UsEtf(),
          _ => const _Search(),
        }),
      ]);
}

Future<void> openStock(BuildContext context, String code, String industry) async {
  final snap = await doc('market', _docId(industry)).get();
  final items = (snap.data()?['items'] as List?) ?? [];
  final hit = items.cast<Map>().where((e) => e['code'] == code).toList();
  if (!context.mounted) return;
  if (hit.isEmpty) {
    ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('找不到這檔的評分資料')));
    return;
  }
  final x = {...Map<String, dynamic>.from(hit.first), 'industry': industry};
  Navigator.push(context, MaterialPageRoute(builder: (_) => StockPage(item: x)));
}

class _Search extends StatefulWidget {
  const _Search();
  @override
  State<_Search> createState() => _SearchState();
}

class _SearchState extends State<_Search> {
  late final Future<Map<String, dynamic>?> index = firebaseReady
      ? doc('market', '_index').get().then((s) => s.data())
      : Future.value(null);
  String q = '';

  @override
  Widget build(BuildContext context) => FutureBuilder<Map<String, dynamic>?>(
        future: index,
        builder: (_, s) {
          if (s.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
          final d = s.data;
          if (d == null) return const Empty('全市場評分每日盤後更新，尚無資料');
          final rows = ((d['rows'] as List?) ?? []).map((e) => '$e'.split(',')).where((r) => r.length >= 4).toList();
          final hits = q.isEmpty
              ? rows.take(30).toList()
              : rows.where((r) => r[0].startsWith(q) || r[1].contains(q)).take(50).toList();
          return Column(children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
              child: TextField(
                decoration: InputDecoration(
                  prefixIcon: const Icon(Icons.search),
                  hintText: '輸入代號或名稱（共 ${rows.length} 檔，${ymdText('${d['date']}')}）',
                  border: const OutlineInputBorder(),
                  isDense: true,
                ),
                onChanged: (v) => setState(() => q = v.trim()),
              ),
            ),
            if (q.isEmpty) const Padding(padding: EdgeInsets.all(4), child: Text('全市場分數前 30 名', style: TextStyle(color: Colors.grey))),
            Expanded(
              child: ListView(children: [
                for (final r in hits)
                  ListTile(
                    leading: ScoreBadge(double.tryParse(r[3]) ?? 0),
                    title: Text('${r[0]}  ${r[1]}'),
                    subtitle: Text(r[2]),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => openStock(context, r[0], r[2]),
                  ),
              ]),
            ),
          ]);
        },
      );
}

class ThemesView extends StatefulWidget {
  const ThemesView({super.key});
  @override
  State<ThemesView> createState() => _ThemesViewState();
}

class _ThemesViewState extends State<ThemesView> {
  int top = 10;
  @override
  Widget build(BuildContext context) => StreamBuilder<Map<String, dynamic>?>(
        stream: watchDoc('lists', 'themes'),
        builder: (context, s) {
          final th = (s.data?['themes'] as List?) ?? [];
          if (th.isEmpty) return const Empty('題材排行每日盤後更新，尚無資料');
          return ListView(children: [
            ListTile(
              title: labelHelp('題材熱度（近 5 日外資＋投信，億）', term: '題材熱度'),
              trailing: SegmentedButton<int>(
                segments: const [ButtonSegment(value: 10, label: Text('前10')), ButtonSegment(value: 20, label: Text('前20'))],
                selected: {top},
                showSelectedIcon: false,
                onSelectionChanged: (v) => setState(() => top = v.first),
              ),
            ),
            for (final t in th)
              ExpansionTile(
                title: Text('${t['theme']}${t['early'] == true ? '（早期題材）' : ''}'),
                subtitle: Text('買超 ${numOf(t['flow5'])?.toStringAsFixed(1) ?? '-'} 億｜'
                    '${(numOf(t['accel']) ?? 0) > 0 ? '加速流入' : '流入減緩'}｜相對大盤 ${pct(t['rel_strength'])}'),
                children: [
                  for (final m in ((t['members'] as List?) ?? []).take(top))
                    ListTile(
                      dense: true,
                      leading: ScoreBadge(numOf(m['score']) ?? 0),
                      title: Text('${m['code']} ${m['name']}（${m['role']}）'),
                      trailing: Text('5日 ${numOf(m['flow5'])?.toStringAsFixed(1) ?? '-'} 億\n20日 ${pct(m['ret20'])}', textAlign: TextAlign.right),
                    ),
                ],
              ),
            const Padding(
              padding: EdgeInsets.all(16),
              child: Text('成員已套用流動性門檻；題材清單每季依公開資訊觀測站業務關鍵字建議新成員，確認後才加入。',
                  style: TextStyle(fontSize: 12, color: Colors.grey)),
            ),
          ]);
        },
      );
}

class _Sectors extends StatelessWidget {
  const _Sectors();
  @override
  Widget build(BuildContext context) => StreamBuilder<Map<String, dynamic>?>(
        stream: watchDoc('lists', 'short'),
        builder: (_, s) {
          final sec = (s.data?['sectors'] as List?) ?? [];
          if (sec.isEmpty) return const Empty('產業排行每日盤後更新');
          return ListView(children: [
            section('外資產業流向（證交所官方產業，億）'),
            for (final x in sec)
              ListTile(dense: true, title: Text('${x['industry']}'),
                  trailing: Text('今日 ${numOf(x['net_1d'])?.toStringAsFixed(1)}｜5日 ${numOf(x['net_5d'])?.toStringAsFixed(1)}',
                      style: TextStyle(color: pnlColor(numOf(x['net_5d']))))),
          ]);
        },
      );
}

class _UsEtf extends StatelessWidget {
  const _UsEtf();
  @override
  Widget build(BuildContext context) => StreamBuilder<Map<String, dynamic>?>(
        stream: watchDoc('lists', 'us_etf'),
        builder: (context, s) {
          final items = (s.data?['items'] as List?) ?? [];
          if (items.isEmpty) return const Empty('美股 ETF 評分每日盤後更新');
          return ListView(children: [
            ListTile(
              title: const Text('美股 ETF（獨立評分，不與台股 ETF 混排）'),
              subtitle: Wrap(children: const [Text('指標：'), Help('受益權單位數'), Help('折溢價')]),
            ),
            for (final x in items)
              ListTile(
                leading: ScoreBadge(numOf(x['score']) ?? 0),
                title: Text('${x['code']} ${x['name']}'),
                subtitle: Text([...((x['details'] as List?) ?? []), if (x['warn'] != null) '⚠️ ${x['warn']}'].join('\n')),
                isThreeLine: true,
                onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => StockPage(item: Map<String, dynamic>.from(x)))),
              ),
          ]);
        },
      );
}

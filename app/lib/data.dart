// 資料層：Firestore（twsa_ 前綴，只讀）＋證交所 MIS 即時報價＋Yahoo K 線＋本機模擬交易紀錄。
import 'dart:convert';

import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

const _env = {
  'project': String.fromEnvironment('FB_PROJECT_ID'),
  'sender': String.fromEnvironment('FB_SENDER_ID'),
  'bucket': String.fromEnvironment('FB_BUCKET'),
  'aId': String.fromEnvironment('FB_ANDROID_APP_ID'),
  'aKey': String.fromEnvironment('FB_ANDROID_API_KEY'),
  'iId': String.fromEnvironment('FB_IOS_APP_ID'),
  'iKey': String.fromEnvironment('FB_IOS_API_KEY'),
  'iBundle': String.fromEnvironment('FB_IOS_BUNDLE'),
};

bool firebaseReady = false;

Future<void> initFirebase(bool isIOS) async {
  if (_env['project']!.isEmpty) return;
  await Firebase.initializeApp(
    options: FirebaseOptions(
      apiKey: isIOS ? _env['iKey']! : _env['aKey']!,
      appId: isIOS ? _env['iId']! : _env['aId']!,
      messagingSenderId: _env['sender']!,
      projectId: _env['project']!,
      storageBucket: _env['bucket'],
      iosBundleId: isIOS ? _env['iBundle'] : null,
    ),
  );
  firebaseReady = true;
}

DocumentReference<Map<String, dynamic>> doc(String col, String id) =>
    FirebaseFirestore.instance.collection('twsa_$col').doc(id);

Stream<Map<String, dynamic>?> watchDoc(String col, String id) {
  if (!firebaseReady) return Stream.value(null);
  return doc(col, id).snapshots().map((s) => s.data());
}

Stream<List<Map<String, dynamic>>> notifications() {
  if (!firebaseReady) return Stream.value([]);
  return FirebaseFirestore.instance
      .collection('twsa_notifications')
      .orderBy('ts', descending: true)
      .limit(100)
      .snapshots()
      .map((q) => q.docs.map((d) => d.data()).toList());
}

double? numOf(dynamic v) => v is num ? v.toDouble() : double.tryParse('${v ?? ''}');

// ---------- K 線（Yahoo，含還原前原始價） ----------
class Candle {
  final DateTime t;
  final double o, h, l, c;
  final double v;
  Candle(this.t, this.o, this.h, this.l, this.c, this.v);
}

Future<List<Candle>> fetchCandles(String code, String market) async {
  final sym = '$code.${market == '上櫃' ? 'TWO' : 'TW'}';
  final r = await http.get(Uri.parse(
      'https://query1.finance.yahoo.com/v8/finance/chart/$sym?range=5y&interval=1d'),
      headers: {'User-Agent': 'Mozilla/5.0'});
  final res = (jsonDecode(r.body)['chart']['result'] as List?)?.first;
  if (res == null) return [];
  final ts = (res['timestamp'] as List).cast<num>();
  final q = res['indicators']['quote'][0];
  final out = <Candle>[];
  for (var i = 0; i < ts.length; i++) {
    final o = numOf(q['open'][i]), h = numOf(q['high'][i]), l = numOf(q['low'][i]), c = numOf(q['close'][i]);
    if (o == null || h == null || l == null || c == null) continue;
    out.add(Candle(DateTime.fromMillisecondsSinceEpoch(ts[i].toInt() * 1000), o, h, l, c, numOf(q['volume'][i]) ?? 0));
  }
  return out;
}

// ---------- 證交所即時報價（約 5 秒更新） ----------
Future<double?> fetchQuote(String code, String market) async {
  try {
    final ex = '${market == '上櫃' ? 'otc' : 'tse'}_$code.tw';
    final r = await http.get(Uri.parse(
        'https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch=$ex&json=1&delay=0'));
    final m = (jsonDecode(r.body)['msgArray'] as List).first;
    return numOf(m['z']) ?? numOf('${m['b']}'.split('_').first) ?? numOf(m['y']);
  } catch (_) {
    return null;
  }
}

// ---------- 成本（手續費 0.1425%，證交稅 股票 0.3%／ETF 0.1%） ----------
const feeRate = 0.001425;
double taxRate(String code) => code.startsWith('00') ? 0.001 : 0.003;

class Trade {
  String code, name, market;
  int qty;
  double buyPrice;
  DateTime buyAt;
  double? sellPrice;
  DateTime? sellAt;
  List<String> signals;
  Trade(this.code, this.name, this.market, this.qty, this.buyPrice, this.buyAt, this.signals,
      {this.sellPrice, this.sellAt});

  double get buyCost => buyPrice * qty * (1 + feeRate);
  double proceeds(double px) => px * qty * (1 - feeRate - taxRate(code));
  double pnl(double px) => proceeds(px) - buyCost;

  Map<String, dynamic> toJson() => {
        'code': code, 'name': name, 'market': market, 'qty': qty, 'buyPrice': buyPrice,
        'buyAt': buyAt.toIso8601String(), 'sellPrice': sellPrice, 'sellAt': sellAt?.toIso8601String(),
        'signals': signals,
      };
  static Trade fromJson(Map<String, dynamic> j) => Trade(
        j['code'], j['name'], j['market'] ?? '', j['qty'], numOf(j['buyPrice'])!, DateTime.parse(j['buyAt']),
        (j['signals'] as List? ?? []).cast<String>(),
        sellPrice: numOf(j['sellPrice']), sellAt: j['sellAt'] == null ? null : DateTime.parse(j['sellAt']));
}

class MyTrades {
  static const _k = 'my_trades';
  static Future<List<Trade>> load() async {
    final p = await SharedPreferences.getInstance();
    final s = p.getString(_k);
    if (s == null) return [];
    return (jsonDecode(s) as List).map((e) => Trade.fromJson(e)).toList();
  }

  static Future<void> save(List<Trade> t) async {
    final p = await SharedPreferences.getInstance();
    await p.setString(_k, jsonEncode(t.map((e) => e.toJson()).toList()));
  }

  static Future<void> add(Trade t) async => save([...await load(), t]);
}

/// 真實成交紀錄（手動輸入，只存手機），與虛擬帳戶對比
class RealTrades {
  static const _k = 'real_trades';
  static Future<List<Trade>> load() async {
    final p = await SharedPreferences.getInstance();
    final s = p.getString(_k);
    if (s == null) return [];
    return (jsonDecode(s) as List).map((e) => Trade.fromJson(e)).toList();
  }

  static Future<void> save(List<Trade> t) async {
    final p = await SharedPreferences.getInstance();
    await p.setString(_k, jsonEncode(t.map((e) => e.toJson()).toList()));
  }
}

/// App 設定頁改虛擬帳戶本金（Firestore 規則只允許這份文件、三個數字欄位）
Future<void> setCapital(String account, double v) async {
  if (!firebaseReady) return;
  await doc('settings', 'accounts').set({account: v, 'updated': DateTime.now().toIso8601String()}, SetOptions(merge: true));
}

// ---------- 本機紀錄備份／還原（真實紀錄、我的模擬、建議價位設定、名單顯示數等） ----------
Future<String> exportLocal() async {
  final p = await SharedPreferences.getInstance();
  final m = <String, dynamic>{for (final k in p.getKeys()) k: p.get(k)};
  return jsonEncode({'app': 'twsa', 'v': 1, 'at': DateTime.now().toIso8601String(), 'data': m});
}

/// 回傳還原的項目數；格式不對丟出 FormatException
Future<int> importLocal(String text) async {
  final j = jsonDecode(text.trim());
  if (j is! Map || j['app'] != 'twsa' || j['data'] is! Map) throw const FormatException('不是外資雷達的備份');
  final p = await SharedPreferences.getInstance();
  var n = 0;
  for (final e in (j['data'] as Map).entries) {
    final k = '${e.key}', v = e.value;
    if (v is String) {
      await p.setString(k, v);
    } else if (v is bool) {
      await p.setBool(k, v);
    } else if (v is int) {
      await p.setInt(k, v);
    } else if (v is double) {
      await p.setDouble(k, v);
    } else if (v is List) {
      await p.setStringList(k, v.map((e) => '$e').toList());
    } else {
      continue;
    }
    n++;
  }
  return n;
}

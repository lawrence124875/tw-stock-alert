// 建議價位：讀 Firestore twsa_advice/{short,long}，依設定頁自訂參數在手機上重算價位，並查對應的回測結果。
import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'data.dart';

/// 使用者自訂參數（只存手機本機）：{'short': {...}, 'stock': {...}, 'etf': {...}}；未設定的沿用伺服器預設
final advicePrefs = ValueNotifier<Map<String, Map<String, dynamic>>>({});

Future<void> loadAdvicePrefs() async {
  final p = await SharedPreferences.getInstance();
  final s = p.getString('advice_prefs');
  if (s == null) return;
  try {
    final m = jsonDecode(s) as Map<String, dynamic>;
    advicePrefs.value = {for (final e in m.entries) e.key: Map<String, dynamic>.from(e.value as Map)};
  } catch (_) {}
}

Future<void> setAdvicePref(String group, String key, dynamic v) async {
  final m = {for (final e in advicePrefs.value.entries) e.key: Map<String, dynamic>.from(e.value)};
  final g = m.putIfAbsent(group, () => {});
  if (v == null) {
    g.remove(key);
  } else {
    g[key] = v;
  }
  advicePrefs.value = m;
  final p = await SharedPreferences.getInstance();
  await p.setString('advice_prefs', jsonEncode(m));
}

Future<void> resetAdvicePrefs() async {
  advicePrefs.value = {};
  final p = await SharedPreferences.getInstance();
  await p.remove('advice_prefs');
}

Map<String, dynamic> mapOf(dynamic v) => v is Map ? Map<String, dynamic>.from(v) : <String, dynamic>{};
List listOf(dynamic v) => v is List ? v : const [];

/// 伺服器參數＋本機覆寫
Map<String, dynamic> effParams(Map<String, dynamic>? server, String group) =>
    {...?server, ...?advicePrefs.value[group]};

bool sameVal(dynamic a, dynamic b) {
  final x = numOf(a), y = numOf(b);
  if (x != null && y != null) return (x - y).abs() < 1e-9;
  return '$a' == '$b';
}

/// 回測表中與目前參數相符的那一列
Map<String, dynamic>? gridRow(List grid, Iterable<String> keys, Map<String, dynamic> q) {
  for (final r in grid) {
    final m = mapOf(r);
    if (keys.every((k) => !m.containsKey(k) || sameVal(m[k], q[k]))) return m;
  }
  return null;
}

/// 回測表某欄的所有選項（排序）
List<dynamic> gridOptions(List grid, String key) {
  final out = <dynamic>[];
  for (final r in grid) {
    final v = mapOf(r)[key];
    if (v != null && !out.any((e) => sameVal(e, v))) out.add(v);
  }
  out.sort((a, b) => (numOf(a) ?? 0).compareTo(numOf(b) ?? 0));
  return out;
}

class ShortLevels {
  final double close, entryLo, entryHi, stop, target;
  final double? rr;
  ShortLevels(this.close, this.entryLo, this.entryHi, this.stop, this.target, this.rr);
}

/// 依參數重算短線停損／停利（與後端 advice/short.py levels() 相同規則）
ShortLevels? shortLevels(Map<String, dynamic> x, Map<String, dynamic> q) {
  final close = numOf(x['close']);
  final raw = mapOf(x['raw']);
  final atr = numOf(mapOf(raw['atr'])['${q['atr_days']}']);
  if (close == null || atr == null) return null;
  final low = numOf(mapOf(raw['low'])['${q['low_days']}']) ?? close;
  final gain = numOf(raw['hist_gain']);
  final sAtr = close - (numOf(q['stop_atr']) ?? 0) * atr;
  final sLow = low < close ? low : sAtr;
  final stop = switch ('${q['stop_mode']}') {
    'wider' => sAtr < sLow ? sAtr : sLow,
    'atr' => sAtr,
    'low' => sLow,
    _ => sAtr > sLow ? sAtr : sLow,
  };
  final tAtr = close + (numOf(q['tp_atr']) ?? 0) * atr;
  final tHist = gain != null && gain > 0 ? close * (1 + gain / 100) : tAtr;
  final target = switch ('${q['tp_mode']}') {
    'max' => tAtr > tHist ? tAtr : tHist,
    'atr' => tAtr,
    'hist' => tHist,
    _ => tAtr < tHist ? tAtr : tHist,
  };
  final ma = numOf(x['ma']);
  final gap = numOf(q['entry_gap']) ?? 0;
  return ShortLevels(close, ma != null && ma < close ? ma : close, close * (1 + gap), stop, target,
      close > stop ? (target - close) / (close - stop) : null);
}

class StockLevels {
  final double? entryBelow, reduceAbove;
  final bool cheap, expensive;
  StockLevels(this.entryBelow, this.reduceAbove, this.cheap, this.expensive);
}

/// 依參數重算長線個股進場價（估值低於百分位）與減碼價（高於百分位）
StockLevels stockLevels(Map<String, dynamic> x, Map<String, dynamic> q) {
  final raw = mapOf(x['raw']);
  final eps = numOf(raw['eps_ttm']), dps = numOf(raw['dps']);
  final close = numOf(x['close']) ?? 0;
  final pq = listOf(mapOf(raw['pe_q'])['${q['years']}']);
  final yq = listOf(mapOf(raw['yld_q'])['${q['years']}']);
  final ep = (numOf(q['entry_pct']) ?? 50).round(), rp = (numOf(q['reduce_pct']) ?? 90).round();
  double? at(List l, int p) => l.length == 21 ? numOf(l[(p / 5).round().clamp(0, 20)]) : null;
  double? entry = eps != null && pq.isNotEmpty && at(pq, ep) != null ? eps * at(pq, ep)! : null;
  final metric = '${q['metric']}';
  if (metric != 'pe' && dps != null && yq.isNotEmpty && (at(yq, 100 - ep) ?? 0) > 0) {
    final y = dps / (at(yq, 100 - ep)! / 100);
    entry = entry == null || metric == 'yield' ? y : (metric == 'either' ? (y > entry ? y : entry) : entry);
  }
  final reduce = eps != null && pq.isNotEmpty && at(pq, rp) != null ? eps * at(pq, rp)! : null;
  return StockLevels(entry, reduce, entry != null && close <= entry, reduce != null && close >= reduce);
}

String px(double? v) => v == null ? '-' : (v >= 100 ? v.toStringAsFixed(1) : v.toStringAsFixed(2));

String statLine(Map<String, dynamic>? s) {
  if (s == null || (numOf(s['n']) ?? 0) == 0) return '回測樣本不足';
  return '勝率 ${s['win_rate'] ?? '-'}%・平均 ${s['avg_ret'] ?? '-'}%・風報比 ${s['rr'] ?? '-'}（${s['n']} 筆）';
}

String longLine(Map<String, dynamic>? s) {
  if (s == null || s.isEmpty) return '回測資料不足';
  final x = s['xirr'] ?? s['xirr_median'];
  final dd = s['mdd'] ?? s['mdd_median'];
  return '勝率 ${s['win_rate'] ?? '-'}%・年化 ${x ?? '-'}%・最大跌幅 ${dd ?? '-'}%';
}

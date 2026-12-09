import 'package:material_ui/material_ui.dart';

import '../data.dart';

String pct(dynamic v, {int digits = 2, bool sign = true}) {
  final d = numOf(v);
  if (d == null) return '-';
  return '${sign && d > 0 ? '+' : ''}${d.toStringAsFixed(digits)}%';
}

String money(num v) {
  final s = v.round().abs().toString().replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (m) => ',');
  return v < 0 ? '-$s' : s;
}

/// 0 或無資料回傳 null，沿用主題文字色（深色模式才看得清楚）
Color? pnlColor(num? v) => v == null || v == 0 ? null : (v > 0 ? const Color(0xFFE53935) : const Color(0xFF43A047));

class ScoreBadge extends StatelessWidget {
  final double score;
  const ScoreBadge(this.score, {super.key});
  @override
  Widget build(BuildContext context) {
    final c = score >= 80 ? Colors.red.shade600 : score >= 70 ? Colors.orange.shade700 : Colors.blueGrey;
    return Container(
      width: 48,
      padding: const EdgeInsets.symmetric(vertical: 6),
      decoration: BoxDecoration(color: c, borderRadius: BorderRadius.circular(8)),
      child: Text(score.toStringAsFixed(0), textAlign: TextAlign.center,
          style: const TextStyle(color: Colors.white, fontSize: 18, fontWeight: FontWeight.bold)),
    );
  }
}

class Empty extends StatelessWidget {
  final String text;
  const Empty(this.text, {super.key});
  @override
  Widget build(BuildContext context) => Center(
      child: Padding(padding: const EdgeInsets.all(32), child: Text(text, textAlign: TextAlign.center, style: const TextStyle(color: Colors.grey))));
}

class Stat extends StatelessWidget {
  final String label, value;
  final Color? color;
  const Stat(this.label, this.value, {super.key, this.color});
  @override
  Widget build(BuildContext context) => Column(children: [
        Text(value, style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold, color: color)),
        const SizedBox(height: 2),
        Text(label, style: const TextStyle(fontSize: 12, color: Colors.grey)),
      ]);
}

Widget section(String title, {Widget? trailing}) => Padding(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 6),
      child: Row(children: [
        Text(title, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold)),
        const Spacer(),
        ?trailing,
      ]),
    );

String ymdText(String? d) =>
    d == null || d.length != 8 ? (d ?? '') : '${d.substring(0, 4)}/${d.substring(4, 6)}/${d.substring(6)}';

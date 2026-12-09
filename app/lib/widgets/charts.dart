// 圖表：可左右滑動、雙指縮放；1M/3M/1Y/5Y 切換初始顯示範圍。
import 'package:material_ui/material_ui.dart';
import 'package:syncfusion_flutter_charts/charts.dart';

import '../data.dart';

const ranges = {'1M': 30, '3M': 91, '1Y': 365, '5Y': 1826};
const upColor = Color(0xFFE53935); // 台股慣例：紅漲
const downColor = Color(0xFF43A047); // 綠跌

class RangeBar extends StatelessWidget {
  final String value;
  final ValueChanged<String> onChanged;
  const RangeBar({super.key, required this.value, required this.onChanged});
  @override
  Widget build(BuildContext context) => SegmentedButton<String>(
        segments: [for (final k in ranges.keys) ButtonSegment(value: k, label: Text(k))],
        selected: {value},
        showSelectedIcon: false,
        onSelectionChanged: (s) => onChanged(s.first),
      );
}

ZoomPanBehavior _zoom() => ZoomPanBehavior(
    enablePinching: true, enablePanning: true, zoomMode: ZoomMode.x, enableDoubleTapZooming: true);

DateTime _start(String range) => DateTime.now().subtract(Duration(days: ranges[range]!));

class KLineChart extends StatelessWidget {
  final List<Candle> data;
  final String range;
  const KLineChart({super.key, required this.data, required this.range});
  @override
  Widget build(BuildContext context) {
    if (data.isEmpty) return const SizedBox(height: 260, child: Center(child: Text('查無 K 線資料')));
    return SizedBox(
      height: 280,
      child: SfCartesianChart(
        key: ValueKey('k$range'),
        zoomPanBehavior: _zoom(),
        trackballBehavior: TrackballBehavior(enable: true, activationMode: ActivationMode.longPress),
        primaryXAxis: DateTimeAxis(
            initialVisibleMinimum: _start(range), initialVisibleMaximum: DateTime.now(),
            majorGridLines: const MajorGridLines(width: 0)),
        primaryYAxis: const NumericAxis(opposedPosition: true, rangePadding: ChartRangePadding.additional),
        series: [
          CandleSeries<Candle, DateTime>(
            dataSource: data,
            xValueMapper: (c, _) => c.t,
            openValueMapper: (c, _) => c.o,
            highValueMapper: (c, _) => c.h,
            lowValueMapper: (c, _) => c.l,
            closeValueMapper: (c, _) => c.c,
            bearColor: downColor,
            bullColor: upColor,
            enableSolidCandles: true,
            name: 'K 線',
          ),
        ],
      ),
    );
  }
}

class Flow {
  final DateTime t;
  final double? f, tr;
  Flow(this.t, this.f, this.tr);
}

List<Flow> parseFlows(List? raw) => [
      for (final e in raw ?? [])
        Flow(DateTime.parse('${e['d']}'.replaceAllMapped(RegExp(r'^(\d{4})(\d{2})(\d{2})$'), (m) => '${m[1]}-${m[2]}-${m[3]}')),
            numOf(e['f']), numOf(e['t']))
    ];

class FlowChart extends StatelessWidget {
  final List<Flow> data;
  final String range;
  const FlowChart({super.key, required this.data, required this.range});
  @override
  Widget build(BuildContext context) {
    if (data.isEmpty) return const SizedBox(height: 80, child: Center(child: Text('尚無法人買賣超歷史（資料累積中）')));
    return SizedBox(
      height: 220,
      child: SfCartesianChart(
        key: ValueKey('f$range'),
        legend: const Legend(isVisible: true, position: LegendPosition.top),
        zoomPanBehavior: _zoom(),
        trackballBehavior: TrackballBehavior(enable: true, activationMode: ActivationMode.longPress),
        primaryXAxis: DateTimeAxis(
            initialVisibleMinimum: _start(range), initialVisibleMaximum: DateTime.now(),
            majorGridLines: const MajorGridLines(width: 0)),
        primaryYAxis: const NumericAxis(opposedPosition: true, title: AxisTitle(text: '張')),
        series: [
          ColumnSeries<Flow, DateTime>(
            dataSource: data, xValueMapper: (e, _) => e.t, yValueMapper: (e, _) => e.f, name: '外資',
            pointColorMapper: (e, _) => (e.f ?? 0) >= 0 ? upColor : downColor),
          LineSeries<Flow, DateTime>(
            dataSource: data, xValueMapper: (e, _) => e.t, yValueMapper: (e, _) => e.tr, name: '投信',
            color: Colors.blueGrey),
        ],
      ),
    );
  }
}

class EquityPoint {
  final DateTime t;
  final double? eq, bench;
  EquityPoint(this.t, this.eq, this.bench);
}

class EquityChart extends StatelessWidget {
  final List<EquityPoint> data;
  final String range;
  const EquityChart({super.key, required this.data, required this.range});
  @override
  Widget build(BuildContext context) {
    if (data.length < 2) return const SizedBox(height: 60, child: Center(child: Text('資料累積中')));
    final end = data.last.t;
    return SizedBox(
      height: 240,
      child: SfCartesianChart(
        key: ValueKey('e$range'),
        legend: const Legend(isVisible: true, position: LegendPosition.top),
        zoomPanBehavior: _zoom(),
        trackballBehavior: TrackballBehavior(enable: true, activationMode: ActivationMode.longPress),
        primaryXAxis: DateTimeAxis(
            initialVisibleMinimum: end.subtract(Duration(days: ranges[range]!)), initialVisibleMaximum: end),
        primaryYAxis: const NumericAxis(opposedPosition: true, labelFormat: '{value}%'),
        series: [
          LineSeries<EquityPoint, DateTime>(
              dataSource: data, xValueMapper: (e, _) => e.t, yValueMapper: (e, _) => e.eq, name: '策略', color: upColor),
          LineSeries<EquityPoint, DateTime>(
              dataSource: data, xValueMapper: (e, _) => e.t, yValueMapper: (e, _) => e.bench, name: '0050',
              color: Colors.grey),
        ],
      ),
    );
  }
}

/// curve: [{d: yyyymmdd, equity, bench}] → 報酬率%
List<EquityPoint> parseCurve(List? raw, double capital) {
  DateTime p(String d) => DateTime(int.parse(d.substring(0, 4)), int.parse(d.substring(4, 6)), int.parse(d.substring(6, 8)));
  final pts = <EquityPoint>[];
  double? e0;
  for (final c in raw ?? []) {
    final eq = numOf(c['equity']);
    e0 ??= eq;
    final b = numOf(c['bench']);
    pts.add(EquityPoint(p('${c['d']}'), eq == null ? null : (eq / (e0 ?? capital) - 1) * 100,
        b == null ? null : (b - 1) * 100));
  }
  return pts;
}

DateTime ymdDate(String d) =>
    DateTime(int.parse(d.substring(0, 4)), int.parse(d.substring(4, 6)), int.parse(d.substring(6, 8)));

class AccPoint {
  final DateTime t;
  final double? eq, bh, trend;
  AccPoint(this.t, this.eq, this.bh, this.trend);
}

/// 虛擬帳戶 curve: [{d, equity, bh, trend}] → 報酬率%（策略、0050 持有、200 日均線趨勢法）
List<AccPoint> parseAccCurve(List? raw) {
  final out = <AccPoint>[];
  double? e0;
  for (final c in raw ?? []) {
    final eq = numOf(c['equity']);
    e0 ??= eq;
    final bh = numOf(c['bh']), tr = numOf(c['trend']);
    out.add(AccPoint(ymdDate('${c['d']}'), eq == null || e0 == null ? null : (eq / e0 - 1) * 100,
        bh == null ? null : (bh - 1) * 100, tr == null ? null : (tr - 1) * 100));
  }
  return out;
}

class AccountChart extends StatelessWidget {
  final List<AccPoint> data;
  const AccountChart({super.key, required this.data});
  @override
  Widget build(BuildContext context) {
    if (data.length < 2) return const SizedBox(height: 60, child: Center(child: Text('資料累積中')));
    return SizedBox(
      height: 240,
      child: SfCartesianChart(
        legend: const Legend(isVisible: true, position: LegendPosition.top),
        zoomPanBehavior: _zoom(),
        trackballBehavior: TrackballBehavior(enable: true, activationMode: ActivationMode.longPress),
        primaryXAxis: const DateTimeAxis(majorGridLines: MajorGridLines(width: 0)),
        primaryYAxis: const NumericAxis(opposedPosition: true, labelFormat: '{value}%'),
        series: [
          LineSeries<AccPoint, DateTime>(
              dataSource: data, xValueMapper: (e, _) => e.t, yValueMapper: (e, _) => e.eq, name: '帳戶', color: upColor),
          LineSeries<AccPoint, DateTime>(
              dataSource: data, xValueMapper: (e, _) => e.t, yValueMapper: (e, _) => e.bh, name: '0050 持有', color: Colors.grey),
          LineSeries<AccPoint, DateTime>(
              dataSource: data, xValueMapper: (e, _) => e.t, yValueMapper: (e, _) => e.trend, name: '200MA 趨勢',
              color: Colors.blueGrey, dashArray: const <double>[4, 3]),
        ],
      ),
    );
  }
}

class SeriesPoint {
  final DateTime t;
  final double? v;
  SeriesPoint(this.t, this.v);
}

/// 籌碼分頁：單一序列折線（融資、借券、大戶持股）
class SimpleLine extends StatelessWidget {
  final List<SeriesPoint> data;
  final String name, unit, range;
  const SimpleLine({super.key, required this.data, required this.name, required this.unit, required this.range});
  @override
  Widget build(BuildContext context) {
    if (data.length < 2) return SizedBox(height: 50, child: Center(child: Text('$name：資料累積中')));
    return SizedBox(
      height: 180,
      child: SfCartesianChart(
        key: ValueKey('$name$range'),
        legend: const Legend(isVisible: true, position: LegendPosition.top),
        zoomPanBehavior: _zoom(),
        trackballBehavior: TrackballBehavior(enable: true, activationMode: ActivationMode.longPress),
        primaryXAxis: DateTimeAxis(
            initialVisibleMinimum: _start(range), initialVisibleMaximum: DateTime.now(),
            majorGridLines: const MajorGridLines(width: 0)),
        primaryYAxis: NumericAxis(opposedPosition: true, title: AxisTitle(text: unit)),
        series: [
          LineSeries<SeriesPoint, DateTime>(
              dataSource: data, xValueMapper: (e, _) => e.t, yValueMapper: (e, _) => e.v, name: name, color: upColor),
        ],
      ),
    );
  }
}

List<SeriesPoint> parseSeries(List? raw, String key) => [
      for (final e in raw ?? [])
        if (e[key] != null) SeriesPoint(ymdDate('${e['d']}'), numOf(e[key]))
    ];

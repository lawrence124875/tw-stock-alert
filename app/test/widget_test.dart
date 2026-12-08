import 'package:flutter_test/flutter_test.dart';
import 'package:twsa/data.dart';

void main() {
  test('模擬交易損益含手續費與證交稅', () {
    final t = Trade('2330', '台積電', '上市', 1000, 100, DateTime(2026), []);
    expect(t.buyCost, closeTo(100142.5, 0.01));
    expect(t.pnl(110), closeTo(110000 * (1 - 0.001425 - 0.003) - 100142.5, 0.01));
    final etf = Trade('0050', '元大台灣50', '上市', 1000, 100, DateTime(2026), []);
    expect(etf.proceeds(100), closeTo(100000 * (1 - 0.001425 - 0.001), 0.01));
  });
}

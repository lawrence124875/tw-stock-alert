import 'dart:async' show unawaited;
import 'dart:io' show Platform;

import 'package:connectivity_plus/connectivity_plus.dart';

import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:material_ui/material_ui.dart';

import 'advice.dart';
import 'data.dart';
import 'pages/advice_settings_page.dart';
import 'pages/backtest_page.dart';
import 'pages/home_page.dart';
import 'pages/intraday_page.dart';
import 'pages/lists_page.dart';
import 'pages/notify_page.dart';
import 'pages/paper_page.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await loadAdvicePrefs();
  try {
    await initFirebase(Platform.isIOS);
    // Android 用 FCM 推播；iPhone（免費 Apple ID 側載）無推播，改看 Telegram
    // 不等待：離線時訂閱推播會卡住，App 會停在啟動畫面
    if (firebaseReady && Platform.isAndroid) unawaited(_setupPush());
  } catch (e) {
    debugPrint('Firebase 初始化失敗：$e');
  }
  runApp(const App());
}

Future<void> _setupPush() async {
  try {
    await FirebaseMessaging.instance.requestPermission();
    await FirebaseMessaging.instance.subscribeToTopic('twsa');
  } catch (e) {
    debugPrint('推播訂閱失敗（可能離線）：$e');
  }
}

class App extends StatelessWidget {
  const App({super.key});
  @override
  Widget build(BuildContext context) => MaterialApp(
        title: appName,
        debugShowCheckedModeBanner: false,
        // 跟隨系統淺色／深色模式
        themeMode: ThemeMode.system,
        theme: _theme(Brightness.light),
        darkTheme: _theme(Brightness.dark),
        home: const Home(),
      );
}

const appName = '外資雷達';
const _seed = Color(0xFF0B3D91);

ThemeData _theme(Brightness b) {
  final scheme = ColorScheme.fromSeed(seedColor: _seed, brightness: b);
  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    appBarTheme: AppBarTheme(centerTitle: true, backgroundColor: scheme.surface, scrolledUnderElevation: 1),
  );
}

class Home extends StatefulWidget {
  const Home({super.key});
  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> {
  int i = 0;
  static const titles = [appName, '觀察名單', '盤中監控', '模擬交易', '回測報表', '通知紀錄'];

  void go(int v) => setState(() => i = v);

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(titles[i]), actions: [
          IconButton(
            tooltip: '建議價位設定',
            icon: const Icon(Icons.tune),
            onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const AdviceSettingsPage())),
          ),
        ]),
        body: SafeArea(
            child: Column(children: [
          const _OfflineBar(),
          Expanded(
              child: switch (i) {
          0 => HomePage(go: go),
          1 => const ListsPage(),
          2 => const IntradayPage(),
          3 => const PaperPage(),
          4 => const BacktestPage(),
          _ => const NotifyPage(),
        }),
        ])),
        bottomNavigationBar: NavigationBar(
          selectedIndex: i,
          onDestinationSelected: go,
          labelBehavior: NavigationDestinationLabelBehavior.onlyShowSelected,
          destinations: const [
            NavigationDestination(icon: Icon(Icons.radar), label: '今日'),
            NavigationDestination(icon: Icon(Icons.list_alt), label: '名單'),
            NavigationDestination(icon: Icon(Icons.show_chart), label: '盤中'),
            NavigationDestination(icon: Icon(Icons.account_balance_wallet), label: '模擬'),
            NavigationDestination(icon: Icon(Icons.analytics), label: '回測'),
            NavigationDestination(icon: Icon(Icons.notifications), label: '通知'),
          ],
        ),
      );
}

/// 離線提示：資料庫會顯示上次快取的資料
class _OfflineBar extends StatelessWidget {
  const _OfflineBar();
  // 先查一次目前狀態，之後跟著網路變化更新
  static final _stream = (() async* {
    yield await Connectivity().checkConnectivity();
    yield* Connectivity().onConnectivityChanged;
  })()
      .asBroadcastStream();
  @override
  Widget build(BuildContext context) => StreamBuilder<List<ConnectivityResult>>(
        stream: _stream,
        builder: (context, s) {
          final r = s.data;
          if (r == null || !r.every((e) => e == ConnectivityResult.none)) return const SizedBox.shrink();
          final cs = Theme.of(context).colorScheme;
          return Container(
            width: double.infinity,
            color: cs.tertiaryContainer,
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
            child: Row(children: [
              Icon(Icons.cloud_off, size: 16, color: cs.onTertiaryContainer),
              const SizedBox(width: 8),
              Text('離線中，顯示上次更新的資料', style: TextStyle(fontSize: 13, color: cs.onTertiaryContainer)),
            ]),
          );
        },
      );
}

import 'dart:io' show Platform;

import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:material_ui/material_ui.dart';

import 'data.dart';
import 'pages/backtest_page.dart';
import 'pages/home_page.dart';
import 'pages/intraday_page.dart';
import 'pages/lists_page.dart';
import 'pages/notify_page.dart';
import 'pages/paper_page.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  try {
    await initFirebase(Platform.isIOS);
    // Android 用 FCM 推播；iPhone（免費 Apple ID 側載）無推播，改看 Telegram
    if (firebaseReady && Platform.isAndroid) {
      await FirebaseMessaging.instance.requestPermission();
      await FirebaseMessaging.instance.subscribeToTopic('twsa');
    }
  } catch (e) {
    debugPrint('Firebase 初始化失敗：$e');
  }
  runApp(const App());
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
        appBar: AppBar(title: Text(titles[i])),
        body: SafeArea(
            child: switch (i) {
          0 => HomePage(go: go),
          1 => const ListsPage(),
          2 => const IntradayPage(),
          3 => const PaperPage(),
          4 => const BacktestPage(),
          _ => const NotifyPage(),
        }),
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

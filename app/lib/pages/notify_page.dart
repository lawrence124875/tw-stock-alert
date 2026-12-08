import 'package:material_ui/material_ui.dart';

import '../data.dart';
import '../widgets/common.dart';

class NotifyPage extends StatelessWidget {
  const NotifyPage({super.key});
  static const icons = {
    'intraday': Icons.notifications_active, 'premarket': Icons.wb_sunny, 'postmarket': Icons.nights_stay,
    'alert': Icons.warning_amber, 'strategy': Icons.tune,
  };
  @override
  Widget build(BuildContext context) {
    return StreamBuilder<List<Map<String, dynamic>>>(
      stream: notifications(),
      builder: (_, s) {
        final l = s.data ?? [];
        if (l.isEmpty) return const Empty('還沒有通知紀錄\n（通知同時會傳到 Telegram）');
        return ListView.separated(
          itemCount: l.length,
          separatorBuilder: (_, _) => const Divider(height: 1),
          itemBuilder: (_, i) {
            final n = l[i];
            return ExpansionTile(
              leading: Icon(icons[n['kind']] ?? Icons.notifications),
              title: Text('${n['title']}'),
              subtitle: Text('${n['kind_label'] ?? ''}・${'${n['ts'] ?? ''}'.replaceFirst('T', ' ').split('+').first}'),
              childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
              expandedCrossAxisAlignment: CrossAxisAlignment.start,
              children: [SelectableText('${n['body']}')],
            );
          },
        );
      },
    );
  }
}

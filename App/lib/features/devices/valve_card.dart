import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import '../../app/theme/app_colors.dart';
import '../../app/theme/tokens.dart';
import '../../core/actions.dart';
import '../../core/format.dart';
import '../../core/permissions.dart';
import '../../data/models.dart';
import '../../ui/common.dart';
import '../../ui/status_chip.dart';

/// A Zigbee valve used as a pump: its state, statistics, alarms, open/close and the usage history.
class ValveCard extends ConsumerStatefulWidget {
  const ValveCard({super.key, required this.role, required this.device, required this.row});

  final Role role;
  final Device device;
  final Widget Function(String, String) row;

  @override
  ConsumerState<ValveCard> createState() => _ValveCardState();
}

/// The ranges the valve can report, with the diagnostics key its records arrive under.
enum _Range {
  day('24_hours', 'rec_24h'),
  month('30_days', 'rec_30d'),
  halfYear('6_months', 'rec_6m');

  const _Range(this.wire, this.key);

  final String wire;
  final String key;
}

class _ValveCardState extends ConsumerState<ValveCard> {
  var _range = _Range.day;

  Device get device => widget.device;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final d = device.diagnostics;
    final isOpen = device.latestRaw[0] == 1;
    final pct = device.battery?.percent;
    final condition = d['valve_state'] as String?;
    final run = (d['session_volume_l'] ?? d['volume_l']) as num?;
    final minutes = d['run_min'] as num?;
    final alarms = d['alarm_settings'];

    return SectionCard(
      title: l.valveTitle,
      trailing: StatusChip(
        kind: isOpen ? StatusKind.ok : StatusKind.sleeping,
        label: isOpen ? l.valveStateOpen : l.valveStateClosed,
        icon: isOpen ? Icons.water_drop : Icons.water_drop_outlined,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          widget.row(l.valveBattery, pct == null ? '—' : '$pct %'),
          widget.row(
            l.valveCondition,
            condition == null
                ? '—'
                : condition == 'normal'
                ? l.valveConditionNormal
                : l.valveConditionProblem(condition),
          ),
          if (isOpen && minutes != null) widget.row(l.valveRunTime, '$minutes min'),
          if (run != null) widget.row(l.valveVolume, '${_trim(run)} L'),
          if (alarms is Map)
            widget.row(
              l.valveAlarms,
              [
                if (alarms['enable_alarm_water_shortage'] == true) l.valveAlarmShortage,
                if (alarms['enable_alarm_water_leak'] == true) l.valveAlarmLeak,
                if (alarms['enable_water_shortage_auto_close'] == true) l.valveAutoClose,
              ].join(', ').ifEmpty(l.valveAlarmsOff),
            ),
          const SizedBox(height: Spacing.md),
          RoleGate(
            role: widget.role,
            action: AppAction.identifyDevice,
            builder: (context, allowed) => Row(
              children: [
                Expanded(
                  child: FilledButton.icon(
                    icon: const Icon(Icons.water_drop),
                    label: Text(l.valveOpen),
                    onPressed: allowed ? _open : null,
                  ),
                ),
                const SizedBox(width: Spacing.md),
                Expanded(
                  child: OutlinedButton.icon(
                    icon: const Icon(Icons.block),
                    label: Text(l.valveClose),
                    onPressed: allowed ? () => _send(DeviceAction.close) : null,
                  ),
                ),
              ],
            ),
          ),
          RoleGate(
            role: widget.role,
            action: AppAction.manageDevices,
            builder: (context, allowed) => allowed
                ? Align(
                    alignment: Alignment.centerLeft,
                    child: TextButton.icon(
                      icon: const Icon(Icons.notifications_active_outlined),
                      label: Text(l.valveAlarmsEdit),
                      onPressed: _editAlarms,
                    ),
                  )
                : const SizedBox.shrink(),
          ),
          const Divider(),
          _history(context),
        ],
      ),
    );
  }

  // ---- history ---------------------------------------------------------------------------------------------

  Widget _history(BuildContext context) {
    final l = context.l10n;
    final theme = Theme.of(context);
    final records = _records(device.diagnostics[_range.key]);
    final volume = records.fold<num>(0, (a, r) => a + r.volume);
    final duration = records.fold<num>(0, (a, r) => a + r.duration);
    String label(_Range r) => switch (r) {
      _Range.day => l.valveRange24h,
      _Range.month => l.valveRange30d,
      _Range.halfYear => l.valveRange6m,
    };

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(child: Text(l.valveHistoryTitle, style: theme.textTheme.titleSmall)),
            RoleGate(
              role: widget.role,
              action: AppAction.identifyDevice,
              builder: (context, allowed) => IconButton(
                tooltip: l.valveHistoryRefresh,
                icon: const Icon(Icons.refresh),
                onPressed: allowed ? _readHistory : null,
              ),
            ),
          ],
        ),
        SegmentedButton<_Range>(
          showSelectedIcon: false,
          segments: [for (final r in _Range.values) ButtonSegment(value: r, label: Text(label(r)))],
          selected: {_range},
          onSelectionChanged: (s) => setState(() => _range = s.first),
        ),
        const SizedBox(height: Spacing.md),
        if (records.isEmpty)
          Text(l.valveHistoryEmpty, style: theme.textTheme.bodySmall)
        else ...[
          SizedBox(height: 160, child: _chart(context, records)),
          const SizedBox(height: Spacing.sm),
          Text(
            l.valveHistoryTotal(_trim(volume), _trim(duration)),
            style: theme.textTheme.bodySmall?.copyWith(color: theme.colorScheme.onSurfaceVariant),
          ),
        ],
      ],
    );
  }

  Widget _chart(BuildContext context, List<_Record> records) {
    final theme = Theme.of(context);
    final fmt = switch (_range) {
      _Range.day => DateFormat.Hm(),
      _Range.month => DateFormat.Md(),
      _Range.halfYear => DateFormat.MMM(),
    };
    final step = (records.length / 6).ceil().clamp(1, 1000);
    return BarChart(
      BarChartData(
        gridData: const FlGridData(show: false),
        borderData: FlBorderData(show: false),
        barGroups: [
          for (var i = 0; i < records.length; i++)
            BarChartGroupData(
              x: i,
              barRods: [
                BarChartRodData(
                  toY: records[i].volume.toDouble(),
                  width: records.length > 40 ? 3 : 8,
                  color: theme.colorScheme.primary,
                  borderRadius: BorderRadius.circular(2),
                ),
              ],
            ),
        ],
        titlesData: FlTitlesData(
          topTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
          rightTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
          leftTitles: const AxisTitles(sideTitles: SideTitles(showTitles: true, reservedSize: 36)),
          bottomTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 24,
              getTitlesWidget: (v, meta) {
                final i = v.toInt();
                if (i < 0 || i >= records.length || i % step != 0) return const SizedBox.shrink();
                final at = records[i].start;
                return Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(at == null ? '' : fmt.format(at), style: theme.textTheme.labelSmall),
                );
              },
            ),
          ),
        ),
        barTouchData: BarTouchData(
          touchTooltipData: BarTouchTooltipData(
            getTooltipItem: (group, _, rod, _) {
              final r = records[group.x];
              return BarTooltipItem(
                '${_trim(r.volume)} L · ${_trim(r.duration)} min',
                TextStyle(color: theme.colorScheme.onInverseSurface),
              );
            },
          ),
        ),
      ),
    );
  }

  /// The records the valve sent: a list of {start, end, duration, volume}; anything else is ignored.
  List<_Record> _records(Object? raw) {
    if (raw is! List) return const [];
    return [
      for (final e in raw)
        if (e is Map)
          _Record(
            // the valve's own local time: keep the clock reading and drop the offset
            start: DateTime.tryParse('${e['start'] ?? ''}'.padRight(19).substring(0, 19).trim()),
            volume: (e['volume'] as num?) ?? 0,
            duration: (e['duration'] as num?) ?? 0,
          ),
    ];
  }

  // ---- actions ---------------------------------------------------------------------------------------------

  Future<void> _readHistory() async {
    try {
      await ref.read(actionsProvider).valveHistory(device.id, _range.wire);
      if (mounted) showSnackBar(context, context.l10n.deviceActionSent);
    } catch (e) {
      if (mounted) showErrorSnackBar(context, e);
    }
  }

  Future<void> _send(DeviceAction action, {int? seconds}) async {
    try {
      await ref.read(actionsProvider).deviceAction(device.id, action, seconds: seconds);
      if (mounted) showSnackBar(context, context.l10n.deviceActionSent);
    } catch (e) {
      if (mounted) showErrorSnackBar(context, e);
    }
  }

  Future<void> _open() async {
    final l = context.l10n;
    final controller = TextEditingController(text: '10');
    final minutes = await showDialog<int>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(l.valveOpenTitle),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            TextField(
              controller: controller,
              autofocus: true,
              keyboardType: TextInputType.number,
              decoration: InputDecoration(labelText: l.valveOpenMinutes),
            ),
            const SizedBox(height: Spacing.sm),
            Text(l.valveOpenHint, style: Theme.of(context).textTheme.bodySmall),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: Text(l.cancel)),
          FilledButton(
            onPressed: () {
              final m = int.tryParse(controller.text.trim());
              if (m != null && m >= 1 && m <= 60) Navigator.pop(context, m);
            },
            child: Text(l.valveOpen),
          ),
        ],
      ),
    );
    controller.dispose();
    if (minutes != null && mounted) await _send(DeviceAction.open, seconds: minutes * 60);
  }

  Future<void> _editAlarms() async {
    final l = context.l10n;
    final known = device.diagnostics['alarm_settings'];
    bool flag(String k) => known is Map && known[k] == true;
    int minutes(String k, int fallback) => known is Map && known[k] is int ? known[k] as int : fallback;
    var shortage = flag('enable_alarm_water_shortage');
    var leak = flag('enable_alarm_water_leak');
    var autoClose = flag('enable_water_shortage_auto_close');
    final shortageMin = TextEditingController(text: '${minutes('alarm_water_shortage_duration', 5)}');
    final leakMin = TextEditingController(text: '${minutes('alarm_water_leak_duration', 2)}');

    final settings = await showDialog<Map<String, Object>>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, setState) => AlertDialog(
          title: Text(l.valveAlarmsEdit),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (known is! Map) Text(l.valveAlarmsUnknown, style: Theme.of(context).textTheme.bodySmall),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(l.valveAlarmShortage),
                  value: shortage,
                  onChanged: (v) => setState(() => shortage = v),
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(l.valveAlarmLeak),
                  value: leak,
                  onChanged: (v) => setState(() => leak = v),
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(l.valveAutoClose),
                  value: autoClose,
                  onChanged: (v) => setState(() => autoClose = v),
                ),
                TextField(
                  controller: shortageMin,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(labelText: l.valveShortageMinutes),
                ),
                const SizedBox(height: Spacing.sm),
                TextField(
                  controller: leakMin,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(labelText: l.valveLeakMinutes),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(context), child: Text(l.cancel)),
            FilledButton(
              onPressed: () {
                final s = int.tryParse(shortageMin.text.trim());
                final k = int.tryParse(leakMin.text.trim());
                if (s == null || s < 1 || s > 10 || k == null || k < 1 || k > 3) return;
                Navigator.pop(context, <String, Object>{
                  'enable_alarm_water_shortage': shortage,
                  'enable_alarm_water_leak': leak,
                  'enable_water_shortage_auto_close': autoClose,
                  'alarm_water_shortage_duration': s,
                  'alarm_water_leak_duration': k,
                });
              },
              child: Text(l.save),
            ),
          ],
        ),
      ),
    );
    shortageMin.dispose();
    leakMin.dispose();
    if (settings == null || !mounted) return;
    try {
      await ref.read(actionsProvider).valveAlarms(device.id, settings);
      if (mounted) showSnackBar(context, context.l10n.deviceActionSent);
    } catch (e) {
      if (mounted) showErrorSnackBar(context, e);
    }
  }
}

class _Record {
  const _Record({required this.start, required this.volume, required this.duration});

  final DateTime? start;
  final num volume;
  final num duration;
}

/// 12.0 -> "12", 12.5 -> "12.5"
String _trim(num v) => v == v.roundToDouble() ? '${v.round()}' : v.toStringAsFixed(1);

extension on String {
  String ifEmpty(String other) => isEmpty ? other : this;
}

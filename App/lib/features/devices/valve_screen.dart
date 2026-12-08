import 'dart:async';

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';

import '../../app/theme/app_colors.dart';
import '../../app/theme/tokens.dart';
import '../../core/actions.dart';
import '../../core/app_data.dart';
import '../../core/format.dart';
import '../../core/permissions.dart';
import '../../data/models.dart';
import '../../ui/common.dart';
import '../../ui/status_chip.dart';
import 'device_dialogs.dart';

/// The page of a Zigbee valve (or any on/off device) that works as a pump: what it is doing now, one big control,
/// its health, where it is used, how much water it gave, and its alarms.
class ValveScreen extends ConsumerStatefulWidget {
  const ValveScreen({super.key, required this.role, required this.device});

  final Role role;
  final Device device;

  @override
  ConsumerState<ValveScreen> createState() => _ValveScreenState();
}

/// How long the "Open" button keeps the valve open.
const _openChoices = [1, 5, 10, 15, 30, 60];

/// The ranges the valve can report, with the diagnostics key its records arrive under.
enum _Range {
  day('24_hours', 'rec_24h'),
  month('30_days', 'rec_30d'),
  halfYear('6_months', 'rec_6m');

  const _Range(this.wire, this.key);

  final String wire;
  final String key;
}

class _ValveScreenState extends ConsumerState<ValveScreen> {
  var _minutes = 10;
  var _range = _Range.day;
  var _busy = false;
  Timer? _clock;
  int? _totalS; // the length of the run the countdown ring is drawn against

  Device get device => widget.device;

  bool get _isOpen => device.latestRaw[0] == 1;

  /// When the hub closes the valve, in unix seconds. The api sends it as an ISO date (it turns every `*_at` into
  /// one); a plain number is accepted too.
  int? get _closesAt {
    final v = device.diagnostics['closes_at'];
    if (v is num) return v.toInt();
    if (v is String) {
      final at = DateTime.tryParse(v);
      return at == null ? null : at.millisecondsSinceEpoch ~/ 1000;
    }
    return null;
  }

  num? _figure(String key) {
    final v = device.diagnostics[key];
    return v is num ? v : null;
  }

  @override
  void initState() {
    super.initState();
    _syncClock();
  }

  @override
  void didUpdateWidget(ValveScreen old) {
    super.didUpdateWidget(old);
    _syncClock();
  }

  @override
  void dispose() {
    _clock?.cancel();
    super.dispose();
  }

  /// A one-second tick, only while a countdown is on screen.
  void _syncClock() {
    final counting = _isOpen && _closesAt != null;
    if (counting && _clock == null) {
      _clock = Timer.periodic(const Duration(seconds: 1), (_) => setState(() {}));
    } else if (!counting) {
      _clock?.cancel();
      _clock = null;
      _totalS = null;
    }
  }

  int? get _remainingS {
    final at = _closesAt;
    if (!_isOpen || at == null) return null;
    final left = at - DateTime.now().millisecondsSinceEpoch ~/ 1000;
    _totalS = (_totalS == null || left > _totalS!) ? left : _totalS;
    return left < 0 ? 0 : left;
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(Spacing.lg),
      children: [
        Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _hero(context),
                const SizedBox(height: Spacing.md),
                _stats(context),
                const SizedBox(height: Spacing.md),
                _usedBy(context),
                const SizedBox(height: Spacing.md),
                _history(context),
                const SizedBox(height: Spacing.md),
                _alarms(context),
                const SizedBox(height: Spacing.md),
                _details(context),
              ],
            ),
          ),
        ),
      ],
    );
  }

  // ---- hero: state and the one control ---------------------------------------------------------------------

  Widget _hero(BuildContext context) {
    final l = context.l10n;
    final theme = Theme.of(context);
    final status = StatusColors.of(context);
    final left = _remainingS;
    final run = _figure('session_volume_l') ?? _figure('volume_l');
    final progress = left == null || _totalS == null || _totalS == 0 ? null : left / _totalS!;
    final allowed = can(widget.role, AppAction.identifyDevice);

    final subtitle = !_isOpen
        ? (device.lastSeen == null ? '' : l.valveLastSeen(formatAgo(l, device.lastSeen!)))
        : [
            left == null ? l.valveOpenNoTimer : l.valveClosesIn(_mmss(left)),
            if (run != null) l.valveSoFar(_trim(run)),
          ].join(' · ');

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(Spacing.xl),
        child: Column(
          children: [
            Wrap(
              alignment: WrapAlignment.center,
              spacing: Spacing.sm,
              children: [StatusChip.device(context, device)],
            ),
            const SizedBox(height: Spacing.lg),
            SizedBox(
              width: 132,
              height: 132,
              child: Stack(
                alignment: Alignment.center,
                children: [
                  SizedBox(
                    width: 132,
                    height: 132,
                    child: CircularProgressIndicator(
                      value: _isOpen ? (progress ?? 1) : 0,
                      strokeWidth: 8,
                      backgroundColor: theme.colorScheme.surfaceContainerHighest,
                      color: status.ok,
                    ),
                  ),
                  Container(
                    width: 100,
                    height: 100,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: _isOpen ? status.ok.withValues(alpha: 0.14) : theme.colorScheme.surfaceContainerHighest,
                    ),
                    child: Icon(
                      _isOpen ? Icons.water_drop : Icons.water_drop_outlined,
                      size: 48,
                      color: _isOpen ? status.ok : theme.colorScheme.onSurfaceVariant,
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: Spacing.lg),
            Text(_isOpen ? l.valveStateOpen : l.valveStateClosed, style: theme.textTheme.headlineMedium),
            const SizedBox(height: Spacing.xs),
            Text(
              subtitle,
              textAlign: TextAlign.center,
              style: theme.textTheme.bodyMedium?.copyWith(color: theme.colorScheme.onSurfaceVariant),
            ),
            const SizedBox(height: Spacing.xl),
            if (_isOpen)
              SizedBox(
                width: double.infinity,
                height: 52,
                child: FilledButton.tonalIcon(
                  style: FilledButton.styleFrom(
                    backgroundColor: theme.colorScheme.errorContainer,
                    foregroundColor: theme.colorScheme.onErrorContainer,
                  ),
                  icon: const Icon(Icons.stop_circle_outlined),
                  label: Text(l.valveCloseNow),
                  onPressed: allowed && !_busy ? () => _send(DeviceAction.close) : null,
                ),
              )
            else ...[
              Wrap(
                alignment: WrapAlignment.center,
                spacing: Spacing.sm,
                runSpacing: Spacing.sm,
                children: [
                  for (final m in _openChoices)
                    ChoiceChip(
                      label: Text(l.valveMinutes(m)),
                      selected: _minutes == m,
                      onSelected: (_) => setState(() => _minutes = m),
                    ),
                ],
              ),
              const SizedBox(height: Spacing.lg),
              SizedBox(
                width: double.infinity,
                height: 52,
                child: FilledButton.icon(
                  icon: const Icon(Icons.water_drop),
                  label: Text(l.valveOpenFor(_minutes)),
                  onPressed: allowed && !_busy ? () => _send(DeviceAction.open, seconds: _minutes * 60) : null,
                ),
              ),
            ],
            if (!device.reachable) ...[
              const SizedBox(height: Spacing.md),
              Text(
                l.valveUnreachable,
                textAlign: TextAlign.center,
                style: theme.textTheme.bodySmall?.copyWith(color: status.warning),
              ),
            ],
          ],
        ),
      ),
    );
  }

  String _mmss(int seconds) {
    final m = seconds ~/ 60, s = seconds % 60;
    return '${m.toString().padLeft(2, '0')}:${s.toString().padLeft(2, '0')}';
  }

  // ---- health tiles ----------------------------------------------------------------------------------------

  Widget _stats(BuildContext context) {
    final l = context.l10n;
    final status = StatusColors.of(context);
    final d = device.diagnostics;
    final pct = device.battery?.percent;
    final batteryColor = switch (device.battery?.state) {
      BatteryState.critical => status.error,
      BatteryState.low => status.warning,
      _ => status.ok,
    };
    final lq = device.linkQuality;
    final (signalLabel, signalColor) = lq == null
        ? ('—', status.sleeping)
        : lq >= 150
        ? (l.valveSignalGood, status.ok)
        : lq >= 75
        ? (l.valveSignalFair, status.warning)
        : (l.valveSignalWeak, status.error);
    final condition = d['valve_state'] is String ? d['valve_state'] as String : null;
    final problem = condition != null && condition != 'normal';

    return Column(
      children: [
        IntrinsicHeight(
         child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Expanded(
              child: _Tile(
                icon: pct != null && pct <= 20 ? Icons.battery_alert : Icons.battery_full,
                label: l.valveBattery,
                value: pct == null ? '—' : '$pct %',
                color: batteryColor,
                bar: pct == null ? null : pct / 100,
              ),
            ),
            const SizedBox(width: Spacing.md),
            Expanded(
              child: _Tile(
                icon: Icons.signal_cellular_alt,
                label: l.signal,
                value: signalLabel,
                color: signalColor,
                bar: lq == null ? null : lq / 255,
              ),
            ),
          ],
         ),
        ),
        const SizedBox(height: Spacing.md),
        IntrinsicHeight(
         child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Expanded(
              child: _Tile(
                icon: problem ? Icons.warning_amber_rounded : Icons.check_circle_outline,
                label: l.valveCondition,
                value: condition == null
                    ? '—'
                    : problem
                    ? l.valveConditionProblem(condition)
                    : l.valveConditionNormal,
                color: condition == null ? status.sleeping : (problem ? status.error : status.ok),
              ),
            ),
            const SizedBox(width: Spacing.md),
            Expanded(
              child: _Tile(
                icon: Icons.opacity,
                label: _isOpen ? l.valveVolume : l.valveLastRun,
                value: _lastRunText(context),
                color: status.pending,
              ),
            ),
          ],
         ),
        ),
      ],
    );
  }

  /// The water of the run in progress, or of the most recent run in the hourly records.
  String _lastRunText(BuildContext context) {
    final d = device.diagnostics;
    final live = _figure('session_volume_l') ?? _figure('volume_l');
    if (_isOpen) return live == null ? '—' : '${_trim(live)} L';
    final last = _records(d['rec_24h']).where((r) => r.volume > 0).lastOrNull;
    if (last != null) return '${_trim(last.volume)} L';
    return live == null ? '—' : '${_trim(live)} L';
  }

  // ---- where it is used ------------------------------------------------------------------------------------

  Widget _usedBy(BuildContext context) {
    final l = context.l10n;
    final plants = ref.watch(plantsProvider).value ?? const <Plant>[];
    final mine = [for (final p in plants) if (p.pump.deviceId == device.id) p];
    return SectionCard(
      title: l.valveUsedBy,
      child: mine.isEmpty
          ? Text(l.valveNoPlants, style: Theme.of(context).textTheme.bodyMedium)
          : Column(
              children: [
                for (final p in mine)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    leading: const Icon(Icons.local_florist_outlined),
                    title: Text(p.name),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => context.go('/plants/${p.id}'),
                  ),
              ],
            ),
    );
  }

  // ---- usage history ---------------------------------------------------------------------------------------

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

    return SectionCard(
      title: l.valveHistoryTitle,
      trailing: RoleGate(
        role: widget.role,
        action: AppAction.identifyDevice,
        builder: (context, allowed) => IconButton(
          tooltip: l.valveHistoryRefresh,
          icon: const Icon(Icons.refresh),
          onPressed: allowed ? _readHistory : null,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SegmentedButton<_Range>(
            showSelectedIcon: false,
            segments: [for (final r in _Range.values) ButtonSegment(value: r, label: Text(label(r)))],
            selected: {_range},
            onSelectionChanged: (s) => setState(() => _range = s.first),
          ),
          const SizedBox(height: Spacing.lg),
          if (records.isEmpty)
            Text(l.valveHistoryEmpty, style: theme.textTheme.bodySmall)
          else ...[
            SizedBox(height: 168, child: _chart(context, records)),
            const SizedBox(height: Spacing.sm),
            Text(
              l.valveHistoryTotal(_trim(volume), _trim(duration)),
              style: theme.textTheme.bodySmall?.copyWith(color: theme.colorScheme.onSurfaceVariant),
            ),
          ],
        ],
      ),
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

  // ---- alarms ----------------------------------------------------------------------------------------------

  Widget _alarms(BuildContext context) {
    final l = context.l10n;
    final known = device.diagnostics['alarm_settings'];
    bool on(String k) => known is Map && known[k] == true;
    Widget line(String text, bool enabled) => ListTile(
      contentPadding: EdgeInsets.zero,
      dense: true,
      leading: Icon(enabled ? Icons.notifications_active_outlined : Icons.notifications_off_outlined),
      title: Text(text),
      trailing: Text(enabled ? l.valveAlarmsOn : l.valveAlarmsOff),
    );
    return SectionCard(
      title: l.valveAlarms,
      trailing: RoleGate(
        role: widget.role,
        action: AppAction.manageDevices,
        builder: (context, allowed) => allowed
            ? TextButton.icon(icon: const Icon(Icons.tune), label: Text(l.valveAlarmsEdit), onPressed: _editAlarms)
            : const SizedBox.shrink(),
      ),
      child: known is! Map
          ? Text(l.valveAlarmsUnknown, style: Theme.of(context).textTheme.bodySmall)
          : Column(
              children: [
                line(l.valveAlarmShortage, on('enable_alarm_water_shortage')),
                line(l.valveAlarmLeak, on('enable_alarm_water_leak')),
                line(l.valveAutoClose, on('enable_water_shortage_auto_close')),
              ],
            ),
    );
  }

  // ---- device details --------------------------------------------------------------------------------------

  Widget _details(BuildContext context) {
    final l = context.l10n;
    final manage = can(widget.role, AppAction.manageDevices);
    Widget row(String label, String value) => ListTile(
      contentPadding: EdgeInsets.zero,
      dense: true,
      title: Text(label),
      trailing: Text(value, style: Theme.of(context).textTheme.bodyMedium),
    );
    return Card(
      clipBehavior: Clip.antiAlias,
      child: ExpansionTile(
        shape: const Border(),
        collapsedShape: const Border(),
        title: Text(l.deviceDetails, style: Theme.of(context).textTheme.titleMedium),
        childrenPadding: const EdgeInsets.fromLTRB(Spacing.lg, 0, Spacing.lg, Spacing.lg),
        children: [
          row(l.deviceName, device.name),
          row(l.valveModel, device.model ?? '—'),
          row(l.firmware, device.firmware ?? '—'),
          row(l.lastSeenLabel, device.lastSeen == null ? '—' : formatAgo(l, device.lastSeen!)),
          if (manage) ...[
            const SizedBox(height: Spacing.sm),
            Wrap(
              spacing: Spacing.sm,
              runSpacing: Spacing.sm,
              children: [
                OutlinedButton.icon(
                  icon: const Icon(Icons.edit_outlined),
                  label: Text(l.renameDevice),
                  onPressed: () => renameDeviceDialog(context, ref, device),
                ),
                OutlinedButton.icon(
                  style: OutlinedButton.styleFrom(foregroundColor: Theme.of(context).colorScheme.error),
                  icon: const Icon(Icons.delete_outline),
                  label: Text(l.removeDevice),
                  onPressed: () => removeDeviceDialog(context, ref, device),
                ),
              ],
            ),
          ],
        ],
      ),
    );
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
    setState(() => _busy = true);
    if (seconds != null) _totalS = seconds;
    try {
      await ref.read(actionsProvider).deviceAction(device.id, action, seconds: seconds);
    } catch (e) {
      if (mounted) showErrorSnackBar(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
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

/// One figure of the valve's health: icon, label, value and an optional level bar.
class _Tile extends StatelessWidget {
  const _Tile({required this.icon, required this.label, required this.value, required this.color, this.bar});

  final IconData icon;
  final String label;
  final String value;
  final Color color;
  final double? bar;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(Spacing.lg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(icon, size: 20, color: color),
                const SizedBox(width: Spacing.sm),
                Expanded(
                  child: Text(
                    label,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.labelMedium?.copyWith(color: theme.colorScheme.onSurfaceVariant),
                  ),
                ),
              ],
            ),
            const SizedBox(height: Spacing.sm),
            Text(value, style: theme.textTheme.titleLarge),
            if (bar != null) ...[
              const SizedBox(height: Spacing.sm),
              ClipRRect(
                borderRadius: BorderRadius.circular(4),
                child: LinearProgressIndicator(
                  value: bar!.clamp(0, 1),
                  minHeight: 6,
                  color: color,
                  backgroundColor: theme.colorScheme.surfaceContainerHighest,
                ),
              ),
            ],
          ],
        ),
      ),
    );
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

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:moisture_controller/app/theme/app_theme.dart';
import 'package:moisture_controller/core/session.dart';
import 'package:moisture_controller/data/models.dart';
import 'package:moisture_controller/data/repositories/fake_moisture_repository.dart';
import 'package:moisture_controller/features/devices/valve_card.dart';
import 'package:moisture_controller/l10n/app_localizations.dart';
import 'package:shared_preferences/shared_preferences.dart';

Future<void> pumpCard(WidgetTester tester, Device device, {Role role = Role.admin}) async {
  SharedPreferences.setMockInitialValues({'locale': 'en'});
  final prefs = await SharedPreferences.getInstance();
  final repo = FakeMoistureRepository(latency: Duration.zero, role: role);
  addTearDown(repo.dispose);
  tester.view.physicalSize = const Size(800, 1600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [repositoryProvider.overrideWithValue(repo), sharedPreferencesProvider.overrideWithValue(prefs)],
      child: MaterialApp(
        theme: AppTheme.light,
        localizationsDelegates: const [
          AppLocalizations.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
        ],
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: SingleChildScrollView(
            child: ValveCard(
              role: role,
              device: device,
              row: (a, b) => ListTile(title: Text(a), trailing: Text(b)),
            ),
          ),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

Device valve({Map<String, Object?> diagnostics = const {}, Map<int, int> raw = const {0: 0}}) => Device(
  id: 'dev-valve',
  name: 'Garden valve',
  status: DeviceStatus.online,
  configSync: ConfigSync.inSync,
  board: 'zb-switch',
  battery: const Battery(state: BatteryState.ok, percent: 87),
  diagnostics: diagnostics,
  latestRaw: raw,
);

void main() {
  testWidgets('valve card: shows the figures of a run, the alarms and the usage totals', (tester) async {
    await pumpCard(
      tester,
      valve(
        raw: const {0: 1},
        diagnostics: {
          'valve_state': 'normal',
          'session_volume_l': 4.5,
          'run_min': 3,
          'alarm_settings': {
            'enable_alarm_water_shortage': true,
            'enable_alarm_water_leak': false,
            'enable_water_shortage_auto_close': false,
            'alarm_water_shortage_duration': 5,
            'alarm_water_leak_duration': 2,
          },
          'rec_24h': [
            {'start': '2026-12-07T10:00:00+01:00', 'end': '2026-12-07T11:00:00+01:00', 'duration': 5, 'volume': 12},
            {'start': '2026-12-07T11:00:00+01:00', 'end': '2026-12-07T12:00:00+01:00', 'duration': 0, 'volume': 0},
            {'start': '2026-12-07T12:00:00+01:00', 'end': '2026-12-07T13:00:00+01:00', 'duration': 7, 'volume': 20.5},
          ],
        },
      ),
    );
    expect(find.text('87 %'), findsOneWidget);
    expect(find.text('Normal'), findsOneWidget);
    expect(find.text('4.5 L'), findsOneWidget);
    expect(find.text('3 min'), findsOneWidget);
    expect(find.text('Alert on water shortage'), findsOneWidget);
    expect(find.text('32.5 L in 12 min'), findsOneWidget);
    expect(find.text('Open'), findsWidgets);
  });

  testWidgets('valve card: without records the history says how to read them; other ranges are listed', (tester) async {
    await pumpCard(tester, valve());
    expect(find.textContaining('No records yet'), findsOneWidget);
    await tester.tap(find.text('30 days'));
    await tester.pumpAndSettle();
    expect(find.textContaining('No records yet'), findsOneWidget);
  });

  testWidgets('valve card: a problem of the valve is named; a member cannot edit the alarms', (tester) async {
    await pumpCard(tester, valve(diagnostics: {'valve_state': 'water_leakage'}), role: Role.member);
    expect(find.text('Problem: water_leakage'), findsOneWidget);
    expect(find.text('Alarm settings'), findsNothing);
  });

  testWidgets('valve card: the alarm dialog sends all five values', (tester) async {
    await pumpCard(tester, valve());
    await tester.tap(find.text('Alarm settings'));
    await tester.pumpAndSettle();
    expect(find.text('The valve has not reported its alarm settings yet.'), findsOneWidget);
    await tester.tap(find.text('Alert on water leakage'));
    await tester.pump();
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(find.text('Sent to the device.'), findsOneWidget);
  });
}

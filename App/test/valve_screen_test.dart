import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:moisture_controller/app/theme/app_theme.dart';
import 'package:moisture_controller/core/session.dart';
import 'package:moisture_controller/data/models.dart';
import 'package:moisture_controller/data/repositories/fake_moisture_repository.dart';
import 'package:moisture_controller/features/devices/valve_screen.dart';
import 'package:moisture_controller/l10n/app_localizations.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'test_app.dart';

Future<void> pumpValve(WidgetTester tester, Device device, {Role role = Role.admin}) async {
  SharedPreferences.setMockInitialValues({'locale': 'en'});
  final prefs = await SharedPreferences.getInstance();
  final repo = FakeMoistureRepository(latency: Duration.zero, role: role);
  addTearDown(repo.dispose);
  tallScreen(tester);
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
        home: Scaffold(body: ValveScreen(role: role, device: device)),
      ),
    ),
  );
  await tester.pump(const Duration(milliseconds: 50));
}

Device valve({Map<String, Object?> diagnostics = const {}, Map<int, int> raw = const {0: 0}, int link = 190}) => Device(
  id: 'd6',
  name: 'Garden valve',
  status: DeviceStatus.online,
  configSync: ConfigSync.inSync,
  board: 'zb-switch',
  model: 'SWV-ZFE',
  linkQuality: link,
  lastSeen: DateTime.now().subtract(const Duration(minutes: 2)),
  battery: const Battery(state: BatteryState.ok, percent: 87),
  diagnostics: diagnostics,
  latestRaw: raw,
);

void main() {
  testWidgets('valve page, closed: a duration is chosen and the button names it', (tester) async {
    await pumpValve(tester, valve());
    expect(find.text('Closed'), findsOneWidget);
    expect(find.text('Open for 10 min'), findsOneWidget);
    await tester.tap(find.text('30 min'));
    await tester.pump();
    expect(find.text('Open for 30 min'), findsOneWidget);
    expect(find.text('87 %'), findsOneWidget);
    expect(find.text('Good'), findsOneWidget);
  });

  testWidgets('valve page, open: the countdown and the water so far, and a button to close', (tester) async {
    // the api sends the close time as an ISO date
    final closes = DateTime.now().add(const Duration(minutes: 7, seconds: 30)).toUtc().toIso8601String();
    await pumpValve(tester, valve(raw: const {0: 1}, diagnostics: {'closes_at': closes, 'session_volume_l': 4.5}));
    expect(find.text('Open'), findsOneWidget);
    expect(find.textContaining('Closes in 07:'), findsOneWidget);
    expect(find.textContaining('4.5 L so far'), findsOneWidget);
    expect(find.text('Close now'), findsOneWidget);
    expect(find.textContaining('Open for'), findsNothing);
  });

  testWidgets('valve page, opened by hand: no timer, and odd values in the figures do not break the page', (tester) async {
    await pumpValve(
      tester,
      valve(raw: const {0: 1}, diagnostics: {'closes_at': null, 'session_volume_l': null, 'volume_l': 'n/a', 'valve_state': 3}),
    );
    expect(tester.takeException(), isNull);
    expect(find.text('Open'), findsOneWidget);
    expect(find.text('Open, no timer set'), findsOneWidget);
    expect(find.text('Close now'), findsOneWidget);
  });

  testWidgets('valve page: a close time in the past shows 00:00 and a number is accepted too', (tester) async {
    final past = DateTime.now().subtract(const Duration(minutes: 1)).millisecondsSinceEpoch ~/ 1000;
    await pumpValve(tester, valve(raw: const {0: 1}, diagnostics: {'closes_at': past}));
    expect(find.textContaining('Closes in 00:00'), findsOneWidget);
  });

  testWidgets('valve page: problems, the weak signal and the alarms are readable', (tester) async {
    await pumpValve(
      tester,
      valve(
        link: 40,
        diagnostics: {
          'valve_state': 'water_leakage',
          'alarm_settings': {
            'enable_alarm_water_shortage': true,
            'enable_alarm_water_leak': false,
            'enable_water_shortage_auto_close': false,
            'alarm_water_shortage_duration': 5,
            'alarm_water_leak_duration': 2,
          },
        },
      ),
    );
    expect(find.text('Problem: water_leakage'), findsOneWidget);
    expect(find.text('Weak'), findsOneWidget);
    expect(find.text('Alert on water shortage'), findsOneWidget);
    expect(find.text('On'), findsOneWidget);
    expect(find.text('Off'), findsNWidgets(2));
  });

  testWidgets('valve page: usage totals, and a member cannot edit the alarms', (tester) async {
    await pumpValve(
      tester,
      valve(diagnostics: {
        'rec_24h': [
          {'start': '2026-12-07T10:00:00+01:00', 'end': '2026-12-07T11:00:00+01:00', 'duration': 5, 'volume': 12},
          {'start': '2026-12-07T12:00:00+01:00', 'end': '2026-12-07T13:00:00+01:00', 'duration': 7, 'volume': 20.5},
        ],
      }),
      role: Role.member,
    );
    expect(find.text('32.5 L in 12 min'), findsOneWidget);
    expect(find.text('Alarm settings'), findsNothing);
    await tester.tap(find.text('30 days'));
    await tester.pump();
    expect(find.textContaining('No records yet'), findsOneWidget);
  });

  testWidgets('valve page: the alarm dialog sends all five values', (tester) async {
    await pumpValve(tester, valve());
    await tester.tap(find.text('Alarm settings'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Alert on water leakage'));
    await tester.pump();
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(find.text('Sent to the device.'), findsOneWidget);
  });

  testWidgets('the demo valve opens from the device page and closes again', (tester) async {
    tallScreen(tester);
    await pumpApp(tester);
    goTo(tester, '/devices/d6');
    await tester.pumpAndSettle();
    expect(find.text('Garden valve'), findsWidgets);
    expect(find.text('Raised bed'), findsOneWidget); // the plant that uses it
    await tester.tap(find.text('Open for 10 min'));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('Close now'), findsOneWidget);
    await tester.tap(find.text('Close now'));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('Closed'), findsOneWidget);
  });
}

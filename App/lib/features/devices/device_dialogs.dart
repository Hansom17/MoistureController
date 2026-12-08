import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/actions.dart';
import '../../core/format.dart';
import '../../data/models.dart';
import '../../ui/common.dart';
import '../../ui/reauth.dart';

/// Asks for a new name and renames the device.
Future<void> renameDeviceDialog(BuildContext context, WidgetRef ref, Device device) async {
  final l = context.l10n;
  final controller = TextEditingController(text: device.name);
  final name = await showDialog<String>(
    context: context,
    builder: (context) => AlertDialog(
      title: Text(l.renameDevice),
      content: TextField(controller: controller, autofocus: true, decoration: InputDecoration(labelText: l.deviceName)),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: Text(l.cancel)),
        FilledButton(onPressed: () => Navigator.pop(context, controller.text.trim()), child: Text(l.save)),
      ],
    ),
  );
  controller.dispose();
  if (name == null || name.isEmpty) return;
  try {
    await ref.read(actionsProvider).renameDevice(device.id, name);
  } catch (e) {
    if (context.mounted) showErrorSnackBar(context, e);
  }
}

/// Asks for confirmation (and the password again), removes the device and goes back to the list.
Future<void> removeDeviceDialog(BuildContext context, WidgetRef ref, Device device) async {
  final l = context.l10n;
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (context) => AlertDialog(
      title: Text(l.removeDevice),
      content: Text(l.removeDeviceBody(device.name)),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: Text(l.cancel)),
        FilledButton(onPressed: () => Navigator.pop(context, true), child: Text(l.removeDevice)),
      ],
    ),
  );
  if (confirmed != true || !context.mounted) return;
  try {
    final done = await withReauth(context, ref, () async {
      await ref.read(actionsProvider).deleteDevice(device.id, force: !device.reachable);
      return true;
    });
    if (done == true && context.mounted) context.go('/devices');
  } catch (e) {
    if (context.mounted) showErrorSnackBar(context, e);
  }
}

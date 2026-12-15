import 'package:material_ui/material_ui.dart';

/// Asks for a task title. Pops the title on Save, or nothing on Cancel.
class AddTaskDialog extends StatefulWidget {
  const AddTaskDialog({super.key});

  @override
  State<AddTaskDialog> createState() => _AddTaskDialogState();
}

class _AddTaskDialogState extends State<AddTaskDialog> {
  final _title = TextEditingController();

  @override
  void dispose() {
    _title.dispose();
    super.dispose();
  }

  void _save() => Navigator.of(context).pop(_title.text);

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('New task'),
      content: TextField(
        key: const ValueKey('task_title_field'),
        controller: _title,
        autofocus: true,
        decoration: const InputDecoration(hintText: 'What needs doing?'),
        onSubmitted: (_) => _save(),
      ),
      actions: [
        TextButton(
          key: const ValueKey('cancel_task_button'),
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Cancel'),
        ),
        FilledButton(
          key: const ValueKey('save_task_button'),
          onPressed: _save,
          child: const Text('Save'),
        ),
      ],
    );
  }
}

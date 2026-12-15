import 'package:material_ui/material_ui.dart';

import 'add_task_dialog.dart';
import 'task_store.dart';

class TasksScreen extends StatelessWidget {
  const TasksScreen({
    super.key,
    required this.email,
    required this.store,
    required this.onSignOut,
  });

  final String email;
  final TaskStore store;
  final VoidCallback onSignOut;

  Future<void> _addTask(BuildContext context) async {
    final title = await showDialog<String>(
      context: context,
      builder: (_) => const AddTaskDialog(),
    );
    if (title != null) store.add(title);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Your tasks'),
        actions: [
          IconButton(
            key: const ValueKey('clear_completed_button'),
            tooltip: 'Clear completed',
            icon: const Icon(Icons.done_all),
            onPressed: () => store.clearCompleted(),
          ),
          IconButton(
            key: const ValueKey('sign_out_button'),
            tooltip: 'Sign out',
            icon: const Icon(Icons.logout),
            onPressed: onSignOut,
          ),
        ],
      ),
      body: ListenableBuilder(
        listenable: store,
        builder: (context, _) {
          final tasks = store.tasks;
          if (tasks.isEmpty) {
            return const Center(
              child: Text(
                'Nothing to do. Add a task with +',
                key: ValueKey('empty_state'),
              ),
            );
          }
          return ListView(
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
                child: Text('Signed in as $email'),
              ),
              for (final task in tasks)
                CheckboxListTile(
                  key: ValueKey('task_${task.id}'),
                  value: task.done,
                  controlAffinity: ListTileControlAffinity.leading,
                  onChanged: (_) => store.toggle(task.id),
                  title: Text(
                    task.title,
                    style: task.done
                        ? const TextStyle(
                            decoration: TextDecoration.lineThrough,
                          )
                        : null,
                  ),
                ),
            ],
          );
        },
      ),
      floatingActionButton: FloatingActionButton(
        key: const ValueKey('add_task_button'),
        tooltip: 'Add task',
        onPressed: () => _addTask(context),
        child: const Icon(Icons.add),
      ),
    );
  }
}

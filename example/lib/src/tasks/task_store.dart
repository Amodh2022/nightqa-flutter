import 'package:flutter/foundation.dart';

class Task {
  Task({required this.id, required this.title, this.done = false});

  final int id;
  final String title;
  bool done;
}

/// In-memory tasks. A fresh store per app launch keeps every test independent.
class TaskStore extends ChangeNotifier {
  final List<Task> _tasks = [];
  int _nextId = 1;

  List<Task> get tasks => List.unmodifiable(_tasks);

  void add(String title) {
    final trimmed = title.trim();
    if (trimmed.isEmpty) return;
    _tasks.add(Task(id: _nextId++, title: trimmed));
    notifyListeners();
  }

  void toggle(int id) {
    final task = _tasks.firstWhere((t) => t.id == id);
    task.done = !task.done;
    notifyListeners();
  }

  /// Removes finished tasks and returns how many went.
  int clearCompleted() {
    final before = _tasks.length;
    _tasks.removeWhere((t) => t.done);
    if (_tasks.length != before) notifyListeners();
    return before - _tasks.length;
  }
}

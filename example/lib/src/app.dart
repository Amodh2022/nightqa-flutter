import 'package:material_ui/material_ui.dart';

import 'auth/login_screen.dart';
import 'tasks/task_store.dart';
import 'tasks/tasks_screen.dart';

/// The demo app NightQA tests: sign in, add tasks, tick them off, clear them.
///
/// It is deliberately small, but every screen is real Flutter with real
/// navigation, dialogs and state, so the generated tests exercise the same
/// machinery a production app would.
class NightQADemoApp extends StatefulWidget {
  const NightQADemoApp({super.key});

  @override
  State<NightQADemoApp> createState() => _NightQADemoAppState();
}

class _NightQADemoAppState extends State<NightQADemoApp> {
  final _store = TaskStore();
  String? _email;

  @override
  void dispose() {
    _store.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final email = _email;
    return MaterialApp(
      title: 'NightQA demo',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(colorSchemeSeed: Colors.indigo),
      home: email == null
          ? LoginScreen(onSignedIn: (value) => setState(() => _email = value))
          : TasksScreen(
              email: email,
              store: _store,
              onSignOut: () => setState(() => _email = null),
            ),
    );
  }
}

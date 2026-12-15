import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:nightqa_demo/src/app.dart';
import 'package:nightqa_demo/src/tasks/task_store.dart';

void main() {
  test('TaskStore adds, toggles and clears tasks', () {
    final store = TaskStore();
    store.add('Buy oat milk');
    store.add('  ');
    expect(store.tasks.map((t) => t.title), ['Buy oat milk']);

    store.toggle(store.tasks.single.id);
    expect(store.tasks.single.done, isTrue);

    store.clearCompleted();
    expect(store.tasks, isEmpty);
  });

  testWidgets('a bad email shows an error', (tester) async {
    await tester.pumpWidget(const NightQADemoApp());
    await tester.enterText(
      find.byKey(const ValueKey('email_field')),
      'nope',
    );
    await tester.tap(find.byKey(const ValueKey('login_button')));
    await tester.pump();

    expect(find.text('Enter a valid email address'), findsOneWidget);
    expect(find.text('Your tasks'), findsNothing);
  });

  testWidgets('signing in shows the task list', (tester) async {
    await tester.pumpWidget(const NightQADemoApp());
    await tester.enterText(
      find.byKey(const ValueKey('email_field')),
      'demo@nightqa.dev',
    );
    await tester.enterText(
      find.byKey(const ValueKey('password_field')),
      'hunter22',
    );
    await tester.tap(find.byKey(const ValueKey('login_button')));
    await tester.pumpAndSettle();

    expect(find.text('Your tasks'), findsOneWidget);
    expect(find.byKey(const ValueKey('empty_state')), findsOneWidget);
  });
}

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'api/api_client.dart';
import 'screens/admin/admin_home_screen.dart';
import 'screens/login_screen.dart';
import 'state/auth_provider.dart';

void main() => runApp(const AdminApp());

class AdminApp extends StatelessWidget {
  const AdminApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        Provider<ApiClient>(create: (_) => ApiClient()),
        ChangeNotifierProvider<AuthProvider>(
          create: (ctx) => AuthProvider(ctx.read<ApiClient>())..restoreSession(),
        ),
      ],
      child: MaterialApp(
        title: 'SupportIQ Admin',
        theme: ThemeData(colorSchemeSeed: Colors.teal, useMaterial3: true),
        home: const AdminGate(),
      ),
    );
  }
}

class AdminGate extends StatelessWidget {
  const AdminGate({super.key});

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    if (auth.status == AuthStatus.unknown) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
    if (auth.status == AuthStatus.loggedOut) return const LoginScreen();
    final logout = FloatingActionButton.extended(
      onPressed: () => context.read<AuthProvider>().logout(),
      icon: const Icon(Icons.logout),
      label: const Text('Log out'),
    );
    return Scaffold(
      body: auth.isAdmin
          ? const AdminHomeScreen()
          : const Center(child: Text('This account is not an admin.')),
      floatingActionButton: logout,
    );
  }
}

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../screens/call_screen.dart';
import '../screens/cart_screen.dart';
import '../screens/chat_screen.dart';
import '../screens/product_detail_screen.dart';
import '../screens/orders_screen.dart';
import '../screens/product_list_screen.dart';
import '../state/cart_provider.dart';

final appNavigator = GlobalKey<NavigatorState>();

/// Products currently listed, so "the second one" has a meaning.
List<Map<String, dynamic>> visibleProducts = const [];

/// The product page that is open, so "this" has a meaning.
int? visibleProductId;

Future<void> _onItem(String what, int number) async {
  final nav = appNavigator.currentState!;
  final context = appNavigator.currentContext!;
  final messenger = ScaffoldMessenger.of(context);
  final cart = context.read<CartProvider>();
  final index = number < 0 ? visibleProducts.length - 1 : number - 1;
  if (index < 0 || index >= visibleProducts.length) {
    messenger.showSnackBar(
        const SnackBar(content: Text('Open a product list first')));
    return;
  }
  final p = visibleProducts[index];
  final id = (p['id'] as num).toInt();
  if (what == 'add') {
    final ok = await cart.add(id);
    messenger.showSnackBar(SnackBar(
        content: Text(ok ? 'Added ${p['name']}' : cart.error ?? 'Could not add')));
    if (ok) return;
  }
  // opened, or it needs a size or colour
  nav.push(MaterialPageRoute(
      builder: (_) =>
          ProductDetailScreen(productId: id, title: p['name'] as String?)));
}

void openScreen(Object target) {
  final nav = appNavigator.currentState;
  if (nav == null) return;
  if (target is Map && target['do'] != null) {
    _onItem(target['do'] as String, (target['index'] as num).toInt());
    return;
  }
  if (target == 'back') {
    nav.maybePop();
    return;
  }
  if (target == 'home') {
    nav.popUntil((r) => r.isFirst);
    return;
  }
  final Widget? screen = target is Map<String, dynamic>
      ? ProductListScreen(filter: target)
      : switch (target) {
    'cart' => const CartScreen(),
    'chat' => const ChatScreen(),
    'call' => const CallScreen(),
    'orders' => const OrdersScreen(),
    'products' => const ProductListScreen(),
    _ => null,
  };
  if (screen == null) return;
  // keeps one screen above home, so repeated commands do not pile up
  nav.pushAndRemoveUntil(
      MaterialPageRoute(builder: (_) => screen), (r) => r.isFirst);
}

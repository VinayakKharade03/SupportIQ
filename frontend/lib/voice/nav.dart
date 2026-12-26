import 'package:flutter/material.dart';

import '../screens/cart_screen.dart';
import '../screens/orders_screen.dart';
import '../screens/product_list_screen.dart';

final appNavigator = GlobalKey<NavigatorState>();

void openScreen(Object target) {
  final nav = appNavigator.currentState;
  if (nav == null) return;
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
    'orders' => const OrdersScreen(),
    'products' => const ProductListScreen(),
    _ => null,
  };
  if (screen == null) return;
  // keeps one screen above home, so repeated commands do not pile up
  nav.pushAndRemoveUntil(
      MaterialPageRoute(builder: (_) => screen), (r) => r.isFirst);
}

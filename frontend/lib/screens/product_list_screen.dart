import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

import '../api/api_client.dart';
import '../voice/nav.dart';
import 'product_detail_screen.dart';

class ProductListScreen extends StatefulWidget {
  final Map<String, dynamic>? filter;
  const ProductListScreen({super.key, this.filter});

  @override
  State<ProductListScreen> createState() => _ProductListScreenState();
}

class _ProductListScreenState extends State<ProductListScreen> {
  static const _pageSize = 50;

  final _scroll = ScrollController();
  List<Map<String, dynamic>> _products = [];
  List<Map<String, dynamic>> _groups = [];
  String? _group; // main category, null = all
  String? _category; // subcategory, null = all in the group
  bool _loading = false;
  bool _hasMore = true;
  String? _error;
  String? _query;
  String? _sort;
  int _maxPrice = 0;

  String get _extra {
    final q = _query == null ? '' : '&q=${Uri.encodeQueryComponent(_query!)}';
    final s = _sort == null ? '' : '&sort=$_sort';
    final m = _maxPrice > 0 ? '&max_price=$_maxPrice' : '';
    return '$q$s$m';
  }

  int _request = 0; // ignores replies for an old filter

  @override
  void initState() {
    super.initState();
    final f = widget.filter ?? const {};
    String? text(String key) => (f[key] as String?)?.isEmpty ?? true ? null : f[key] as String;
    _group = text('group');
    _category = text('category');
    _query = text('q');
    _sort = text('sort');
    _maxPrice = (f['max_price'] as num?)?.toInt() ?? 0;
    _scroll.addListener(() {
      if (_scroll.position.extentAfter < 400 && _error == null) _loadMore();
    });
    _reload();
  }

  @override
  void dispose() {
    if (identical(visibleProducts, _products)) visibleProducts = const [];
    _scroll.dispose();
    super.dispose();
  }

  Future<List<Map<String, dynamic>>> _getList(String path) async {
    final res = await http
        .get(Uri.parse('$apiBaseUrl$path'))
        .timeout(const Duration(seconds: 15));
    if (res.statusCode != 200) {
      throw Exception('Server returned ${res.statusCode}');
    }
    return (jsonDecode(res.body) as List<dynamic>).cast<Map<String, dynamic>>();
  }

  Future<void> _reload() {
    _request++;
    setState(() {
      _products = [];
      _loading = false;
      _hasMore = true;
      _error = null;
    });
    return _loadMore();
  }

  Future<void> _loadMore() async {
    if (_loading || !_hasMore) return;
    final request = _request;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      if (_groups.isEmpty) _groups = await _getList('/products/categories');
      final filter = _category != null
          ? '&category=$_category'
          : _group != null
              ? '&group=$_group'
              : '';
      final page = await _getList(
          '/products?limit=$_pageSize&offset=${_products.length}$filter$_extra');
      if (!mounted || request != _request) return;
      setState(() {
        _products = [..._products, ...page];
        _hasMore = page.length == _pageSize;
        _loading = false;
      });
    } catch (e) {
      if (!mounted || request != _request) return;
      setState(() {
        _error = 'Could not load products: $e';
        _loading = false;
      });
    }
  }

  void _select(String? group, String? category) {
    _query = null;
    _maxPrice = 0;
    _group = group;
    _category = category;
    if (_scroll.hasClients) _scroll.jumpTo(0);
    _reload();
  }

  String _money(num v) => 'Rs ${v.toStringAsFixed(0)}';

  Widget _chips(List<Widget> chips) => SizedBox(
        height: 56,
        child: ListView(
          scrollDirection: Axis.horizontal,
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          children: [
            for (final chip in chips)
              Padding(padding: const EdgeInsets.only(right: 8), child: chip),
          ],
        ),
      );

  Widget _chip(String label, bool selected, VoidCallback onTap) => ChoiceChip(
      label: Text(label), selected: selected, onSelected: (_) => onTap());

  Widget _footer() {
    if (_error != null) {
      return Column(children: [
        Text(_error!),
        const SizedBox(height: 8),
        OutlinedButton(onPressed: _loadMore, child: const Text('Retry')),
      ]);
    }
    if (_loading) return const Center(child: CircularProgressIndicator());
    if (_products.isEmpty) return const Center(child: Text('No products here'));
    return const SizedBox.shrink();
  }

  @override
  Widget build(BuildContext context) {
    final children = <Map<String, dynamic>>[
      for (final g in _groups)
        if (g['slug'] == _group)
          ...(g['children'] as List<dynamic>).cast<Map<String, dynamic>>(),
    ];

    visibleProducts = _products;

    return PopScope(
      canPop: _group == null,
      onPopInvokedWithResult: (didPop, result) {
        if (!didPop) _select(_category == null ? null : _group, null);
      },
      child: Scaffold(
        appBar: AppBar(title: const Text('Products')),
        body: Column(
          children: [
            _chips([
              _chip('All', _group == null, () => _select(null, null)),
              for (final g in _groups)
                _chip(g['name'] as String, _group == g['slug'],
                    () => _select(g['slug'] as String, null)),
            ]),
            if (_group != null)
              _chips([
                _chip('All', _category == null, () => _select(_group, null)),
                for (final c in children)
                  _chip(c['name'] as String, _category == c['slug'],
                      () => _select(_group, c['slug'] as String)),
              ]),
            Expanded(
              child: RefreshIndicator(
                onRefresh: _reload,
                child: ListView.builder(
                  controller: _scroll,
                  physics: const AlwaysScrollableScrollPhysics(),
                  padding: const EdgeInsets.all(12),
                  itemCount: _products.length + 1,
                  itemBuilder: (context, i) =>
                      i < _products.length ? _card(_products[i]) : _footer(),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _card(Map<String, dynamic> p) {
    final imageUrl = p['image_url'] as String?;
    final tagline = p['tagline'] as String?;
    final brand = p['brand'] as String?;
    final price = p['price'] as num;
    final mrp = p['mrp'] as num?;
    final stock = (p['stock'] as num?)?.toInt() ?? 0;
    final discount = (mrp != null && mrp > price)
        ? (((mrp - price) / mrp) * 100).round()
        : null;

    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => Navigator.of(context).push(
          MaterialPageRoute(
            builder: (_) => ProductDetailScreen(
              productId: (p['id'] as num).toInt(),
              title: p['name'] as String?,
            ),
          ),
        ),
        child: Padding(
        padding: const EdgeInsets.all(12),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            ClipRRect(
              borderRadius: BorderRadius.circular(8),
              child: SizedBox(
                width: 96,
                height: 96,
                child: imageUrl == null
                    ? Container(
                        color: Colors.grey.shade200,
                        child: const Icon(Icons.shopping_bag_outlined, size: 40),
                      )
                    : Image.network(
                        '$apiBaseUrl$imageUrl',
                        fit: BoxFit.cover,
                        errorBuilder: (_, __, ___) =>
                            const Icon(Icons.broken_image),
                      ),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (brand != null)
                    Text(brand,
                        style: Theme.of(context).textTheme.labelMedium),
                  Text('${p['name']}',
                      style: Theme.of(context).textTheme.titleMedium),
                  if (tagline != null)
                    Text(tagline,
                        maxLines: 2, overflow: TextOverflow.ellipsis),
                  const SizedBox(height: 6),
                  Wrap(
                    crossAxisAlignment: WrapCrossAlignment.center,
                    spacing: 8,
                    children: [
                      Text(_money(price),
                          style: Theme.of(context).textTheme.titleMedium),
                      if (mrp != null && mrp > price)
                        Text(
                          _money(mrp),
                          style: const TextStyle(
                              decoration: TextDecoration.lineThrough,
                              color: Colors.grey),
                        ),
                      if (discount != null)
                        Text('$discount% off',
                            style: TextStyle(color: Colors.green.shade700)),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text(
                    stock > 0 ? 'In stock' : 'Out of stock',
                    style: TextStyle(
                        color: stock > 0
                            ? Colors.green.shade700
                            : Colors.red.shade700),
                  ),
                ],
              ),
            ),
          ],
        ),
        ),
      ),
    );
  }
}

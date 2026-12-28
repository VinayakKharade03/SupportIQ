import 'dart:async';
import 'dart:convert';
import 'dart:io' show File;

import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/foundation.dart' show Uint8List, kIsWeb;
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:path_provider/path_provider.dart';
import 'package:provider/provider.dart';
import 'package:record/record.dart';

import '../api/api_client.dart';
import '../api/voice_reply.dart';
import '../state/auth_provider.dart';
import '../state/cart_provider.dart';
import 'mic_guard.dart';
import 'nav.dart';

class WakeListener extends StatefulWidget {
  final Widget child;
  const WakeListener({super.key, required this.child});

  @override
  State<WakeListener> createState() => _WakeListenerState();
}

class _WakeListenerState extends State<WakeListener> {
  final _rec = AudioRecorder();
  final _player = AudioPlayer();
  final _levels = <double>[]; // recent mic levels, for the noise floor
  bool _enabled = true;
  bool _alive = true;
  DateTime _awakeUntil = DateTime(0);
  DateTime _spokeAt = DateTime(0);
  String _status = '';
  String _caption = '';

  bool get _loggedIn =>
      context.read<AuthProvider>().status == AuthStatus.loggedIn;
  bool get _canListen =>
      _alive && mounted && _enabled && _loggedIn && !MicGuard.busy;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _run());
  }

  @override
  void dispose() {
    _alive = false;
    _rec.dispose();
    _player.dispose();
    super.dispose();
  }

  void _show(String status, [String? caption]) {
    if (!mounted) return;
    setState(() {
      _status = status;
      if (caption != null) _caption = caption;
    });
  }

  Future<void> _run() async {
    while (_alive && mounted) {
      try {
        if (!_canListen || !await _rec.hasPermission()) {
          _show('Mic off', '');
          await Future.delayed(const Duration(seconds: 1));
          continue;
        }
        final awake = DateTime.now().isBefore(_awakeUntil);
        _show(awake ? 'Listening' : 'Say "Hey CARE"', awake ? null : '');
        final wav = await _capture();
        if (wav != null && _canListen) await _respond(wav);
      } catch (e) {
        debugPrint('[WAKE] $e');
        await Future.delayed(const Duration(seconds: 2));
      }
    }
  }

  /// One utterance, or null. The noise floor keeps updating, so there is no
  /// separate calibration pause that could swallow the wake word.
  Future<Uint8List?> _capture() async {
    var path = '';
    if (!kIsWeb) {
      final dir = await getTemporaryDirectory();
      path = '${dir.path}/wake.wav';
    }
    await _rec.start(
        const RecordConfig(
            encoder: AudioEncoder.wav, sampleRate: 16000, numChannels: 1),
        path: path);

    final started = DateTime.now();
    var lastLoud = started;
    var loud = 0;
    var heard = false;
    while (_canListen) {
      await Future.delayed(const Duration(milliseconds: 100));
      final level = (await _rec.getAmplitude()).current;
      final now = DateTime.now();
      final since = now.difference(started);
      if (since < const Duration(milliseconds: 300) || level < -150) continue;

      _levels.add(level);
      if (_levels.length > 60) _levels.removeAt(0);
      final sorted = [..._levels]..sort();
      final threshold =
          (sorted[sorted.length ~/ 5] + 10).clamp(-50.0, -12.0).toDouble();

      if (level > threshold) {
        loud++;
        if (loud >= 2 && !heard) {
          heard = true;
          _spokeAt = now;
        }
        lastLoud = now;
      } else {
        loud = 0;
      }
      if (heard && now.difference(lastLoud) > const Duration(seconds: 1)) break;
      if (!heard && since > const Duration(seconds: 25)) break;
      if (heard && now.difference(_spokeAt) > const Duration(seconds: 15)) break;
    }

    final out = await _rec.stop();
    if (!heard || out == null) return null;
    return kIsWeb
        ? (await http.get(Uri.parse(out))).bodyBytes
        : await File(out).readAsBytes();
  }

  Future<void> _respond(Uint8List wav) async {
    final api = context.read<ApiClient>();
    final cart = context.read<CartProvider>();
    final awake = _spokeAt.isBefore(_awakeUntil);
    var reply = '';
    var sleep = false;

    await for (final ev in voiceReply(api, wav, wake: !awake)) {
      if (!_canListen || ev['ignored'] == true) return;
      if (ev['sleep'] == true) sleep = true;
      final heard = ev['transcript'];
      if (heard is String) {
        final t = heard.trim();
        if (t.startsWith('[') || t.startsWith('(')) return; // noise
        _show('Thinking', 'You: $t');
      } else if (ev['navigate'] != null) {
        openScreen(ev['navigate'] as Object);
      } else if (ev['text'] is String) {
        reply = '$reply ${ev['text']}'.trim();
        _show('Speaking', reply);
        if (ev['audio'] is String) {
          final done = _player.onPlayerComplete.first;
          await _player.play(BytesSource(
              base64Decode(ev['audio'] as String),
              mimeType: 'audio/wav'));
          try {
            await done.timeout(const Duration(seconds: 30));
          } catch (_) {}
        }
      }
    }
    _awakeUntil = sleep ? DateTime(0) : DateTime.now().add(Duration(
            seconds: RegExp(r'(\?|number\.|yes or no\.)$', caseSensitive: false)
                    .hasMatch(reply)
                ? 30
                : 12));
    cart.load();
  }

  @override
  Widget build(BuildContext context) {
    final loggedIn =
        context.watch<AuthProvider>().status == AuthStatus.loggedIn;
    return Stack(
      children: [
        widget.child,
        if (loggedIn)
          Positioned(
            right: 56,
            top: 8,
            child: Material(
              elevation: 4,
              borderRadius: BorderRadius.circular(20),
              child: InkWell(
                borderRadius: BorderRadius.circular(20),
                onTap: () => setState(() => _enabled = !_enabled),
                child: Padding(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 420),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(_enabled ? Icons.mic : Icons.mic_off, size: 18),
                        const SizedBox(width: 6),
                        Flexible(
                          child: Text(
                            _caption.isEmpty ? _status : _caption,
                            maxLines: 8,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
      ],
    );
  }
}

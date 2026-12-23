/// Yaquen engines client for Dart and Flutter.
///
/// Typical Flutter POS use: render a receipt to ESC/POS bytes on the service, then send the bytes to the printer
/// with your Bluetooth or network printer plugin. After activation, [verifyLicence] works offline.
library yaquen_engines;

import 'dart:convert';
import 'dart:typed_data';

import 'package:cryptography/cryptography.dart';
import 'package:http/http.dart' as http;

class YaquenException implements Exception {
  final int status;
  final String code;
  YaquenException(this.status, this.code);
  @override
  String toString() => 'YaquenException($status, $code)';
}

Uint8List _unb64(String s) => base64Url.decode(s.padRight(s.length + (4 - s.length % 4) % 4, '='));

/// Checks a licence with the public key, without network. Returns the payload or throws [YaquenException].
Future<Map<String, dynamic>> verifyLicence(String token, String publicKeyB64, {String? device, DateTime? now}) async {
  final parts = token.trim().split('.');
  if (parts.length != 3 || parts[0] != 'YQ1') throw YaquenException(0, 'licence_malformed');
  final ok = await Ed25519().verify(
    utf8.encode('YQ1.${parts[1]}'),
    signature: Signature(_unb64(parts[2]), publicKey: SimplePublicKey(_unb64(publicKeyB64), type: KeyPairType.ed25519)),
  );
  if (!ok) throw YaquenException(0, 'licence_bad_signature');
  final p = jsonDecode(utf8.decode(_unb64(parts[1]))) as Map<String, dynamic>;
  final t = (now ?? DateTime.now()).millisecondsSinceEpoch / 1000;
  if (t >= (p['exp'] as num)) throw YaquenException(0, 'licence_expired');
  if (p['dev'] != null && device != null && p['dev'] != device) throw YaquenException(0, 'licence_other_device');
  return p;
}

class YaquenClient {
  final String baseUrl;
  String? licenceKey;
  String? session;
  final http.Client _http;

  YaquenClient(String baseUrl, {this.licenceKey, this.session, http.Client? client})
      : baseUrl = baseUrl.replaceAll(RegExp(r'/$'), ''),
        _http = client ?? http.Client();

  Map<String, String> _headers([Map<String, String> extra = const {}]) => {
        ...extra,
        if (licenceKey != null) 'X-Licence-Key': licenceKey! else if (session != null) 'X-Session': session!,
      };

  /// Free hosting sleeps after 15 idle minutes; call this first and show a "waking up" message while it runs.
  Future<bool> wake({int tries = 20, Duration delay = const Duration(seconds: 3)}) async {
    for (var i = 0; i < tries; i++) {
      try {
        final r = await _http.get(Uri.parse('$baseUrl/health')).timeout(const Duration(seconds: 10));
        if (r.statusCode == 200) return true;
      } catch (_) {}
      await Future.delayed(delay);
    }
    return false;
  }

  Future<http.Response> _post(String path, Object body) async {
    final r = await _http.post(Uri.parse('$baseUrl$path'),
        headers: _headers({'Content-Type': 'application/json'}), body: jsonEncode(body));
    if (r.statusCode != 200) {
      String code = 'http_${r.statusCode}';
      try {
        code = (jsonDecode(r.body) as Map)['error'] as String? ?? code;
      } catch (_) {}
      throw YaquenException(r.statusCode, code);
    }
    return r;
  }

  /// Renders a receipt. [receipt] follows the API: {items: [...], width, direction, digits, output, zatca}.
  Future<Uint8List> renderReceipt(Map<String, dynamic> receipt) async => (await _post('/v1/receipt/render', receipt)).bodyBytes;

  Future<Map<String, dynamic>> maskText(String text) async =>
      jsonDecode(utf8.decode((await _post('/v1/pii/mask', {'text': text})).bodyBytes)) as Map<String, dynamic>;

  Future<String> unmaskText(String text, String vault) async =>
      (jsonDecode(utf8.decode((await _post('/v1/pii/unmask', {'text': text, 'vault': vault})).bodyBytes)) as Map)['text'] as String;

  /// Binds the licence to this device for offline use; keep the returned token.
  Future<Map<String, dynamic>> activate(String device) async =>
      jsonDecode((await _post('/v1/licence/activate', {'key': licenceKey, 'device': device})).body) as Map<String, dynamic>;
}

/// Splits bytes for printers that accept small writes (many Bluetooth printers: about 512 bytes).
List<Uint8List> chunks(Uint8List bytes, [int size = 512]) => [
      for (var i = 0; i < bytes.length; i += size) bytes.sublist(i, i + size > bytes.length ? bytes.length : i + size)
    ];

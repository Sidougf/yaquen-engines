import 'dart:io';
import 'dart:typed_data';

import 'package:test/test.dart';
import 'package:yaquen_engines/yaquen_engines.dart';

void main() {
  final pub = Platform.environment['YQ_TEST_PUB'];
  final tok = Platform.environment['YQ_TEST_TOKEN'];

  test('offline licence from the service is accepted', () async {
    final p = await verifyLicence(tok!, pub!, device: 'D1');
    expect(p['eng'], 'receipt');
  }, skip: tok == null);

  test('other device is refused', () async {
    expect(() => verifyLicence(tok!, pub!, device: 'D2'), throwsA(isA<YaquenException>()));
  }, skip: tok == null);

  test('chunks', () {
    expect(chunks(Uint8List(1025)).length, 3);
  });

  final live = Platform.environment['YQ_TEST_URL'];
  test('live receipt and masking', () async {
    final c = YaquenClient(live!, licenceKey: Platform.environment['YQ_TEST_KEY']);
    expect(await c.wake(), true);
    final bytes = await c.renderReceipt({'items': [{'type': 'text', 'text': 'شكرا'}], 'output': 'escpos'});
    expect(bytes.sublist(0, 2), [0x1b, 0x40]);
    final m = await c.maskText('a@b.dz');
    expect(await c.unmaskText(m['text'] as String, m['vault'] as String), 'a@b.dz');
  }, skip: live == null);
}

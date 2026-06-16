"""
CRC 与纠错码工具库 - 自动化测试

覆盖: 空数据、短数据、标准校验值、单错、多错、超过纠错能力、擦除、文件输入、
      管道/stdin、--format 输出、批处理坏文件、JSON 再读取
"""

import unittest
import os
import sys
import json
import tempfile
import zlib
import subprocess
import shutil

from crc32 import crc32, crc32_naive, crc32_fast, crc32_append, crc32_verify
from hamming import (
    hamming_encode, hamming_decode, hamming_encode_bytes,
    hamming_decode_bytes, hamming_blocks_to_hex, hamming_hex_to_blocks, flip_bit
)
from reed_solomon import rs_encode, rs_decode

BASE = os.path.dirname(os.path.abspath(__file__))


class TestCRC32(unittest.TestCase):

    def test_standard_check_value(self):
        self.assertEqual(crc32(b"123456789"), 0xCBF43926)

    def test_matches_zlib(self):
        data = b"Hello, World!"
        self.assertEqual(crc32(data), zlib.crc32(data) & 0xFFFFFFFF)

    def test_empty_data(self):
        result = crc32(b"")
        self.assertEqual(result, zlib.crc32(b"") & 0xFFFFFFFF)

    def test_short_data(self):
        for length in range(1, 10):
            data = bytes(range(length))
            self.assertEqual(crc32(data), zlib.crc32(data) & 0xFFFFFFFF)

    def test_binary_data(self):
        data = bytes(range(256))
        self.assertEqual(crc32(data), zlib.crc32(data) & 0xFFFFFFFF)

    def test_naive_vs_fast(self):
        data = b"Test data for comparison"
        self.assertEqual(crc32(data), crc32_fast(data))

    def test_naive_matches_standard(self):
        data = b"123456789"
        naive = crc32_naive(data)
        standard = crc32(data)
        self.assertEqual(naive, standard)

    def test_append_and_verify(self):
        data = b"Verify me"
        crc_val = crc32(data)
        appended = crc32_append(data, crc_val)
        is_valid, extracted, actual, expected = crc32_verify(appended)
        self.assertTrue(is_valid)
        self.assertEqual(extracted, data)

    def test_verify_detects_error(self):
        data = b"Verify me"
        crc_val = crc32(data)
        appended = bytearray(crc32_append(data, crc_val))
        appended[0] ^= 0x01
        is_valid, _, _, _ = crc32_verify(bytes(appended))
        self.assertFalse(is_valid)

    def test_file_input(self):
        with tempfile.NamedTemporaryFile(delete=False, suffix='.bin') as f:
            f.write(b"File content for CRC32")
            path = f.name
        try:
            with open(path, 'rb') as f:
                data = f.read()
            self.assertEqual(crc32(data), zlib.crc32(data) & 0xFFFFFFFF)
        finally:
            os.unlink(path)


class TestHamming(unittest.TestCase):

    def test_encode_decode_no_error(self):
        data_bits = [1, 0, 1, 1, 0, 0, 1, 0]
        encoded = hamming_encode(data_bits)
        decoded, error_pos, error_type = hamming_decode(encoded.copy())
        self.assertEqual(decoded, data_bits)
        self.assertEqual(error_type, "none")

    def test_empty_data(self):
        data_bits = []
        encoded = hamming_encode(data_bits)
        decoded, _, error_type = hamming_decode(encoded.copy())
        self.assertEqual(decoded, data_bits)
        self.assertEqual(error_type, "none")

    def test_short_data(self):
        for length in range(1, 5):
            data_bits = [1] * length
            encoded = hamming_encode(data_bits)
            decoded, _, error_type = hamming_decode(encoded.copy())
            self.assertEqual(decoded, data_bits)

    def test_single_bit_error_correctable(self):
        data_bits = [1, 0, 1, 1, 0, 0, 1, 0]
        encoded = hamming_encode(data_bits)
        for pos in range(1, len(encoded)):
            corrupted = encoded.copy()
            flip_bit(corrupted, pos)
            decoded, error_pos, error_type = hamming_decode(corrupted)
            self.assertEqual(decoded, data_bits, "Position {} error not corrected".format(pos))
            self.assertEqual(error_type, "correctable")

    def test_overall_parity_bit_error(self):
        data_bits = [1, 0, 1, 1, 0, 0, 1, 0]
        encoded = hamming_encode(data_bits)
        corrupted = encoded.copy()
        flip_bit(corrupted, 0)
        decoded, error_pos, error_type = hamming_decode(corrupted)
        self.assertEqual(decoded, data_bits)
        self.assertEqual(error_type, "parity_bit")

    def test_double_bit_error_detected(self):
        data_bits = [1, 0, 1, 1, 0, 0, 1, 0]
        encoded = hamming_encode(data_bits)
        corrupted = encoded.copy()
        flip_bit(corrupted, 3)
        flip_bit(corrupted, 7)
        decoded, error_pos, error_type = hamming_decode(corrupted)
        self.assertEqual(error_type, "double")
        self.assertNotEqual(decoded, data_bits)

    def test_bytes_encode_decode(self):
        data = b"Hi"
        blocks = hamming_encode_bytes(data)
        decoded, errors = hamming_decode_bytes(blocks)
        self.assertEqual(decoded, data)
        for err in errors:
            self.assertEqual(err['error_type'], "none")

    def test_bytes_single_error_correction(self):
        data = b"AB"
        blocks = hamming_encode_bytes(data)
        flip_bit(blocks[0], 5)
        decoded, errors = hamming_decode_bytes(blocks)
        self.assertEqual(decoded, data)
        self.assertEqual(errors[0]['error_type'], "correctable")

    def test_bytes_double_error_detection(self):
        data = b"AB"
        blocks = hamming_encode_bytes(data)
        flip_bit(blocks[0], 3)
        flip_bit(blocks[0], 7)
        decoded, errors = hamming_decode_bytes(blocks)
        self.assertEqual(errors[0]['error_type'], "double")


class TestReedSolomon(unittest.TestCase):

    def test_encode_decode_no_error(self):
        data = b"Hello RS!"
        nsym = 6
        encoded = rs_encode(data, nsym)
        decoded, info = rs_decode(encoded, nsym)
        self.assertEqual(decoded, data)
        self.assertFalse(info['has_error'])
        self.assertFalse(info['failed'])

    def test_empty_data(self):
        data = b""
        nsym = 4
        encoded = rs_encode(data, nsym)
        decoded, info = rs_decode(encoded, nsym)
        self.assertEqual(decoded, data)

    def test_short_data(self):
        for length in range(1, 5):
            data = bytes(range(length))
            nsym = 4
            encoded = rs_encode(data, nsym)
            decoded, info = rs_decode(encoded, nsym)
            self.assertEqual(decoded, data)

    def test_single_symbol_error(self):
        data = b"Test data"
        nsym = 4
        encoded = bytearray(rs_encode(data, nsym))
        encoded[2] ^= 0x5A
        decoded, info = rs_decode(bytes(encoded), nsym)
        self.assertEqual(decoded, data)
        self.assertFalse(info['failed'])

    def test_max_correctable_errors(self):
        data = bytes(range(10))
        nsym = 6
        t = nsym // 2
        encoded = bytearray(rs_encode(data, nsym))
        for i in range(t):
            encoded[i * 2] ^= (i + 1) * 0x11
        decoded, info = rs_decode(bytes(encoded), nsym)
        self.assertEqual(decoded, data)
        self.assertFalse(info['failed'])

    def test_exceeds_error_capability(self):
        data = bytes(range(10))
        nsym = 4
        encoded = bytearray(rs_encode(data, nsym))
        encoded[0] ^= 0x11
        encoded[1] ^= 0x22
        encoded[2] ^= 0x33
        decoded, info = rs_decode(bytes(encoded), nsym)
        self.assertTrue(info['failed'])
        self.assertNotEqual(decoded, data)

    def test_erasure_only(self):
        data = b"Erase test"
        nsym = 6
        encoded = bytearray(rs_encode(data, nsym))
        erase_positions = [0, 2, 4, 1, 3, 5]
        for pos in erase_positions:
            encoded[pos] = 0
        decoded, info = rs_decode(bytes(encoded), nsym, erase_pos=erase_positions)
        self.assertEqual(decoded, data)
        self.assertFalse(info['failed'])

    def test_erasure_plus_error(self):
        data = b"Mix test!"
        nsym = 6
        encoded = bytearray(rs_encode(data, nsym))
        erase_positions = [0, 3]
        for pos in erase_positions:
            encoded[pos] = 0
        encoded[5] ^= 0xFF
        decoded, info = rs_decode(bytes(encoded), nsym, erase_pos=erase_positions)
        self.assertEqual(decoded, data)
        self.assertFalse(info['failed'])

    def test_too_many_erasures(self):
        data = b"Too many"
        nsym = 4
        encoded = bytearray(rs_encode(data, nsym))
        erase_positions = [0, 1, 2, 3, 4]
        for pos in erase_positions:
            encoded[pos] = 0
        decoded, info = rs_decode(bytes(encoded), nsym, erase_pos=erase_positions)
        self.assertTrue(info['failed'])

    def test_file_input(self):
        with tempfile.NamedTemporaryFile(delete=False, suffix='.bin') as f:
            f.write(bytes(range(50)))
            path = f.name
        try:
            with open(path, 'rb') as f:
                data = f.read()
            nsym = 8
            encoded = rs_encode(data, nsym)
            encoded = bytearray(encoded)
            encoded[5] ^= 0xAB
            encoded[10] ^= 0xCD
            encoded[15] ^= 0xEF
            decoded, info = rs_decode(bytes(encoded), nsym)
            self.assertEqual(decoded, data)
            self.assertFalse(info['failed'])
        finally:
            os.unlink(path)


class TestStandardConsistency(unittest.TestCase):

    def test_naive_crc_matches_standard(self):
        self.assertEqual(crc32_naive(b"123456789"), 0xCBF43926)

    def test_naive_crc_matches_fast(self):
        for data in [b"", b"A", b"Hello", b"\x00\xff" * 100, b"123456789"]:
            self.assertEqual(crc32_naive(data), crc32(data))

    def test_naive_crc_matches_zlib(self):
        for data in [b"", b"A", b"Hello", b"binary\x00\x01\x02"]:
            self.assertEqual(crc32_naive(data), zlib.crc32(data) & 0xFFFFFFFF)


class TestHammingRoundTrip(unittest.TestCase):

    def test_hamming_hex_roundtrip(self):
        for data in [b"", b"A", b"Hi", b"Hello World", bytes(range(256))]:
            blocks = hamming_encode_bytes(data)
            hex_str = hamming_blocks_to_hex(blocks)
            restored_blocks = hamming_hex_to_blocks(hex_str)
            decoded, errors = hamming_decode_bytes(restored_blocks)
            self.assertEqual(decoded, data, "Failed for input length {}".format(len(data)))
            for err in errors:
                self.assertEqual(err['error_type'], 'none')

    def test_hamming_cli_encode_decode_roundtrip(self):
        work = tempfile.mkdtemp()
        try:
            enc_hex = os.path.join(work, 'ham.hex')
            out_bin = os.path.join(work, 'out.bin')
            subprocess.run(
                [sys.executable, 'cli.py', 'hamming', 'encode', '--text', 'RoundTrip Test!', '--out', enc_hex],
                cwd=BASE, capture_output=True, check=True
            )
            subprocess.run(
                [sys.executable, 'cli.py', 'hamming', 'decode', '--file', enc_hex, '--out', out_bin],
                cwd=BASE, capture_output=True, check=True
            )
            with open(out_bin, 'rb') as f:
                recovered = f.read()
            self.assertEqual(recovered, b'RoundTrip Test!')
        finally:
            shutil.rmtree(work, ignore_errors=True)


class TestBatchMode(unittest.TestCase):

    def _make_files(self):
        d = tempfile.mkdtemp()
        for i, content in enumerate([b'alpha', b'beta beta', b'gamma gamma gamma']):
            with open(os.path.join(d, 'f{}.bin'.format(i)), 'wb') as f:
                f.write(content)
        return d

    def test_batch_crc_json(self):
        work = self._make_files()
        try:
            out_file = os.path.join(work, 'result.json')
            r = subprocess.run(
                [sys.executable, 'cli.py', 'batch', 'crc32',
                 '--files', os.path.join(work, 'f0.bin'),
                 os.path.join(work, 'f1.bin'), os.path.join(work, 'f2.bin'),
                 '--format', 'json', '--out', out_file],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(out_file, encoding='utf-8') as f:
                data = json.load(f)
            self.assertEqual(len(data), 3)
            for entry in data:
                self.assertIn('crc32', entry)
                self.assertIn('algorithm', entry)
                self.assertEqual(entry['algorithm'], 'crc32')
                self.assertTrue(entry['success'])
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_batch_crc_csv(self):
        work = self._make_files()
        try:
            out_file = os.path.join(work, 'result.csv')
            r = subprocess.run(
                [sys.executable, 'cli.py', 'batch', 'crc32',
                 '--dir', work, '--format', 'csv', '--out', out_file],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(out_file, encoding='utf-8') as f:
                content = f.read()
            self.assertIn('path', content)
            self.assertIn('crc32', content)
            self.assertIn('algorithm', content)
            self.assertIn('success', content)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_batch_relative_paths(self):
        work = self._make_files()
        try:
            r = subprocess.run(
                [sys.executable, 'cli.py', 'batch', 'crc32',
                 '--dir', work, '--format', 'json'],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            data = json.loads(r.stdout)
            for entry in data:
                self.assertFalse(os.path.isabs(entry['path']),
                                 "path should be relative, got: {}".format(entry['path']))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_batch_skips_result_file(self):
        work = self._make_files()
        try:
            out_file = os.path.join(work, 'result.json')
            r = subprocess.run(
                [sys.executable, 'cli.py', 'batch', 'crc32',
                 '--dir', work, '--format', 'json', '--out', out_file],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(out_file, encoding='utf-8') as f:
                data = json.load(f)
            for entry in data:
                self.assertNotIn('result.json', entry['path'])
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_batch_bad_file_continues(self):
        work = tempfile.mkdtemp()
        try:
            good = os.path.join(work, 'good.bin')
            with open(good, 'wb') as f:
                f.write(b'valid data')
            bad = os.path.join(work, 'bad.bin')
            with open(bad, 'w', encoding='utf-8') as f:
                f.write('not binary data for testing')
            out_file = os.path.join(work, 'result.json')
            r = subprocess.run(
                [sys.executable, 'cli.py', 'batch', 'crc32',
                 '--files', good, bad, '--format', 'json', '--out', out_file],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(out_file, encoding='utf-8') as f:
                data = json.load(f)
            self.assertEqual(len(data), 2)
            successes = [e for e in data if e['success']]
            failures = [e for e in data if not e['success']]
            self.assertGreaterEqual(len(successes), 1)
        finally:
            shutil.rmtree(work, ignore_errors=True)


class TestRSFileErasure(unittest.TestCase):

    def test_rs_decode_with_erasure_file(self):
        work = tempfile.mkdtemp()
        try:
            data_file = os.path.join(work, 'original.bin')
            with open(data_file, 'wb') as f:
                f.write(b'Payload for RS erase-file test!')
            encoded = os.path.join(work, 'encoded.rs6')
            erased_pos_file = os.path.join(work, 'erasures.txt')
            recovered = os.path.join(work, 'recovered.bin')

            subprocess.run(
                [sys.executable, 'cli.py', 'rs', 'encode', '--file', data_file,
                 '--nsym', '6', '--out', encoded],
                cwd=BASE, capture_output=True, check=True
            )
            with open(encoded, 'rb') as f:
                buf = bytearray(f.read())
            buf[0] = 0
            buf[3] = 0
            with open(encoded, 'wb') as f:
                f.write(bytes(buf))
            with open(erased_pos_file, 'w', encoding='utf-8') as f:
                f.write("0\n3\n")
            r = subprocess.run(
                [sys.executable, 'cli.py', 'rs', 'decode', '--file', encoded, '--nsym', '6',
                 '--erase-file', erased_pos_file, '--out', recovered],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(os.path.exists(recovered))
            with open(recovered, 'rb') as f:
                self.assertEqual(f.read(), b'Payload for RS erase-file test!')
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_rs_decode_failure_does_not_overwrite(self):
        work = tempfile.mkdtemp()
        try:
            encoded = os.path.join(work, 'broken.rs4')
            with open(encoded, 'wb') as f:
                f.write(rs_encode(b'short', 4))
            bad = bytearray(open(encoded, 'rb').read())
            for i in range(min(5, len(bad))):
                bad[i] ^= 0xFF
            with open(encoded, 'wb') as f:
                f.write(bytes(bad))
            out = os.path.join(work, 'never_written.bin')
            r = subprocess.run(
                [sys.executable, 'cli.py', 'rs', 'decode', '--file', encoded, '--nsym', '4', '--out', out],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertFalse(os.path.exists(out), "Failed decode should not write output file")
            combined = r.stdout + r.stderr
            self.assertTrue('[WARN]' in combined or 'not writing' in combined.lower(),
                            "Should warn about not writing, got: " + combined)
        finally:
            shutil.rmtree(work, ignore_errors=True)


class TestPipelineAndFormat(unittest.TestCase):

    def test_crc32_stdin_pipe(self):
        r = subprocess.run(
            [sys.executable, 'cli.py', 'crc32', '--format', 'hex'],
            input=b'123456789', capture_output=True, cwd=BASE
        )
        self.assertEqual(r.returncode, 0)
        self.assertIn(b'CBF43926', r.stdout)

    def test_crc32_empty_text_hex(self):
        r = subprocess.run(
            [sys.executable, 'cli.py', 'crc32', '--text', '', '--format', 'hex'],
            capture_output=True, text=True, cwd=BASE
        )
        self.assertEqual(r.returncode, 0)
        self.assertIn('00000000', r.stdout)

    def test_crc32_json_output(self):
        r = subprocess.run(
            [sys.executable, 'cli.py', 'crc32', '--text', 'test', '--format', 'json'],
            capture_output=True, text=True, cwd=BASE
        )
        self.assertEqual(r.returncode, 0)
        data = json.loads(r.stdout)
        self.assertEqual(data['algorithm'], 'crc32')
        self.assertIn('crc32', data)
        self.assertTrue(data['consistent'])

    def test_crc32_json_reread(self):
        work = tempfile.mkdtemp()
        try:
            out = os.path.join(work, 'crc.json')
            subprocess.run(
                [sys.executable, 'cli.py', 'crc32', '--text', 'hello', '--format', 'json', '--out', out],
                cwd=BASE, capture_output=True, check=True
            )
            with open(out, encoding='utf-8') as f:
                data = json.load(f)
            self.assertIn('crc32', data)
            crc_from_json = int(data['crc32_int'])
            self.assertEqual(crc_from_json, crc32(b'hello'))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_hamming_encode_hex_format(self):
        r = subprocess.run(
            [sys.executable, 'cli.py', 'hamming', 'encode', '--text', 'A', '--format', 'hex'],
            capture_output=True, text=True, cwd=BASE
        )
        self.assertEqual(r.returncode, 0)
        hex_out = r.stdout.strip()
        bytes.fromhex(hex_out)

    def test_hamming_decode_text_arg(self):
        enc_r = subprocess.run(
            [sys.executable, 'cli.py', 'hamming', 'encode', '--text', 'Hi', '--format', 'hex'],
            capture_output=True, text=True, cwd=BASE
        )
        hex_str = enc_r.stdout.strip()
        dec_r = subprocess.run(
            [sys.executable, 'cli.py', 'hamming', 'decode', '--text', hex_str, '--format', 'hex'],
            capture_output=True, text=True, cwd=BASE
        )
        self.assertEqual(dec_r.returncode, 0)
        self.assertEqual(dec_r.stdout.strip(), b'Hi'.hex())

    def test_hamming_json_output(self):
        r = subprocess.run(
            [sys.executable, 'cli.py', 'hamming', 'encode', '--text', 'X', '--format', 'json'],
            capture_output=True, text=True, cwd=BASE
        )
        self.assertEqual(r.returncode, 0)
        data = json.loads(r.stdout)
        self.assertEqual(data['algorithm'], 'hamming_encode')
        self.assertIn('encoded_hex', data)

    def test_rs_encode_hex_format(self):
        r = subprocess.run(
            [sys.executable, 'cli.py', 'rs', 'encode', '--text', 'AB', '--nsym', '4', '--format', 'hex'],
            capture_output=True, text=True, cwd=BASE
        )
        self.assertEqual(r.returncode, 0)
        hex_out = r.stdout.strip()
        bytes.fromhex(hex_out)

    def test_rs_decode_text_arg(self):
        enc_r = subprocess.run(
            [sys.executable, 'cli.py', 'rs', 'encode', '--text', 'Hi', '--nsym', '4', '--format', 'hex'],
            capture_output=True, text=True, cwd=BASE
        )
        hex_str = enc_r.stdout.strip()
        dec_r = subprocess.run(
            [sys.executable, 'cli.py', 'rs', 'decode', '--text', hex_str, '--nsym', '4', '--format', 'hex'],
            capture_output=True, text=True, cwd=BASE
        )
        self.assertEqual(dec_r.returncode, 0)
        self.assertEqual(dec_r.stdout.strip(), b'Hi'.hex())

    def test_rs_json_reread(self):
        work = tempfile.mkdtemp()
        try:
            out = os.path.join(work, 'rs.json')
            subprocess.run(
                [sys.executable, 'cli.py', 'rs', 'encode', '--text', 'data', '--nsym', '4',
                 '--format', 'json', '--out', out],
                cwd=BASE, capture_output=True, check=True
            )
            with open(out, encoding='utf-8') as f:
                data = json.load(f)
            self.assertEqual(data['algorithm'], 'rs_encode')
            self.assertIn('encoded_hex', data)
            recovered, info = rs_decode(bytes.fromhex(data['encoded_hex']), 4)
            self.assertEqual(recovered, b'data')
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_crc32_binary_format(self):
        r = subprocess.run(
            [sys.executable, 'cli.py', 'crc32', '--text', '123456789', '--format', 'binary'],
            capture_output=True, cwd=BASE
        )
        self.assertEqual(r.returncode, 0)
        self.assertEqual(len(r.stdout), 4)
        val = int.from_bytes(r.stdout, 'big')
        self.assertEqual(val, 0xCBF43926)

    def test_hamming_encode_decode_text_roundtrip(self):
        enc = subprocess.run(
            [sys.executable, 'cli.py', 'hamming', 'encode', '--text', 'Test!', '--format', 'hex'],
            capture_output=True, text=True, cwd=BASE
        )
        hex_str = enc.stdout.strip()
        dec = subprocess.run(
            [sys.executable, 'cli.py', 'hamming', 'decode', '--text', hex_str, '--format', 'json'],
            capture_output=True, text=True, cwd=BASE
        )
        data = json.loads(dec.stdout)
        self.assertEqual(data['recovered_text'], 'Test!')
        self.assertFalse(data['has_uncorrectable'])


class TestPipelineChaining(unittest.TestCase):

    def test_hamming_pipe_encode_decode(self):
        enc = subprocess.run(
            [sys.executable, 'cli.py', 'hamming', 'encode', '--text', 'Pipeline!', '--format', 'hex'],
            capture_output=True, text=True, cwd=BASE
        )
        self.assertEqual(enc.returncode, 0)
        hex_str = enc.stdout.strip()
        dec = subprocess.run(
            [sys.executable, 'cli.py', 'hamming', 'decode', '--format', 'hex'],
            input=hex_str, capture_output=True, text=True, cwd=BASE
        )
        self.assertEqual(dec.returncode, 0)
        self.assertEqual(dec.stdout.strip(), b'Pipeline!'.hex())

    def test_rs_pipe_encode_decode(self):
        enc = subprocess.run(
            [sys.executable, 'cli.py', 'rs', 'encode', '--text', 'PipeRS', '--nsym', '4', '--format', 'hex'],
            capture_output=True, text=True, cwd=BASE
        )
        self.assertEqual(enc.returncode, 0)
        hex_str = enc.stdout.strip()
        dec = subprocess.run(
            [sys.executable, 'cli.py', 'rs', 'decode', '--nsym', '4', '--format', 'hex'],
            input=hex_str, capture_output=True, text=True, cwd=BASE
        )
        self.assertEqual(dec.returncode, 0)
        self.assertEqual(dec.stdout.strip(), b'PipeRS'.hex())

    def test_hamming_pipe_json_roundtrip(self):
        enc = subprocess.run(
            [sys.executable, 'cli.py', 'hamming', 'encode', '--text', 'JSON pipe', '--format', 'json'],
            capture_output=True, text=True, cwd=BASE
        )
        data = json.loads(enc.stdout)
        hex_str = data['encoded_hex']
        dec = subprocess.run(
            [sys.executable, 'cli.py', 'hamming', 'decode', '--format', 'json'],
            input=hex_str, capture_output=True, text=True, cwd=BASE
        )
        dec_data = json.loads(dec.stdout)
        self.assertEqual(dec_data['recovered_text'], 'JSON pipe')
        self.assertFalse(dec_data['has_uncorrectable'])


class TestBatchOutputDir(unittest.TestCase):

    def _make_files(self):
        d = tempfile.mkdtemp()
        sub = os.path.join(d, 'sub')
        os.makedirs(sub)
        with open(os.path.join(d, 'a.bin'), 'wb') as f:
            f.write(b'alpha content')
        with open(os.path.join(sub, 'b.bin'), 'wb') as f:
            f.write(b'beta content')
        return d

    def test_batch_hamming_output_dir(self):
        work = self._make_files()
        try:
            out_dir = os.path.join(work, 'encoded')
            summary = os.path.join(work, 'summary.json')
            r = subprocess.run(
                [sys.executable, 'cli.py', 'batch', 'hamming',
                 '--dir', work, '--recursive',
                 '--output-dir', out_dir,
                 '--format', 'json', '--out', summary],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(os.path.exists(os.path.join(out_dir, 'a.bin.ham')))
            self.assertTrue(os.path.exists(os.path.join(out_dir, 'sub', 'b.bin.ham')))
            with open(summary, encoding='utf-8') as f:
                data = json.load(f)
            self.assertGreaterEqual(len(data), 2)
            ok_entries = [e for e in data if e['success']]
            for e in ok_entries:
                self.assertTrue(e['output_file'],
                                "output_file should not be empty: {}".format(e))
                self.assertTrue(os.path.exists(e['output_file']),
                                "output file should exist: {}".format(e['output_file']))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_batch_rs_output_dir(self):
        work = self._make_files()
        try:
            out_dir = os.path.join(work, 'rs_out')
            r = subprocess.run(
                [sys.executable, 'cli.py', 'batch', 'rs',
                 '--dir', work, '--recursive', '--nsym', '6',
                 '--output-dir', out_dir,
                 '--format', 'text'],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(os.path.exists(os.path.join(out_dir, 'a.bin.rs6')))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_batch_missing_files_reported(self):
        work = tempfile.mkdtemp()
        try:
            good = os.path.join(work, 'good.bin')
            with open(good, 'wb') as f:
                f.write(b'ok')
            r = subprocess.run(
                [sys.executable, 'cli.py', 'batch', 'crc32',
                 '--files', good, 'does_not_exist.bin',
                 '--format', 'json'],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            data = json.loads(r.stdout)
            self.assertEqual(len(data), 2)
            successes = [e for e in data if e['success']]
            failures = [e for e in data if not e['success']]
            self.assertEqual(len(successes), 1)
            self.assertEqual(len(failures), 1)
            self.assertIn('File not found', failures[0]['error'])
            self.assertIn('does_not_exist', failures[0]['path'])
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_batch_output_file_skips_output_dir(self):
        work = self._make_files()
        try:
            out_dir = os.path.join(work, 'out_ham')
            r1 = subprocess.run(
                [sys.executable, 'cli.py', 'batch', 'hamming',
                 '--dir', work, '--recursive',
                 '--output-dir', out_dir, '--format', 'json'],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r1.returncode, 0, r1.stderr)
            first_count = len(json.loads(r1.stdout))
            r2 = subprocess.run(
                [sys.executable, 'cli.py', 'batch', 'hamming',
                 '--dir', work, '--recursive',
                 '--output-dir', out_dir, '--format', 'json'],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r2.returncode, 0, r2.stderr)
            second_count = len(json.loads(r2.stdout))
            self.assertEqual(first_count, second_count,
                             "Second run should not pick up output dir files")
        finally:
            shutil.rmtree(work, ignore_errors=True)


class TestManifest(unittest.TestCase):

    def _make_files(self):
        d = tempfile.mkdtemp()
        sub = os.path.join(d, 'subdir')
        os.makedirs(sub)
        with open(os.path.join(d, 'file1.bin'), 'wb') as f:
            f.write(b'first file content')
        with open(os.path.join(sub, 'file2.bin'), 'wb') as f:
            f.write(b'second file content')
        return d

    def test_manifest_generate_crc32(self):
        work = self._make_files()
        try:
            man_file = os.path.join(work, 'manifest.json')
            r = subprocess.run(
                [sys.executable, 'cli.py', 'manifest', 'generate',
                 '--dir', work, '--algorithm', 'crc32',
                 '--recursive', '--out', man_file],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(man_file, encoding='utf-8') as f:
                m = json.load(f)
            self.assertEqual(m['algorithm'], 'crc32')
            self.assertEqual(m['entry_count'], 2)
            self.assertEqual(len(m['entries']), 2)
            for e in m['entries']:
                self.assertIn('crc32', e)
                self.assertIn('path', e)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_manifest_verify_unchanged(self):
        work = self._make_files()
        try:
            man_file = os.path.join(work, 'manifest.json')
            subprocess.run(
                [sys.executable, 'cli.py', 'manifest', 'generate',
                 '--dir', work, '--algorithm', 'crc32',
                 '--recursive', '--out', man_file],
                cwd=BASE, capture_output=True, check=True
            )
            r = subprocess.run(
                [sys.executable, 'cli.py', 'manifest', 'verify',
                 '--manifest', man_file, '--format', 'json'],
                cwd=BASE, capture_output=True, text=True
            )
            data = json.loads(r.stdout)
            self.assertEqual(data['summary']['unchanged'], 2)
            self.assertEqual(data['summary']['changed'], 0)
            self.assertEqual(data['summary']['missing'], 0)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_manifest_verify_changed(self):
        work = self._make_files()
        try:
            man_file = os.path.join(work, 'manifest.json')
            subprocess.run(
                [sys.executable, 'cli.py', 'manifest', 'generate',
                 '--dir', work, '--algorithm', 'crc32',
                 '--recursive', '--out', man_file],
                cwd=BASE, capture_output=True, check=True
            )
            with open(os.path.join(work, 'file1.bin'), 'ab') as f:
                f.write(b' modified!')
            r = subprocess.run(
                [sys.executable, 'cli.py', 'manifest', 'verify',
                 '--manifest', man_file, '--format', 'json'],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 2)
            data = json.loads(r.stdout)
            self.assertEqual(data['summary']['changed'], 1)
            self.assertEqual(data['summary']['unchanged'], 1)
            changed_items = [x for x in data['results'] if x['status'] == 'changed']
            self.assertEqual(len(changed_items), 1)
            self.assertIn('file1.bin', changed_items[0]['path'])
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_manifest_verify_missing(self):
        work = self._make_files()
        try:
            man_file = os.path.join(work, 'manifest.json')
            subprocess.run(
                [sys.executable, 'cli.py', 'manifest', 'generate',
                 '--dir', work, '--algorithm', 'crc32',
                 '--recursive', '--out', man_file],
                cwd=BASE, capture_output=True, check=True
            )
            os.unlink(os.path.join(work, 'file1.bin'))
            r = subprocess.run(
                [sys.executable, 'cli.py', 'manifest', 'verify',
                 '--manifest', man_file, '--format', 'json'],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 2)
            data = json.loads(r.stdout)
            self.assertEqual(data['summary']['missing'], 1)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_manifest_verify_added(self):
        work = self._make_files()
        try:
            man_file = os.path.join(work, 'manifest.json')
            subprocess.run(
                [sys.executable, 'cli.py', 'manifest', 'generate',
                 '--dir', work, '--algorithm', 'crc32',
                 '--recursive', '--out', man_file],
                cwd=BASE, capture_output=True, check=True
            )
            with open(os.path.join(work, 'newfile.bin'), 'wb') as f:
                f.write(b'brand new')
            r = subprocess.run(
                [sys.executable, 'cli.py', 'manifest', 'verify',
                 '--manifest', man_file, '--format', 'json'],
                cwd=BASE, capture_output=True, text=True
            )
            data = json.loads(r.stdout)
            self.assertEqual(data['summary']['added'], 1)
            added = [x for x in data['results'] if x['status'] == 'added']
            self.assertIn('newfile.bin', added[0]['path'])
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_manifest_hamming_algorithm(self):
        work = self._make_files()
        try:
            man_file = os.path.join(work, 'man_ham.json')
            r = subprocess.run(
                [sys.executable, 'cli.py', 'manifest', 'generate',
                 '--dir', work, '--algorithm', 'hamming',
                 '--recursive', '--out', man_file],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(man_file, encoding='utf-8') as f:
                m = json.load(f)
            self.assertEqual(m['algorithm'], 'hamming')
            for e in m['entries']:
                self.assertIn('hamming_hex', e)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_manifest_text_output(self):
        work = self._make_files()
        try:
            man_file = os.path.join(work, 'manifest.json')
            subprocess.run(
                [sys.executable, 'cli.py', 'manifest', 'generate',
                 '--dir', work, '--algorithm', 'crc32',
                 '--recursive', '--out', man_file],
                cwd=BASE, capture_output=True, check=True
            )
            r = subprocess.run(
                [sys.executable, 'cli.py', 'manifest', 'verify',
                 '--manifest', man_file, '--format', 'text'],
                cwd=BASE, capture_output=True, text=True
            )
            self.assertIn('[OK]', r.stdout)
            self.assertIn('Unchanged: 2', r.stdout)
        finally:
            shutil.rmtree(work, ignore_errors=True)


class TestCLIIntegration(unittest.TestCase):

    def test_crc32_cli_text(self):
        r = subprocess.run(
            [sys.executable, 'cli.py', 'crc32', '--text', '123456789'],
            capture_output=True, text=True, cwd=BASE
        )
        self.assertIn('0xCBF43926', r.stdout)

    def test_crc32_cli_hex(self):
        hex_str = b'123456789'.hex()
        r = subprocess.run(
            [sys.executable, 'cli.py', 'crc32', '--hex', hex_str],
            capture_output=True, text=True, cwd=BASE
        )
        self.assertIn('0xCBF43926', r.stdout)

    def test_hamming_encode_cli(self):
        r = subprocess.run(
            [sys.executable, 'cli.py', 'hamming', 'encode', '--text', 'A'],
            capture_output=True, text=True, cwd=BASE
        )
        self.assertIn('Blk', r.stdout)

    def test_rs_encode_cli(self):
        r = subprocess.run(
            [sys.executable, 'cli.py', 'rs', 'encode', '--text', 'Hi', '--nsym', '4'],
            capture_output=True, text=True, cwd=BASE
        )
        self.assertIn('NSym', r.stdout)


if __name__ == '__main__':
    unittest.main()

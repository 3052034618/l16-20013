"""
CRC 与纠错码工具库 - 自动化测试

覆盖: 空数据、短数据、标准校验值、单错、多错、超过纠错能力、擦除、文件输入
"""

import unittest
import os
import sys
import tempfile
import zlib

from crc32 import crc32, crc32_naive, crc32_fast, crc32_append, crc32_verify
from hamming import (
    hamming_encode, hamming_decode, hamming_encode_bytes,
    hamming_decode_bytes, flip_bit
)
from reed_solomon import rs_encode, rs_decode


class TestCRC32(unittest.TestCase):

    def test_standard_check_value(self):
        self.assertEqual(crc32(b"123456789"), 0xCBF43926)

    def test_matches_zlib(self):
        data = b"Hello, World!"
        self.assertEqual(crc32(data), zlib.crc32(data) & 0xFFFFFFFF)

    def test_empty_data(self):
        result = crc32(b"")
        self.assertEqual(result, crc32(b""))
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

    def test_naive_is_not_standard(self):
        data = b"123456789"
        naive = crc32_naive(data)
        standard = crc32(data)
        self.assertNotEqual(naive, standard)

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
            self.assertEqual(decoded, data_bits, f"Position {pos} error not corrected")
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

    def test_double_bit_error_all_pairs(self):
        data_bits = [1, 0, 1, 1, 0, 0, 1, 0]
        encoded = hamming_encode(data_bits)

        for i in range(1, len(encoded)):
            for j in range(i + 1, len(encoded)):
                corrupted = encoded.copy()
                flip_bit(corrupted, i)
                flip_bit(corrupted, j)
                _, _, error_type = hamming_decode(corrupted)
                self.assertEqual(error_type, "double",
                                 f"Positions {i},{j} not detected as double error")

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
        self.assertIn(2, info['error_positions'])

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
        self.assertNotEqual(info['failure_reason'], '')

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
        self.assertIn("擦除数", info['failure_reason'])

    def test_failure_reason_clear(self):
        data = bytes(range(8))
        nsym = 4

        encoded = bytearray(rs_encode(data, nsym))
        for i in range(4):
            encoded[i] ^= (i + 1) * 17

        decoded, info = rs_decode(bytes(encoded), nsym)
        self.assertTrue(info['failed'])
        self.assertTrue(len(info['failure_reason']) > 0)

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


class TestCLIIntegration(unittest.TestCase):

    def test_crc32_cli_text(self):
        import subprocess
        result = subprocess.run(
            [sys.executable, 'cli.py', 'crc32', '--text', '123456789'],
            capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(__file__))
        )
        self.assertIn('0xCBF43926', result.stdout)

    def test_crc32_cli_hex(self):
        import subprocess
        hex_str = b'123456789'.hex()
        result = subprocess.run(
            [sys.executable, 'cli.py', 'crc32', '--hex', hex_str],
            capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(__file__))
        )
        self.assertIn('0xCBF43926', result.stdout)

    def test_hamming_encode_cli(self):
        import subprocess
        result = subprocess.run(
            [sys.executable, 'cli.py', 'hamming', 'encode', '--text', 'A'],
            capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(__file__))
        )
        self.assertIn('块0', result.stdout)

    def test_rs_encode_cli(self):
        import subprocess
        result = subprocess.run(
            [sys.executable, 'cli.py', 'rs', 'encode', '--text', 'Hi', '--nsym', '4'],
            capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(__file__))
        )
        self.assertIn('校验符号数: 4', result.stdout)


if __name__ == '__main__':
    import sys
    unittest.main()

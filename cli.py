"""
CRC 与纠错码工具库 - 命令行入口

管道风格: 所有命令均可从 stdin 读入、输出到 stdout。
用 --format 控制输出: text(默认) / hex / binary / json

用法:
  echo -n "hello" | python cli.py crc32
  python cli.py crc32 --text "123456789" --format json
  python cli.py hamming encode --text "Hi" --format hex
  python cli.py hamming decode --text <hex_string>
  python cli.py rs encode --text "Hello" --nsym 6 --format binary --out encoded.bin
  python cli.py rs decode --file encoded.bin --nsym 6 --erase-file erasures.txt --out recovered.bin
  python cli.py batch crc32 --dir data/ --format json --out results.json
"""

import argparse
import sys
import os
import json
import csv
import io

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from crc32 import crc32, crc32_naive, crc32_compare, crc32_append, crc32_verify
from hamming import (
    hamming_encode_bytes, hamming_decode_bytes,
    hamming_blocks_to_hex, hamming_hex_to_blocks, flip_bit, BLOCK_BITS
)
from reed_solomon import rs_encode, rs_decode


def _read_input_bytes(args, require_one=True):
    if getattr(args, 'file', None):
        with open(args.file, 'rb') as f:
            return f.read(), args.file
    if getattr(args, 'hex', None):
        return bytes.fromhex(args.hex), None
    text_val = getattr(args, 'text', None)
    if text_val is not None:
        return text_val.encode('utf-8'), None
    if not sys.stdin.isatty():
        data = sys.stdin.buffer.read()
        return data, '<stdin>'
    if require_one:
        print("Error: need --text, --hex, --file or pipe stdin", file=sys.stderr)
        sys.exit(1)
    return None, None


def _read_decode_bytes(args, as_hex=False):
    if getattr(args, 'file', None):
        if as_hex:
            with open(args.file, 'r', encoding='utf-8') as f:
                return bytes.fromhex(f.read().strip()), args.file
        else:
            with open(args.file, 'rb') as f:
                return f.read(), args.file
    if getattr(args, 'hex', None):
        return bytes.fromhex(args.hex), None
    text_val = getattr(args, 'text', None)
    if text_val is not None:
        return bytes.fromhex(text_val), None
    if not sys.stdin.isatty():
        data = sys.stdin.buffer.read()
        return data, '<stdin>'
    print("Error: need --text, --hex, --file or pipe stdin", file=sys.stderr)
    sys.exit(1)


def _read_erase_positions(args):
    positions = []
    if getattr(args, 'erase', None):
        positions = [int(p.strip()) for p in args.erase.split(',') if p.strip()]
    if getattr(args, 'erase_file', None):
        with open(args.erase_file, 'rb') as f:
            raw = f.read()
        text = raw.decode('utf-8', errors='ignore')
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            for token in line.replace(',', ' ').replace('\t', ' ').split():
                try:
                    positions.append(int(token))
                except ValueError:
                    pass
    return positions


def _get_format(args):
    return getattr(args, 'format', 'text')


def _output_result(payload, fmt, out_path, label='result'):
    if fmt == 'hex':
        if isinstance(payload, bytes):
            text = payload.hex()
        else:
            text = str(payload)
        if out_path:
            with open(out_path, 'w', encoding='utf-8') as f:
                f.write(text + '\n')
        else:
            sys.stdout.write(text + '\n')
    elif fmt == 'binary':
        if not isinstance(payload, bytes):
            payload = str(payload).encode('utf-8')
        if out_path:
            with open(out_path, 'wb') as f:
                f.write(payload)
        else:
            sys.stdout.buffer.write(payload)
    elif fmt == 'json':
        if isinstance(payload, dict):
            text = json.dumps(payload, ensure_ascii=False, indent=2)
        elif isinstance(payload, list):
            text = json.dumps(payload, ensure_ascii=False, indent=2)
        else:
            text = json.dumps({'value': str(payload)}, ensure_ascii=False)
        if out_path:
            with open(out_path, 'w', encoding='utf-8') as f:
                f.write(text + '\n')
        else:
            sys.stdout.write(text + '\n')
    else:
        sys.stdout.write(str(payload) + '\n')


def cmd_crc32(args):
    data, src = _read_input_bytes(args)
    fmt = _get_format(args)
    cmp = crc32_compare(data)
    val = cmp['fast_value']

    if fmt == 'hex':
        _output_result('{:08X}'.format(val), fmt, getattr(args, 'out', None))
    elif fmt == 'binary':
        _output_result(val.to_bytes(4, 'big'), fmt, getattr(args, 'out', None))
    elif fmt == 'json':
        result = {
            'algorithm': 'crc32',
            'input_bytes': len(data),
            'crc32': '0x{:08X}'.format(val),
            'crc32_int': val,
            'naive_ms': round(cmp['naive_ms'], 4),
            'fast_ms': round(cmp['fast_ms'], 4),
            'consistent': cmp['consistent'],
            'speedup': round(cmp['speedup'], 1),
            'source': src or '',
        }
        _output_result(result, fmt, getattr(args, 'out', None))
    else:
        print("=" * 55)
        print("CRC32 Check Result")
        print("=" * 55)
        if src:
            print("Source:     {}".format(src))
        print("Input size: {} bytes".format(len(data)))
        print()
        print("Bitwise:    0x{:08X}   {:.4f} ms".format(cmp['naive_value'], cmp['naive_ms']))
        print("Table:      0x{:08X}   {:.4f} ms".format(cmp['fast_value'], cmp['fast_ms']))
        print("Consistent: {}".format('[OK]' if cmp['consistent'] else '[X]'))
        if cmp['consistent']:
            print("Speedup:    {:.1f}x".format(cmp['speedup']))
        print()
        import zlib
        ok = val == (zlib.crc32(data) & 0xFFFFFFFF)
        print("zlib align: {}".format('[OK]' if ok else '[X]'))


def cmd_hamming_encode(args):
    data, src = _read_input_bytes(args)
    fmt = _get_format(args)
    blocks = hamming_encode_bytes(data)
    hex_str = hamming_blocks_to_hex(blocks)

    if fmt == 'hex':
        _output_result(hex_str, fmt, getattr(args, 'out', None))
    elif fmt == 'binary':
        _output_result(bytes.fromhex(hex_str), fmt, getattr(args, 'out', None))
    elif fmt == 'json':
        result = {
            'algorithm': 'hamming_encode',
            'input_bytes': len(data),
            'blocks': len(blocks),
            'block_bits': BLOCK_BITS,
            'encoded_hex': hex_str,
            'source': src or '',
        }
        _output_result(result, fmt, getattr(args, 'out', None))
    else:
        print("=" * 55)
        print("Hamming SEC-DED Encode")
        print("=" * 55)
        if src:
            print("Source:     {}".format(src))
        print("Input:      {} bytes".format(len(data)))
        print("Blocks:     {} ({} bits each)".format(len(blocks), BLOCK_BITS))
        print()
        for i, blk in enumerate(blocks[:8]):
            print("  Blk {:2d}: {}".format(i, ''.join(str(b) for b in blk)))
        if len(blocks) > 8:
            print("  ... {} more blocks".format(len(blocks) - 8))
        print()
        print("=== Copy-to-decode hex:")
        print(hex_str)

        if getattr(args, 'out', None):
            with open(args.out, 'w', encoding='utf-8') as f:
                f.write(hex_str + '\n')
            print("\nWrote: {}".format(args.out))


def cmd_hamming_decode(args):
    raw, src = _read_decode_bytes(args, as_hex=True)
    blocks = hamming_hex_to_blocks(raw.hex())

    if getattr(args, 'errors', None):
        for pos_str in args.errors.split(','):
            pos = int(pos_str.strip())
            bidx = pos // BLOCK_BITS
            bpos = pos % BLOCK_BITS
            if bidx < len(blocks):
                flip_bit(blocks[bidx], bpos)

    decoded, errors = hamming_decode_bytes(blocks)
    fmt = _get_format(args)
    has_bad = any(e['error_type'] == 'double' for e in errors)

    if fmt == 'hex':
        _output_result(decoded.hex(), fmt, getattr(args, 'out', None))
    elif fmt == 'binary':
        if has_bad:
            print("[WARN] Uncorrectable errors, not writing binary", file=sys.stderr)
        else:
            _output_result(decoded, fmt, getattr(args, 'out', None))
    elif fmt == 'json':
        result = {
            'algorithm': 'hamming_decode',
            'input_bytes': len(raw),
            'blocks': len(blocks),
            'has_uncorrectable': has_bad,
            'recovered_hex': decoded.hex(),
            'errors': errors,
            'source': src or '',
        }
        try:
            result['recovered_text'] = decoded.decode('utf-8')
        except UnicodeDecodeError:
            pass
        _output_result(result, fmt, getattr(args, 'out', None))
    else:
        print("=" * 55)
        print("Hamming SEC-DED Decode")
        print("=" * 55)
        print("Blocks: {}".format(len(blocks)))
        for err in errors:
            t = err['error_type']
            if t == 'none':
                continue
            if t == 'correctable':
                print("  Blk {}: 1-bit error pos {}, corrected [OK]".format(err['block'], err['error_pos']))
            elif t == 'double':
                print("  Blk {}: 2-bit error, uncorrectable [X]".format(err['block']))
            elif t == 'parity_bit':
                print("  Blk {}: parity bit error, corrected [OK]".format(err['block']))
        if not any(e['error_type'] != 'none' for e in errors):
            print("  All blocks: no errors [OK]")
        print()

        try:
            text = decoded.decode('utf-8')
            print("Recovered text: {!r}".format(text))
        except UnicodeDecodeError:
            print("Recovered hex: {}".format(decoded.hex()))

        if has_bad:
            print("[WARN] Uncorrectable errors present!")

        if getattr(args, 'out', None):
            if has_bad:
                print("[WARN] Not writing {} (uncorrectable errors)".format(args.out))
            else:
                with open(args.out, 'wb') as f:
                    f.write(decoded)
                print("Wrote: {}".format(args.out))


def cmd_rs_encode(args):
    data, src = _read_input_bytes(args)
    fmt = _get_format(args)
    nsym = args.nsym
    encoded = rs_encode(data, nsym)

    if fmt == 'hex':
        _output_result(encoded.hex(), fmt, getattr(args, 'out', None))
    elif fmt == 'binary':
        _output_result(encoded, fmt, getattr(args, 'out', None))
    elif fmt == 'json':
        result = {
            'algorithm': 'rs_encode',
            'input_bytes': len(data),
            'nsym': nsym,
            'encoded_hex': encoded.hex(),
            'encoded_size': len(encoded),
            'data_hex': encoded[:len(data)].hex(),
            'ecc_hex': encoded[len(data):].hex(),
            'source': src or '',
        }
        _output_result(result, fmt, getattr(args, 'out', None))
    else:
        print("=" * 55)
        print("Reed-Solomon Encode")
        print("=" * 55)
        if src:
            print("Source:     {}".format(src))
        print("Input:      {} bytes".format(len(data)))
        print("NSym:       {} (correct {} errors / {} erasures)".format(nsym, nsym // 2, nsym))
        print("Encoded:    {} bytes".format(len(encoded)))
        print("Hex:        {}".format(encoded.hex()))

        if getattr(args, 'out', None):
            with open(args.out, 'wb') as f:
                f.write(encoded)
            print("\nWrote: {}".format(args.out))


def cmd_rs_decode(args):
    encoded, src = _read_decode_bytes(args, as_hex=False)
    fmt = _get_format(args)
    nsym = args.nsym
    erase_pos = _read_erase_positions(args)

    if getattr(args, 'errors', None):
        corrupted = bytearray(encoded)
        for pos_str in args.errors.split(','):
            pos = int(pos_str.strip())
            if 0 <= pos < len(corrupted):
                corrupted[pos] ^= 0xFF
        encoded = bytes(corrupted)

    decoded, info = rs_decode(encoded, nsym, erase_pos=erase_pos)

    if fmt == 'hex':
        _output_result(decoded.hex(), fmt, getattr(args, 'out', None))
    elif fmt == 'binary':
        if info['failed']:
            print("[WARN] Decode failed, not writing binary", file=sys.stderr)
        else:
            _output_result(decoded, fmt, getattr(args, 'out', None))
    elif fmt == 'json':
        result = {
            'algorithm': 'rs_decode',
            'input_bytes': len(encoded),
            'nsym': nsym,
            'erase_positions': erase_pos,
            'has_error': info['has_error'],
            'failed': info['failed'],
            'error_positions': info['error_positions'],
            'error_values': info['error_values'],
            'failure_reason': info['failure_reason'],
            'recovered_hex': decoded.hex(),
            'source': src or '',
        }
        try:
            result['recovered_text'] = decoded.decode('utf-8')
        except UnicodeDecodeError:
            pass
        _output_result(result, fmt, getattr(args, 'out', None))
    else:
        print("=" * 55)
        print("Reed-Solomon Decode")
        print("=" * 55)
        if src:
            print("Source:     {}".format(src))
        print("Input:      {} bytes, nsym={}".format(len(encoded), nsym))
        if erase_pos:
            print("Erasures:   {}".format(erase_pos))
        print()

        if not info['has_error']:
            print("Status:     No errors [OK]")
        elif not info['failed']:
            print("Status:     Corrected [OK]")
            print("Positions:  {}".format(info['error_positions']))
        else:
            print("Status:     Failed [X]")
            print("Reason:     {}".format(info['failure_reason']))
            if info['error_positions']:
                print("Detected:   {}".format(info['error_positions']))

        print()
        try:
            text = decoded.decode('utf-8')
            print("Recovered text: {!r}".format(text))
        except UnicodeDecodeError:
            print("Recovered hex: {}".format(decoded.hex()))

        if getattr(args, 'out', None):
            if info['failed']:
                print("\n[WARN] Decode failed, not writing {}".format(args.out))
            else:
                with open(args.out, 'wb') as f:
                    f.write(decoded)
                print("\nWrote: {}".format(args.out))


def _collect_files(args):
    base_dir = getattr(args, 'dir', None)
    out_path = getattr(args, 'out', None)
    skip_exts = {'.json', '.csv'}
    files = []
    explicit = getattr(args, 'files', None) or []

    for p in explicit:
        if os.path.isfile(p):
            files.append(os.path.abspath(p))

    if base_dir and os.path.isdir(base_dir):
        base_dir = os.path.abspath(base_dir)
        for root, _, names in os.walk(base_dir):
            if not getattr(args, 'recursive', False) and root != base_dir:
                continue
            for n in names:
                full = os.path.join(root, n)
                if out_path and os.path.abspath(full) == os.path.abspath(out_path):
                    continue
                _, ext = os.path.splitext(n)
                if ext.lower() in skip_exts:
                    continue
                files.append(full)

    files = sorted(set(files))
    base = base_dir or os.getcwd()
    return files, base


def cmd_batch(args):
    files, base = _collect_files(args)
    if not files:
        print("Error: no files found", file=sys.stderr)
        sys.exit(1)

    algorithm = args.algorithm
    nsym = getattr(args, 'nsym', 6)
    fmt = getattr(args, 'format', 'text')
    out_path = getattr(args, 'out', None)
    results = []

    for abspath in files:
        try:
            relpath = os.path.relpath(abspath, base)
        except ValueError:
            relpath = abspath
        entry = {
            'path': relpath,
            'abspath': abspath,
            'size': 0,
            'algorithm': algorithm,
            'success': False,
            'error': '',
            'output_file': '',
        }
        try:
            with open(abspath, 'rb') as f:
                data = f.read()
            entry['size'] = len(data)

            if algorithm == 'crc32':
                val = crc32(data)
                entry['crc32'] = '0x{:08X}'.format(val)
                entry['success'] = True
            elif algorithm == 'hamming':
                blocks = hamming_encode_bytes(data)
                hex_str = hamming_blocks_to_hex(blocks)
                entry['hamming_blocks'] = len(blocks)
                entry['hamming_hex'] = hex_str
                entry['success'] = True
            elif algorithm == 'rs':
                enc = rs_encode(data, nsym)
                entry['rs_nsym'] = nsym
                entry['rs_encoded_hex'] = enc.hex()
                entry['rs_encoded_size'] = len(enc)
                entry['success'] = True
        except Exception as e:
            entry['error'] = str(e)

        results.append(entry)

    if fmt == 'json':
        _output_result(results, 'json', out_path)
    elif fmt == 'csv':
        fieldnames = []
        if results:
            fieldnames = list(results[0].keys())
            for r in results:
                for k in r:
                    if k not in fieldnames:
                        fieldnames.append(k)
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        for r in results:
            writer.writerow(r)
        csv_text = buf.getvalue()
        if out_path:
            with open(out_path, 'w', encoding='utf-8', newline='') as f:
                f.write(csv_text)
        else:
            sys.stdout.write(csv_text)
    else:
        for r in results:
            tag = '[OK]' if r['success'] else '[FAIL]'
            line = "{} {:6d}B {}".format(r['path'], r['size'], tag)
            if algorithm == 'crc32' and r['success']:
                line += " crc32={}".format(r['crc32'])
            elif algorithm == 'hamming' and r['success']:
                line += " blocks={}".format(r['hamming_blocks'])
            elif algorithm == 'rs' and r['success']:
                line += " nsym={} size={}".format(r['rs_nsym'], r['rs_encoded_size'])
            if r['error']:
                line += " err={}".format(r['error'])
            print(line)


def _add_io_args(parser):
    parser.add_argument('--text', nargs='?', const='', default=None, help='Text input (UTF-8)')
    parser.add_argument('--hex', help='Hex string input')
    parser.add_argument('--file', help='File input')
    parser.add_argument('--format', choices=['text', 'hex', 'binary', 'json'], default='text',
                        help='Output format (default: text)')
    parser.add_argument('--out', help='Output file path')


def build_parser():
    parser = argparse.ArgumentParser(
        description='CRC & ECC Toolkit - pipeline-ready CLI',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  echo -n "hello" | python cli.py crc32
  python cli.py crc32 --text "123456789" --format json
  python cli.py hamming encode --text "Hi" --format hex
  python cli.py hamming decode --text <hex> --format binary --out recovered.bin
  python cli.py rs encode --text "Hello" --nsym 6 --format hex
  python cli.py rs decode --file encoded.bin --nsym 6 --erase-file erasures.txt --format json
  python cli.py batch crc32 --dir data/ --format json --out results.json
        """
    )

    sub = parser.add_subparsers(dest='command', help='Command')
    sub.required = True

    p_crc = sub.add_parser('crc32', help='CRC32 checksum')
    _add_io_args(p_crc)

    p_ham = sub.add_parser('hamming', help='Hamming SEC-DED encode/decode')
    ham_sub = p_ham.add_subparsers(dest='ham_action')
    ham_sub.required = True

    p_he = ham_sub.add_parser('encode', help='Encode')
    _add_io_args(p_he)

    p_hd = ham_sub.add_parser('decode', help='Decode')
    p_hd.add_argument('--text', help='Encoded hex as text argument')
    p_hd.add_argument('--hex', help='Encoded hex string')
    p_hd.add_argument('--file', help='Encoded file (hex text for hamming)')
    p_hd.add_argument('--errors', help='Inject bit errors (comma-separated positions)')
    p_hd.add_argument('--format', choices=['text', 'hex', 'binary', 'json'], default='text')
    p_hd.add_argument('--out', help='Output file (binary)')

    p_rs = sub.add_parser('rs', help='Reed-Solomon encode/decode')
    rs_sub = p_rs.add_subparsers(dest='rs_action')
    rs_sub.required = True

    p_re = rs_sub.add_parser('encode', help='Encode')
    _add_io_args(p_re)
    p_re.add_argument('--nsym', type=int, default=6)

    p_rd = rs_sub.add_parser('decode', help='Decode')
    p_rd.add_argument('--text', help='Encoded hex as text argument')
    p_rd.add_argument('--hex', help='Encoded hex string')
    p_rd.add_argument('--file', help='Encoded binary file')
    p_rd.add_argument('--nsym', type=int, default=6)
    p_rd.add_argument('--erase', help='Erasure positions (comma-separated)')
    p_rd.add_argument('--erase-file', help='Erasure positions file')
    p_rd.add_argument('--errors', help='Inject byte errors (comma-separated positions)')
    p_rd.add_argument('--format', choices=['text', 'hex', 'binary', 'json'], default='text')
    p_rd.add_argument('--out', help='Output file (binary, only on success)')

    p_batch = sub.add_parser('batch', help='Batch mode (multi-file / directory)')
    batch_sub = p_batch.add_subparsers(dest='algorithm')
    batch_sub.required = True
    for alg in ('crc32', 'hamming', 'rs'):
        p = batch_sub.add_parser(alg, help='{} each file'.format(alg))
        p.add_argument('--files', nargs='*', default=[])
        p.add_argument('--dir', help='Directory to scan')
        p.add_argument('--recursive', action='store_true')
        p.add_argument('--format', choices=['text', 'json', 'csv'], default='text')
        p.add_argument('--out', help='Output file')
        if alg == 'rs':
            p.add_argument('--nsym', type=int, default=6)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    if args.command == 'crc32':
        cmd_crc32(args)
    elif args.command == 'hamming':
        if args.ham_action == 'encode':
            cmd_hamming_encode(args)
        elif args.ham_action == 'decode':
            cmd_hamming_decode(args)
    elif args.command == 'rs':
        if args.rs_action == 'encode':
            cmd_rs_encode(args)
        elif args.rs_action == 'decode':
            cmd_rs_decode(args)
    elif args.command == 'batch':
        cmd_batch(args)


if __name__ == '__main__':
    main()

"""
CRC 与纠错码工具库 - 命令行入口

用法:
  python cli.py crc32   --text "hello" | --hex "48656c6c6f" | --file data.bin
  python cli.py hamming encode --text "Hi"
  python cli.py hamming decode --hex <encoded_hex>
  python cli.py rs encode --text "Hello" --nsym 6 --out encoded.bin
  python cli.py rs decode --file encoded.bin --nsym 6 --erase-file erasures.txt --out recovered.bin
  python cli.py batch crc32 --files a.bin b.bin --dir data/ --format json --out results.json
"""

import argparse
import sys
import os
import json
import csv
import time
import glob
import io

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from crc32 import crc32, crc32_naive, crc32_compare, crc32_append, crc32_verify
from hamming import (
    hamming_encode_bytes, hamming_decode_bytes,
    hamming_blocks_to_hex, hamming_hex_to_blocks, flip_bit, BLOCK_BITS
)
from reed_solomon import rs_encode, rs_decode


def _read_bytes(args):
    if getattr(args, 'file', None):
        with open(args.file, 'rb') as f:
            return f.read(), args.file
    if getattr(args, 'hex', None):
        return bytes.fromhex(args.hex), None
    if getattr(args, 'text', None):
        return args.text.encode('utf-8'), None
    print("错误: 需要指定 --text, --hex 或 --file", file=sys.stderr)
    sys.exit(1)


def _require_encoded(args):
    src_desc = None
    if getattr(args, 'file', None):
        with open(args.file, 'rb') as f:
            return f.read()
    if getattr(args, 'hex', None):
        return bytes.fromhex(args.hex)
    print("错误: 需要指定 --hex 或 --file 作为输入", file=sys.stderr)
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


def cmd_crc32(args):
    data, src = _read_bytes(args)
    cmp = crc32_compare(data)

    print("=" * 55)
    print("CRC32 校验结果")
    print("=" * 55)
    if src:
        print(f"源文件: {src}")
    print(f"输入长度: {len(data)} 字节")
    print()

    print(f"逐位法(朴素): 0x{cmp['naive_value']:08X}   耗时 {cmp['naive_ms']:.4f} ms")
    print(f"查表法(标准): 0x{cmp['fast_value']:08X}   耗时 {cmp['fast_ms']:.4f} ms")
    print(f"结果一致性: {'[OK] 完全一致' if cmp['consistent'] else '[X] 不一致'}")
    if cmp['consistent']:
        print(f"查表加速比: {cmp['speedup']:.1f}x")
    print()

    if data == b"123456789":
        ok = cmp['fast_value'] == 0xCBF43926
        print(f"标准样例:   0xCBF43926  {'[OK] 匹配' if ok else '[X] 不匹配'}")
    import zlib
    ok = cmp['fast_value'] == (zlib.crc32(data) & 0xFFFFFFFF)
    print(f"zlib 对齐:   {'[OK] 与 Python zlib.crc32() 完全一致' if ok else '[X] 与 zlib 不同'}")

    data_with_crc = crc32_append(data, cmp['fast_value'])
    is_valid, extracted, actual, expected = crc32_verify(data_with_crc)
    print(f"附加校验:   长度 {len(data_with_crc)} 字节, 验证 {'通过 [OK]' if is_valid else '失败 [X]'}")


def cmd_hamming_encode(args):
    data, src = _read_bytes(args)
    blocks = hamming_encode_bytes(data)
    hex_str = hamming_blocks_to_hex(blocks)

    print("=" * 55)
    print("汉明码 SEC-DED 编码结果")
    print("=" * 55)
    if src:
        print(f"源文件:  {src}")
    print(f"输入:      {data!r}")
    print(f"输入长度: {len(data)} 字节")
    print(f"编码块数: {len(blocks)} 块, 每块 {BLOCK_BITS} 位")
    print()
    for i, blk in enumerate(blocks[:8]):
        print(f"  块{i:2d}: {''.join(str(b) for b in blk)}")
    if len(blocks) > 8:
        print(f"  ... (其余 {len(blocks) - 8} 个块省略 ...")
    print()
    print("=== 可直接复制到 decode 的十六进制:")
    print(hex_str)

    if getattr(args, 'out', None):
        with open(args.out, 'w', encoding='utf-8') as f:
            f.write(hex_str + "\n")
        print(f"\n已写入: {args.out}")


def cmd_hamming_decode(args):
    if getattr(args, 'hex', None):
        blocks = hamming_hex_to_blocks(args.hex)
        src_desc = "--hex"
    elif getattr(args, 'file', None):
        with open(args.file, 'r', encoding='utf-8') as f:
            content = f.read().strip()
        blocks = hamming_hex_to_blocks(content)
        src_desc = args.file
    else:
        print("错误: decode 需要 --hex 或 --file", file=sys.stderr)
        sys.exit(1)

    if getattr(args, 'errors', None):
        for pos_str in args.errors.split(','):
            pos = int(pos_str.strip())
            bidx = pos // BLOCK_BITS
            bpos = pos % BLOCK_BITS
            if bidx < len(blocks):
                flip_bit(blocks[bidx], bpos)

    decoded, errors = hamming_decode_bytes(blocks)

    print("=" * 55)
    print("汉明码 SEC-DED 解码结果")
    print("=" * 55)
    print(f"解码块数: {len(blocks)}")
    has_bad = False
    for err in errors:
        t = err['error_type']
        if t == 'none':
            continue
        if t == 'correctable':
            print(f"  块{err['block']}: 单比特错误 位置 {err['error_pos']}, 已纠正 [OK]")
        elif t == 'double':
            print(f"  块{err['block']}: 双比特错误, 不可纠正 [X] (汉明码仅能纠正单比特错)")
            has_bad = True
        elif t == 'parity_bit':
            print(f"  块{err['block']}: 整体校验位错, 已纠正 [OK]")
    if not any(e['error_type'] != 'none' for e in errors):
        print("  所有块: 无错误 [OK]")
    print()

    try:
        text = decoded.decode('utf-8')
        print(f"恢复文本: {text!r}")
    except UnicodeDecodeError:
        print(f"恢复字节(hex): {decoded.hex()}")
        text = None

    if has_bad:
        print("[WARN] 存在不可纠正错误，恢复数据可能不正确！")

    if getattr(args, 'out', None):
        if has_bad:
            print(f"[WARN] 不写入 {args.out}")
        else:
            with open(args.out, 'wb') as f:
                f.write(decoded)
            print(f"已写入: {args.out}")


def cmd_rs_encode(args):
    data, src = _read_bytes(args)
    nsym = args.nsym
    encoded = rs_encode(data, nsym)

    print("=" * 55)
    print("里德-所罗门编码结果")
    print("=" * 55)
    if src:
        print(f"源文件: {src}")
    print(f"输入长度: {len(data)} 字节")
    print(f"校验符号: {nsym} (可纠正 {nsym//2} 个未知错误 / {nsym} 个擦除")
    print(f"编码长度: {len(encoded)} 字节")
    print(f"编码(hex): {encoded.hex()}")
    print(f"数据部分:  {encoded[:len(data)].hex()}")
    print(f"校验部分:  {encoded[len(data):].hex()}")

    if getattr(args, 'out', None):
        with open(args.out, 'wb') as f:
            f.write(encoded)
        print(f"\n已写入二进制: {args.out}")


def cmd_rs_decode(args):
    src = None
    if getattr(args, 'hex', None):
        encoded = bytes.fromhex(args.hex)
        src_desc = "--hex"
    elif getattr(args, 'file', None):
        with open(args.file, 'rb') as f:
            encoded = f.read()
        src_desc = args.file
    else:
        print("错误: 需要 --hex 或 --file", file=sys.stderr)
        sys.exit(1)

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

    print("=" * 55)
    print("里德-所罗门解码结果")
    print("=" * 55)
    if src_desc:
        print(f"源: {src_desc}")
    print(f"输入长度: {len(encoded)} 字节, nsym={nsym}")
    if erase_pos:
        print(f"擦除位置: {erase_pos}")
    print()

    if not info['has_error']:
        print("状态:   校验通过, 无错误 [OK]")
    elif not info['failed']:
        print("状态:   发现错误并已纠正 [OK]")
        print(f"错误位置: {info['error_positions']}")
        vals = ['0x{:02x}'.format(v) for v in info['error_values']]
        print(f"错误值:   {vals}")
    else:
        print("状态:   纠正失败 [X]")
        print(f"原因:   {info['failure_reason']}")
        if info['error_positions']:
            print(f"检测位置: {info['error_positions']}")

    print()
    try:
        text = decoded.decode('utf-8')
        print(f"恢复文本: {text!r}")
    except UnicodeDecodeError:
        print(f"恢复字节(hex): {decoded.hex()}")

    if getattr(args, 'out', None):
        if info['failed']:
            print(f"\n[WARN] 纠正失败, 未写入 {args.out} (为防止覆盖原)")
        else:
            with open(args.out, 'wb') as f:
                f.write(decoded)
            print(f"\n已写入: {args.out}")
            if src:
                print(f"原始数据恢复成功, 未修改原始文件")


def _collect_files(args):
    files = []
    if getattr(args, 'files', None):
        files.extend(args.files)
    if getattr(args, 'dir', None):
        if os.path.isdir(args.dir):
            for root, _, names in os.walk(args.dir):
                for n in names:
                    if not getattr(args, 'recursive', False) and root != args.dir:
                        continue
                    files.append(os.path.join(root, n))
    result = []
    for p in files:
        if os.path.isfile(p):
            result.append(p)
    return sorted(set(result))


def cmd_batch(args):
    files = _collect_files(args)
    if not files:
        print("错误: 未找到任何文件", file=sys.stderr)
        sys.exit(1)

    algorithm = args.algorithm
    nsym = getattr(args, 'nsym', 6)
    results = []

    for path in files:
        with open(path, 'rb') as f:
            data = f.read()
        entry = {'path': path, 'size': len(data)}
        if algorithm == 'crc32':
            cmp = crc32_compare(data)
            entry['crc32'] = f"0x{cmp['fast_value']:08X}"
            entry['crc32_match_standard'] = cmp['consistent']
        elif algorithm == 'hamming':
            blocks = hamming_encode_bytes(data)
            entry['hamming_blocks'] = len(blocks)
            entry['hamming_hex_length'] = len(hamming_blocks_to_hex(blocks))
        elif algorithm == 'rs':
            enc = rs_encode(data, nsym)
            entry['rs_nsym'] = nsym
            entry['rs_encoded_hex'] = enc.hex()
            entry['rs_encoded_size'] = len(enc)
        results.append(entry)

    fmt = getattr(args, 'format', 'text')
    out_path = getattr(args, 'out', None)

    if fmt == 'json':
        blob = json.dumps(results, ensure_ascii=False, indent=2)
        if out_path:
            with open(out_path, 'w', encoding='utf-8') as f:
                f.write(blob)
            print(f"已写入 JSON: {out_path}")
        else:
            print(blob)
    elif fmt == 'csv':
        fieldnames = list(results[0].keys()) if results else []
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            writer.writerow(r)
        csv_text = buf.getvalue()
        if out_path:
            with open(out_path, 'w', encoding='utf-8', newline='') as f:
                f.write(csv_text)
            print(f"已写入 CSV: {out_path}")
        else:
            print(csv_text)
    else:
        for r in results:
            print(f"{r['path']:<40s} size={r['size']:<6d}", end='')
            if algorithm == 'crc32':
                print(f" crc32={r['crc32']}")
            elif algorithm == 'hamming':
                print(f" blocks={r['hamming_blocks']}")
            elif algorithm == 'rs':
                print(f" nsym={r['rs_nsym']} encoded_size={r['rs_encoded_size']}")


def build_parser():
    parser = argparse.ArgumentParser(
        description='CRC 与纠错码工具库 - 命令行',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python cli.py crc32 --text "123456789
  python cli.py hamming encode --text "Hi" --out hi.hex
  python cli.py hamming decode --file hi.hex --out recovered.bin
  python cli.py rs encode --file data.bin --nsym 6 --out data.rs6
  python cli.py rs decode --file data.rs6 --nsym 6 --erase-file erasures.txt --out fixed.bin
  python cli.py batch crc32 --files a.bin b.bin --format json --out result.json
  python cli.py batch rs --dir files/ --recursive --format csv --out rs_summary.csv
        """
    )

    sub = parser.add_subparsers(dest='command', help='子命令')
    sub.required = True

    p_crc = sub.add_parser('crc32', help='CRC32 校验（含逐位法 vs 查表法对比')
    p_crc.add_argument('--text')
    p_crc.add_argument('--hex')
    p_crc.add_argument('--file')

    p_ham = sub.add_parser('hamming', help='汉明码编解码')
    ham_sub = p_ham.add_subparsers(dest='ham_action')
    ham_sub.required = True

    p_he = ham_sub.add_parser('encode', help='编码')
    p_he.add_argument('--text')
    p_he.add_argument('--hex')
    p_he.add_argument('--file')
    p_he.add_argument('--out', help='输出文件（默认写十六进制文本）')

    p_hd = ham_sub.add_parser('decode', help='解码')
    p_hd.add_argument('--hex', help='编码十六进制')
    p_hd.add_argument('--file', help='编码文件（十六进制文本）')
    p_hd.add_argument('--errors', help='注入错误比特位置，逗号分隔')
    p_hd.add_argument('--out', help='输出文件（写入恢复的二进制')

    p_rs = sub.add_parser('rs', help='里德-所罗门码编解码')
    rs_sub = p_rs.add_subparsers(dest='rs_action')
    rs_sub.required = True

    p_re = rs_sub.add_parser('encode', help='编码')
    p_re.add_argument('--text')
    p_re.add_argument('--hex')
    p_re.add_argument('--file')
    p_re.add_argument('--nsym', type=int, default=6)
    p_re.add_argument('--out', help='输出二进制文件')

    p_rd = rs_sub.add_parser('decode', help='解码')
    p_rd.add_argument('--hex')
    p_rd.add_argument('--file')
    p_rd.add_argument('--nsym', type=int, default=6)
    p_rd.add_argument('--erase', help='擦除位置，逗号分隔')
    p_rd.add_argument('--erase-file', help='擦除位置文件（每行一个或逗号分隔')
    p_rd.add_argument('--errors', help='注入错误位置，逗号分隔')
    p_rd.add_argument('--out', help='输出二进制恢复后的文件（失败时不写入')

    p_batch = sub.add_parser('batch', help='批处理模式（多文件 / 目录）')
    batch_sub = p_batch.add_subparsers(dest='algorithm')
    batch_sub.required = True
    for alg in ('crc32', 'hamming', 'rs'):
        p = batch_sub.add_parser(alg, help=f'使用 {alg} 处理每个文件')
        p.add_argument('--files', nargs='*', default=[])
        p.add_argument('--dir')
        p.add_argument('--recursive', action='store_true')
        p.add_argument('--format', choices=['text', 'json', 'csv'], default='text')
        p.add_argument('--out')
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

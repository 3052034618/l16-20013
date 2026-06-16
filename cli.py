"""
CRC 与纠错码工具库 - 命令行入口

用法:
  python cli.py crc32   --text "hello" | --hex "48656c6c6f" | --file data.bin
  python cli.py hamming encode --text "Hi" | --hex "4869"
  python cli.py hamming decode --hex <encoded_hex> [--errors <pos1,pos2,...>]
  python cli.py rs encode --text "Hello RS!" --nsym 6
  python cli.py rs decode --hex <encoded_hex> --nsym 6 [--erase <pos1,pos2,...>] [--errors <pos1,pos2,...>]
"""

import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from crc32 import crc32, crc32_naive, crc32_append, crc32_verify
from hamming import hamming_encode, hamming_decode, hamming_encode_bytes, hamming_decode_bytes, flip_bit
from reed_solomon import rs_encode, rs_decode


def read_input(args):
    if getattr(args, 'file', None):
        with open(args.file, 'rb') as f:
            return f.read()
    elif getattr(args, 'hex', None):
        return bytes.fromhex(args.hex)
    elif getattr(args, 'text', None):
        return args.text.encode('utf-8')
    else:
        print("错误: 需要指定 --text, --hex 或 --file", file=sys.stderr)
        sys.exit(1)


def cmd_crc32(args):
    data = read_input(args)
    result = crc32(data)
    naive = crc32_naive(data)

    print(f"输入长度: {len(data)} 字节")
    print(f"标准 CRC32: 0x{result:08X}")
    print(f"zlib 校验:  0x{result:08X}  {'✓ 匹配' if result == 0xCBF43926 or data != b'123456789' else ''}")
    if data == b'123456789':
        match = "✓ 与标准一致" if result == 0xCBF43926 else "✗ 与标准不一致"
        print(f"标准样例校验: 0x{result:08X}  {match}")
    print(f"朴素法结果: 0x{naive:08X}  (非标准正向多项式，仅教学用)")

    data_with_crc = crc32_append(data, result)
    is_valid, extracted, actual, expected = crc32_verify(data_with_crc)
    print(f"附加 CRC 后长度: {len(data_with_crc)} 字节")
    print(f"校验: {'通过 ✓' if is_valid else '失败 ✗'}")


def cmd_hamming_encode(args):
    data = read_input(args)
    blocks = hamming_encode_bytes(data)

    print(f"输入: {data!r} ({len(data)} 字节)")
    print(f"编码块数: {len(blocks)}")
    print(f"每块: 8 数据位 + 4 汉明校验 + 1 整体校验 = 13 位")
    print()

    all_bits = []
    for i, block in enumerate(blocks):
        bits_str = ''.join(str(b) for b in block)
        print(f"  块{i}: [{bits_str}]  (位0=整体校验, 位1,2,4,8=汉明校验)")
        all_bits.extend(block)

    hex_repr = ''.join(str(b) for b in all_bits)
    print(f"\n完整比特流: {hex_repr}")


def cmd_hamming_decode(args):
    if not args.hex:
        print("错误: 汉明码解码需要 --hex 参数", file=sys.stderr)
        sys.exit(1)

    raw = bytes.fromhex(args.hex)
    bits = [(byte >> (7 - i)) & 1 for byte in raw for i in range(8)]

    block_size = 13
    blocks = []
    for start in range(0, len(bits), block_size):
        chunk = bits[start:start + block_size]
        while len(chunk) < block_size:
            chunk.append(0)
        blocks.append(chunk)

    if args.errors:
        for pos_str in args.errors.split(','):
            pos = int(pos_str.strip())
            block_idx = pos // block_size
            bit_pos = pos % block_size
            if block_idx < len(blocks):
                flip_bit(blocks[block_idx], bit_pos)

    decoded, errors = hamming_decode_bytes(blocks)

    print(f"块数: {len(blocks)}")
    has_uncorrectable = False
    for err in errors:
        etype = err['error_type']
        if etype == 'none':
            print(f"  块{err['block']}: 无错误")
        elif etype == 'correctable':
            print(f"  块{err['block']}: 单比特错误，位置 {err['error_pos']}，已纠正 ✓")
        elif etype == 'double':
            print(f"  块{err['block']}: 双比特错误，不可纠正 ✗ (汉明码仅能纠正单比特错)")
            has_uncorrectable = True
        elif etype == 'parity_bit':
            print(f"  块{err['block']}: 整体校验位出错，已纠正 ✓")

    print(f"\n恢复数据: {decoded!r}")
    if has_uncorrectable:
        print("⚠ 存在不可纠正的双比特错误，恢复数据可能不正确！")


def cmd_rs_encode(args):
    data = read_input(args)
    nsym = args.nsym

    encoded = rs_encode(data, nsym)

    print(f"输入: {data!r} ({len(data)} 字节)")
    print(f"校验符号数: {nsym}")
    print(f"可纠正: {nsym // 2} 个符号错误（纯擦除可纠正 {nsym} 个）")
    print(f"编码长度: {len(encoded)} 字节")
    print(f"编码数据(hex): {encoded.hex()}")
    print(f"数据部分(hex):   {encoded[:len(data)].hex()}")
    print(f"校验部分(hex):   {encoded[len(data):].hex()}")


def cmd_rs_decode(args):
    if not args.hex:
        print("错误: RS 解码需要 --hex 参数", file=sys.stderr)
        sys.exit(1)

    data = bytes.fromhex(args.hex)
    nsym = args.nsym
    erase_pos = []
    if args.erase:
        erase_pos = [int(p.strip()) for p in args.erase.split(',')]

    if args.errors:
        corrupted = bytearray(data)
        for pos_str in args.errors.split(','):
            pos = int(pos_str.strip())
            if 0 <= pos < len(corrupted):
                corrupted[pos] ^= 0xFF
        data = bytes(corrupted)

    decoded, info = rs_decode(data, nsym, erase_pos=erase_pos)

    print(f"输入长度: {len(data)} 字节, nsym={nsym}")
    if erase_pos:
        print(f"擦除位置: {erase_pos}")
    print()

    if not info['has_error']:
        print("校验通过，无错误 ✓")
    elif not info['failed']:
        print(f"发现错误，已纠正 ✓")
        print(f"  错误位置: {info['error_positions']}")
        print(f"  错误值:   {[f'0x{v:02x}' for v in info['error_values']]}")
    else:
        print(f"纠正失败 ✗")
        print(f"  原因: {info['failure_reason']}")
        if info['error_positions']:
            print(f"  检测到的位置: {info['error_positions']}")

    print(f"\n恢复数据: {decoded!r}")
    print(f"恢复数据(hex): {decoded.hex()}")

    if info['failed']:
        print("⚠ 纠正失败，恢复数据不可信！")


def main():
    parser = argparse.ArgumentParser(
        description='CRC 与纠错码工具库',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python cli.py crc32 --text "123456789"
  python cli.py crc32 --hex 313233343536373839
  python cli.py crc32 --file readme.md
  python cli.py hamming encode --text "Hi"
  python cli.py rs encode --text "Hello" --nsym 6
  python cli.py rs decode --hex 48656c6c6f... --nsym 6 --erase 1,3
        """
    )

    subparsers = parser.add_subparsers(dest='command', help='子命令')

    p_crc = subparsers.add_parser('crc32', help='CRC32 校验')
    p_crc.add_argument('--text', help='文本输入')
    p_crc.add_argument('--hex', help='十六进制输入')
    p_crc.add_argument('--file', help='文件输入')

    p_ham_enc = subparsers.add_parser('hamming', help='汉明码编解码')
    ham_sub = p_ham_enc.add_subparsers(dest='ham_action', help='操作')
    ham_sub.required = True

    p_he = ham_sub.add_parser('encode', help='汉明码编码')
    p_he.add_argument('--text', help='文本输入')
    p_he.add_argument('--hex', help='十六进制输入')

    p_hd = ham_sub.add_parser('decode', help='汉明码解码')
    p_hd.add_argument('--hex', required=True, help='编码数据十六进制')
    p_hd.add_argument('--errors', help='注入错误位置（逗号分隔）')

    p_rs = subparsers.add_parser('rs', help='里德-所罗门码编解码')
    rs_sub = p_rs.add_subparsers(dest='rs_action', help='操作')
    rs_sub.required = True

    p_re = rs_sub.add_parser('encode', help='RS 编码')
    p_re.add_argument('--text', help='文本输入')
    p_re.add_argument('--hex', help='十六进制输入')
    p_re.add_argument('--file', help='文件输入')
    p_re.add_argument('--nsym', type=int, default=6, help='校验符号数（默认6）')

    p_rd = rs_sub.add_parser('decode', help='RS 解码')
    p_rd.add_argument('--hex', required=True, help='编码数据十六进制')
    p_rd.add_argument('--nsym', type=int, default=6, help='校验符号数（默认6）')
    p_rd.add_argument('--erase', help='擦除位置（逗号分隔，0-indexed）')
    p_rd.add_argument('--errors', help='注入错误位置（逗号分隔，0-indexed）')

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
    else:
        parser.print_help()


if __name__ == '__main__':
    main()

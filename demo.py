"""
CRC 与纠错码工具库 - 完整演示程序

演示内容：
1. CRC32 校验（标准兼容，查表法 vs 朴素法对比，错误检测演示）
2. 扩展汉明码编码与 SEC-DED 纠错（单比特纠正 + 双比特检测）
3. 里德-所罗门编解码与多符号纠错（含擦除支持）
"""

import time
import zlib

from crc32 import (
    crc32,
    crc32_naive,
    crc32_fast,
    crc32_append,
    crc32_verify,
    crc32_error_detection_capability,
    CRC32_TABLE_REFLECTED
)

from hamming import (
    hamming_encode,
    hamming_decode,
    hamming_encode_bytes,
    hamming_decode_bytes,
    flip_bit,
    hamming_error_capability
)

from reed_solomon import (
    rs_encode,
    rs_decode,
    rs_error_capability,
    GF256
)


def print_separator(title: str = ""):
    line = "=" * 70
    if title:
        pad = (70 - len(title) - 2) // 2
        line = "=" * pad + " " + title + " " + "=" * pad
        if len(line) < 70:
            line += "="
    print("\n" + line)


def demo_crc32():
    print_separator("CRC32 校验演示（标准兼容）")

    data = b"Hello, CRC32! This is a test message."
    print(f"\n原始数据: {data}")
    print(f"数据长度: {len(data)} 字节")

    print("\n--- 1. 标准兼容性验证 ---")
    standard_result = crc32(b"123456789")
    zlib_result = zlib.crc32(b"123456789") & 0xFFFFFFFF
    print(f"标准样例 '123456789':")
    print(f"  本库 CRC32:  0x{standard_result:08X}")
    print(f"  zlib CRC32:  0x{zlib_result:08X}")
    print(f"  标准期望值:  0xCBF43926")
    print(f"  匹配标准: {'✓' if standard_result == 0xCBF43926 else '✗'}")
    print(f"  匹配 zlib: {'✓' if standard_result == zlib_result else '✗'}")

    print("\n--- 2. 查表法 vs 朴素法对比 ---")
    start = time.time()
    crc_naive = crc32_naive(data)
    time_naive = time.time() - start

    start = time.time()
    crc_standard = crc32(data)
    time_fast = time.time() - start

    print(f"标准查表法 CRC32: 0x{crc_standard:08X} (耗时: {time_fast*1000:.4f}ms)")
    print(f"朴素法(非标准):   0x{crc_naive:08X} (耗时: {time_naive*1000:.4f}ms)")
    print(f"注意: 朴素法使用正向多项式，结果与标准不同，仅用于教学对比")
    print(f"查表法使用反射多项式 0xEDB88320，与 zlib/ZIP/PNG 一致")

    print("\n--- 3. 编码与校验 ---")
    data_with_crc = crc32_append(data, crc_standard)
    print(f"附加 CRC 后的数据长度: {len(data_with_crc)} 字节")

    is_valid, extracted_data, actual_crc, expected_crc = crc32_verify(data_with_crc)
    print(f"校验结果: {'通过 ✓' if is_valid else '失败 ✗'}")

    print("\n--- 4. 错误检测演示 ---")
    corrupted = bytearray(data_with_crc)
    corrupted[5] ^= 0x01
    is_valid, _, _, _ = crc32_verify(bytes(corrupted))
    print(f"单比特错误检测: {'检测成功 ✓' if not is_valid else '未检测到 ✗'}")

    corrupted = bytearray(data_with_crc)
    corrupted[5] ^= 0x03
    is_valid, _, _, _ = crc32_verify(bytes(corrupted))
    print(f"双比特错误检测: {'检测成功 ✓' if not is_valid else '未检测到 ✗'}")

    print("\n--- 5. 错误检测能力 ---")
    caps = crc32_error_detection_capability()
    for key, value in caps.items():
        print(f"  {key}: {value}")


def demo_hamming():
    print_separator("扩展汉明码 SEC-DED 演示")

    data_bits = [1, 0, 1, 1, 0, 0, 1, 0]
    print(f"\n原始数据位: {data_bits}")
    print(f"数据位数: {len(data_bits)}")

    print("\n--- 1. 编码 ---")
    encoded = hamming_encode(data_bits)
    print(f"编码后: {encoded}")
    print(f"  位0: 整体校验位 (SEC-DED)")
    print(f"  位1,2,4,8: 汉明校验位")
    print(f"  其余: 数据位")
    print(f"总码长: {len(encoded)} 位 (8数据 + 4汉明校验 + 1整体校验)")

    print("\n--- 2. 无错误解码 ---")
    decoded, error_pos, error_type = hamming_decode(encoded.copy())
    print(f"解码结果: {decoded}")
    print(f"错误类型: {error_type}")
    print(f"数据恢复正确: {decoded == data_bits}")

    print("\n--- 3. 单比特错误纠错 ---")
    for pos in [1, 3, 5, 7]:
        corrupted = encoded.copy()
        flip_bit(corrupted, pos)
        decoded, ep, et = hamming_decode(corrupted)
        print(f"  位置{pos}错误 → 类型: {et}, 位置: {ep}, 纠正: {'✓' if decoded == data_bits else '✗'}")

    print("\n--- 4. 双比特错误检测 (SEC-DED 关键改进) ---")
    corrupted = encoded.copy()
    flip_bit(corrupted, 3)
    flip_bit(corrupted, 7)
    decoded, ep, et = hamming_decode(corrupted)
    print(f"  位置3,7同时出错 → 类型: {et}")
    print(f"  明确报告双比特错误，不会误纠 ✓" if et == "double" else "  未正确检测双错 ✗")

    print("\n--- 5. 字节数据编解码 ---")
    msg = b"Hi"
    print(f"原始消息: {msg}")
    blocks = hamming_encode_bytes(msg)

    blocks_err = [b.copy() for b in blocks]
    flip_bit(blocks_err[0], 5)
    decoded_bytes, errors = hamming_decode_bytes(blocks_err)
    print(f"单错纠正: {decoded_bytes!r} (正确: {decoded_bytes == msg})")
    for err in errors:
        if err['error_type'] != 'none':
            print(f"  块{err['block']}: {err['error_type']}")

    blocks_dbl = [b.copy() for b in blocks]
    flip_bit(blocks_dbl[0], 3)
    flip_bit(blocks_dbl[0], 7)
    decoded_bytes, errors = hamming_decode_bytes(blocks_dbl)
    print(f"双错检测: 不可安全恢复")
    for err in errors:
        if err['error_type'] != 'none':
            print(f"  块{err['block']}: {err['error_type']} (汉明码仅能纠正单比特错)")

    print("\n--- 6. 扩展汉明码能力 ---")
    caps = hamming_error_capability(8)
    for key, value in caps.items():
        print(f"  {key}: {value}")


def demo_reed_solomon():
    print_separator("里德-所罗门码演示（含擦除支持）")

    print("\nGF(2^8) 有限域测试:")
    print(f"  85 + 57 = {GF256.add(85, 57)} (异或)")
    print(f"  85 × 57 = {GF256.mul(85, 57)} (查表乘法)")

    data = b"Hello RS!"
    nsym = 6
    t = nsym // 2

    print(f"\n--- 1. 编码 ---")
    print(f"原始数据: {data}")
    encoded = rs_encode(data, nsym)
    print(f"编码后: {encoded.hex()} ({len(encoded)} 字节)")
    print(f"校验符号: {nsym}, 可纠正: {t} 个未知错误, {nsym} 个擦除")

    print("\n--- 2. 无错误解码 ---")
    decoded, info = rs_decode(encoded, nsym)
    print(f"校验通过: {not info['has_error']} ✓")
    print(f"数据恢复: {decoded == data}")

    print("\n--- 3. 单符号错误纠错 ---")
    corrupted = bytearray(encoded)
    corrupted[2] ^= 0x5A
    decoded, info = rs_decode(bytes(corrupted), nsym)
    print(f"错误位置: {info['error_positions']}")
    print(f"纠正结果: {'成功 ✓' if not info['failed'] else '失败 ✗'}")
    print(f"数据恢复: {decoded == data}")

    print(f"\n--- 4. {t} 个符号错误纠错 ---")
    corrupted = bytearray(encoded)
    for idx in [1, 4, 6]:
        corrupted[idx] ^= (idx + 0x30)
    decoded, info = rs_decode(bytes(corrupted), nsym)
    print(f"错误位置: {info['error_positions']}")
    print(f"纠正结果: {'成功 ✓' if not info['failed'] else '失败 ✗'}")
    print(f"数据恢复: {decoded == data}")

    print(f"\n--- 5. 超过纠错能力 ({t+1} 个错误) ---")
    corrupted = bytearray(encoded)
    for i in range(t + 1):
        corrupted[i] ^= (i + 1) * 0x11
    decoded, info = rs_decode(bytes(corrupted), nsym)
    print(f"纠正失败: {info['failed']} ✓ (预期行为)")
    if info['failure_reason']:
        print(f"失败原因: {info['failure_reason']}")

    print(f"\n--- 6. 擦除支持 (已知错误位置) ---")
    corrupted = bytearray(encoded)
    erase_pos = [0, 2, 4, 1, 3, 5]
    for pos in erase_pos:
        corrupted[pos] = 0
    decoded, info = rs_decode(bytes(corrupted), nsym, erase_pos=erase_pos)
    print(f"擦除位置: {erase_pos} ({len(erase_pos)} 个擦除)")
    print(f"纠正结果: {'成功 ✓' if not info['failed'] else '失败 ✗'}")
    print(f"数据恢复: {decoded == data}")
    print(f"  (纯擦除可纠正 {nsym} 个符号，多于未知错误的 {t} 个)")

    print(f"\n--- 7. 擦除 + 未知错误混合 ---")
    corrupted = bytearray(encoded)
    erase_pos = [0, 3]
    for pos in erase_pos:
        corrupted[pos] = 0
    corrupted[5] ^= 0xFF
    decoded, info = rs_decode(bytes(corrupted), nsym, erase_pos=erase_pos)
    print(f"擦除位置: {erase_pos}, 额外1个未知错误")
    print(f"纠正结果: {'成功 ✓' if not info['failed'] else '失败 ✗'}")
    print(f"数据恢复: {decoded == data}")
    print(f"  (2e + t_unk ≤ nsym: 2×1 + 2 ≤ 6 ✓)")

    print("\n--- 8. RS 码能力 ---")
    caps = rs_error_capability(nsym)
    for key, value in caps.items():
        print(f"  {key}: {value}")


def demo_comparison():
    print_separator("三种纠错码对比总结")

    print("\n" + "-" * 75)
    print(f"{'特性':<12} {'CRC32':<20} {'扩展汉明码':<22} {'里德-所罗门码'}")
    print("-" * 75)
    print(f"{'类型':<12} {'错误检测码':<20} {'前向纠错码(SEC-DED)':<22} {'前向纠错码'}")
    print(f"{'纠错能力':<12} {'无（仅检测）':<20} {'1比特':<22} {'t个符号(可调)'}")
    print(f"{'检错能力':<12} {'强(多种错误)':<20} {'2比特(明确区分)':<22} {'2t个符号'}")
    print(f"{'冗余度':<12} {'固定32位':<20} {'8+5=13位':<22} {'可调(2t个符号)'}")
    print(f"{'汉明距离':<12} {'—':<20} {'4':<22} {'2t+1'}")
    print(f"{'数学基础':<12} {'多项式除法':<20} {'线性分组码':<22} {'有限域+多项式插值'}")
    print("-" * 75)


def main():
    print("\n" + "=" * 70)
    print("         CRC 与纠错码工具库 - 完整演示")
    print("    CRC32 校验 | 扩展汉明码 SEC-DED | 里德-所罗门码")
    print("=" * 70)

    demo_crc32()
    demo_hamming()
    demo_reed_solomon()
    demo_comparison()

    print_separator("演示结束")
    print("\n命令行工具: python cli.py <crc32|hamming|rs> [选项]")
    print("运行测试:   python -m pytest test_all.py -v")
    print()


if __name__ == "__main__":
    main()

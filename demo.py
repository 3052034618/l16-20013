"""
CRC 与纠错码工具库 - 完整演示程序

演示内容：
1. CRC32 校验（查表法 vs 朴素法对比，错误检测演示）
2. 汉明码编码与单比特纠错
3. 里德-所罗门编解码与多符号纠错
"""

import time

from crc32 import (
    crc32_naive,
    crc32_fast,
    crc32_append,
    crc32_verify,
    crc32_error_detection_capability,
    CRC32_TABLE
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
    """打印分隔线"""
    line = "=" * 70
    if title:
        pad = (70 - len(title) - 2) // 2
        line = "=" * pad + " " + title + " " + "=" * pad
        if len(line) < 70:
            line += "="
    print("\n" + line)


def demo_crc32():
    """CRC32 演示"""
    print_separator("CRC32 校验演示")

    data = b"Hello, CRC32! This is a test message."
    print(f"\n原始数据: {data}")
    print(f"数据长度: {len(data)} 字节")

    print("\n--- 1. 查表法 vs 朴素法对比 ---")

    start = time.time()
    crc_naive = crc32_naive(data)
    time_naive = time.time() - start

    start = time.time()
    crc_fast = crc32_fast(data)
    time_fast = time.time() - start

    print(f"朴素法 CRC32: 0x{crc_naive:08X} (耗时: {time_naive*1000:.4f}ms)")
    print(f"查表法 CRC32: 0x{crc_fast:08X} (耗时: {time_fast*1000:.4f}ms)")
    print(f"结果一致: {crc_naive == crc_fast}")
    if time_fast > 0:
        print(f"速度提升: {time_naive / time_fast:.1f}x")

    print(f"\n查表法原理: 预计算 {len(CRC32_TABLE)} 个字节的 CRC 值，")
    print("每次处理一个字节而非一个比特，理论加速约 8 倍。")

    print("\n--- 2. 编码与校验 ---")
    data_with_crc = crc32_append(data, crc_fast)
    print(f"附加 CRC 后的数据长度: {len(data_with_crc)} 字节")
    print(f"CRC 值（小端序）: 0x{crc_fast:08X}")

    is_valid, extracted_data, actual_crc, expected_crc = crc32_verify(data_with_crc)
    print(f"\n校验结果: {'通过 ✓' if is_valid else '失败 ✗'}")
    print(f"  提取数据: {extracted_data}")
    print(f"  计算 CRC: 0x{actual_crc:08X}")
    print(f"  期望 CRC: 0x{expected_crc:08X}")

    print("\n--- 3. 错误检测演示 ---")
    corrupted = bytearray(data_with_crc)

    corrupted[5] ^= 0x01
    is_valid, _, actual_crc, expected_crc = crc32_verify(bytes(corrupted))
    print(f"单比特错误检测: {'检测成功 ✓' if not is_valid else '未检测到 ✗'}")

    corrupted = bytearray(data_with_crc)
    corrupted[5] ^= 0x03
    is_valid, _, actual_crc, expected_crc = crc32_verify(bytes(corrupted))
    print(f"双比特错误检测: {'检测成功 ✓' if not is_valid else '未检测到 ✗'}")

    corrupted = bytearray(data_with_crc)
    for i in range(5, 9):
        corrupted[i] ^= 0xFF
    is_valid, _, actual_crc, expected_crc = crc32_verify(bytes(corrupted))
    print(f"32位突发错误检测: {'检测成功 ✓' if not is_valid else '未检测到 ✗'}")

    print("\n--- 4. 错误检测能力 ---")
    caps = crc32_error_detection_capability()
    for key, value in caps.items():
        print(f"  {key}: {value}")


def demo_hamming():
    """汉明码演示"""
    print_separator("汉明码编码与单比特纠错演示")

    data_bits = [1, 0, 1, 1, 0, 0, 1, 0]
    print(f"\n原始数据位: {data_bits}")
    print(f"数据位数: {len(data_bits)}")

    print("\n--- 1. 编码 ---")
    encoded = hamming_encode(data_bits)
    print(f"编码后汉明码: {encoded[1:]} (位置1-indexed)")

    r = 0
    while (2 ** r) < (len(data_bits) + r + 1):
        r += 1
    print(f"校验位数: {r}")
    print(f"总码长: {len(encoded) - 1}")
    print(f"校验位位置: {[2**i for i in range(r)]}")

    print("\n--- 2. 无错误解码 ---")
    decoded, error_pos, has_error, uncorrectable = hamming_decode(encoded.copy())
    print(f"解码结果: {decoded}")
    print(f"是否有错误: {has_error}")
    print(f"数据恢复正确: {decoded == data_bits}")

    print("\n--- 3. 单比特错误纠错 ---")
    test_positions = [1, 3, 5, 7, 12]
    for pos in test_positions:
        if pos >= len(encoded):
            continue
        corrupted = encoded.copy()
        flip_bit(corrupted, pos)
        decoded, error_pos_found, has_error, uncorrectable = hamming_decode(corrupted.copy())
        success = decoded == data_bits and error_pos_found == pos
        print(f"  位置{pos:2d}错误 - 检测位置: {error_pos_found:2d}, 纠正成功: {'✓' if success else '✗'}")

    print("\n纠错原理: 每个校验位负责一组特定位置的比特，")
    print("出错时所有相关校验位都会报错，")
    print("这些校验位编号的二进制和就是错误位置。")

    print("\n--- 4. 字节数据编解码 ---")
    msg = b"Hi"
    print(f"\n原始消息: {msg}")

    blocks = hamming_encode_bytes(msg)
    print(f"编码为 {len(blocks)} 个汉明码块")
    for i, block in enumerate(blocks):
        print(f"  块{i}: {block[1:]}")

    for i in range(min(2, len(blocks))):
        flip_bit(blocks[i], 5)

    decoded_bytes, errors = hamming_decode_bytes(blocks)
    print(f"\n解码后消息: {decoded_bytes}")
    print(f"消息恢复正确: {decoded_bytes == msg}")
    for err in errors:
        if err['has_error']:
            print(f"  块{err['block']}: 位置{err['error_pos']}错误已纠正")

    print("\n--- 5. 汉明码能力 ---")
    caps = hamming_error_capability(8)
    for key, value in caps.items():
        print(f"  {key}: {value}")


def demo_reed_solomon():
    """里德-所罗门码演示"""
    print_separator("里德-所罗门编解码与多符号纠错演示")

    print("\nGF(2^8) 有限域测试:")
    print(f"  85 + 57 = {GF256.add(85, 57)} (异或)")
    print(f"  85 × 57 = {GF256.mul(85, 57)} (查表乘法)")

    data = b"Hello RS!"
    nsym = 6
    t = nsym // 2

    print(f"\n--- 1. 编码 ---")
    print(f"原始数据: {data}")
    print(f"数据长度: {len(data)} 字节")
    print(f"校验符号数: {nsym}")
    print(f"可纠正错误数: {t} 个符号")

    encoded = rs_encode(data, nsym)
    print(f"编码后长度: {len(encoded)} 字节")
    print(f"编码数据: {encoded.hex()}")

    print("\n--- 2. 无错误解码 ---")
    decoded, has_error, error_positions, error_values, failed = rs_decode(encoded, nsym)
    print(f"解码结果: {decoded}")
    print(f"是否有错误: {has_error}")
    print(f"数据恢复正确: {decoded == data}")

    print(f"\n--- 3. 单符号错误纠错 ({t} 个错误以内) ---")
    corrupted = bytearray(encoded)
    corrupted[2] ^= 0x5A

    decoded, has_error, error_positions, error_values, failed = rs_decode(bytes(corrupted), nsym)
    print(f"  错误位置: {error_positions}")
    print(f"  错误值: {[hex(v) for v in error_values]}")
    print(f"  纠正失败: {failed}")
    print(f"  数据恢复正确: {decoded == data}")

    print(f"\n--- 4. {t} 个符号错误纠错 (最大纠错能力) ---")
    corrupted = bytearray(encoded)
    error_indices = [1, 4, 6]
    for idx in error_indices:
        if idx < len(corrupted):
            corrupted[idx] ^= (idx + 0x30)

    decoded, has_error, error_positions, error_values, failed = rs_decode(bytes(corrupted), nsym)
    print(f"  注入错误位置: {error_indices[:len(error_positions)]}")
    print(f"  检测到错误位置: {error_positions}")
    print(f"  错误值: {[hex(v) for v in error_values]}")
    print(f"  纠正失败: {failed}")
    print(f"  数据恢复正确: {decoded == data}")

    print(f"\n--- 5. 超过纠错能力 ({t+1} 个错误) ---")
    corrupted = bytearray(encoded)
    for i in range(t + 1):
        if i < len(corrupted):
            corrupted[i] ^= (i + 1) * 0x11

    decoded, has_error, error_positions, error_values, failed = rs_decode(bytes(corrupted), nsym)
    print(f"  检测到错误数: {len(error_positions)}")
    print(f"  纠正失败: {failed}")
    print(f"  数据恢复正确: {decoded == data}")
    print(f"  (超过 {t} 个错误时，RS 码无法保证正确纠错)")

    print("\n--- 6. 里德-所罗门码原理 ---")
    print("  核心思想: 将数据看作多项式的系数，")
    print("  通过添加校验符号（相当于在更多点上求值），")
    print("  使得即使部分点被破坏，仍能通过插值恢复原始多项式。")
    print("  2t 个校验符号可以纠正 t 个符号错误。")

    print("\n--- 7. RS 码能力 ---")
    caps = rs_error_capability(nsym)
    for key, value in caps.items():
        print(f"  {key}: {value}")


def demo_comparison():
    """三种编码方式对比"""
    print_separator("三种纠错码对比总结")

    print("\n" + "-" * 70)
    print(f"{'特性':<15} {'CRC32':<20} {'汉明码':<20} {'里德-所罗门'}")
    print("-" * 70)
    print(f"{'类型':<15} {'错误检测码':<20} {'前向纠错码':<20} {'前向纠错码'}")
    print(f"{'纠错能力':<15} {'无（仅检测）':<20} {'1比特':<20} {'t个符号（可调）'}")
    print(f"{'检错能力':<15} {'强（多种错误）':<20} {'2比特':<20} {'2t个符号'}")
    print(f"{'冗余度':<15} {'固定32位':<20} {'约25%':<20} {'可调（2t个符号）'}")
    print(f"{'适用场景':<15} {'数据完整性校验':<20} {'内存/存储纠错':<20} {'通信/存储纠错'}")
    print(f"{'数学基础':<15} {'多项式除法':<20} {'线性分组码':<20} {'有限域+多项式插值'}")
    print("-" * 70)

    print("\n码率说明:")
    print("  CRC32:  附加 32 位校验，码率 = n/(n+32)，数据越长码率越高")
    print("  汉明码: 8位数据需要4位校验，码率 = 8/12 ≈ 66.7%")
    print("  RS码:   2t个校验符号，码率 = k/(k+2t)，k 是数据长度")


def main():
    """主函数"""
    print("\n" + "=" * 70)
    print("         CRC 与纠错码工具库 - 完整演示")
    print("    CRC32 校验 | 汉明码纠错 | 里德-所罗门码")
    print("=" * 70)

    demo_crc32()
    demo_hamming()
    demo_reed_solomon()
    demo_comparison()

    print_separator("演示结束")
    print("\n详细实现请参考各模块文件:")
    print("  - crc32.py: CRC32 查表法实现")
    print("  - hamming.py: 汉明码编解码")
    print("  - reed_solomon.py: 里德-所罗门编解码")
    print()


if __name__ == "__main__":
    main()

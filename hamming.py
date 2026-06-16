"""
汉明码 (Hamming Code) 模块 - 编码与单比特纠错

汉明码原理：
- 在数据位之间插入校验位，使得每个校验位负责一组特定的数据位
- 通过校验位的奇偶性错误组合（称为"伴随式"或"校正子"），可以精确定位出错的比特位
- 能纠正 1 个比特错误，检测 2 个比特错误（使用扩展汉明码时）

校验位排布规则（1-indexed）：
- 位置 2^k (1, 2, 4, 8, 16, ...) 放置校验位
- 其余位置放置数据位
- 第 i 个校验位（位置 2^(i-1)）负责所有位置编号中第 i 位为 1 的比特位
"""

import math


def hamming_encode(data_bits: list) -> list:
    """
    汉明码编码

    将数据位编码为汉明码，插入校验位。
    使用偶校验（parity）。

    Args:
        data_bits: 数据位列表（0/1 整数）

    Returns:
        编码后的汉明码比特列表（第 0 位未使用，从第 1 位开始）
    """
    m = len(data_bits)
    r = 0
    while (2 ** r) < (m + r + 1):
        r += 1

    total_bits = m + r
    hamming = [0] * (total_bits + 1)

    data_index = 0
    for i in range(1, total_bits + 1):
        if (i & (i - 1)) == 0:
            pass
        else:
            hamming[i] = data_bits[data_index]
            data_index += 1

    for i in range(r):
        parity_pos = 2 ** i
        parity = 0
        for j in range(parity_pos, total_bits + 1):
            if j & parity_pos:
                parity ^= hamming[j]
        hamming[parity_pos] = parity

    return hamming


def hamming_decode(hamming_bits: list) -> tuple:
    """
    汉明码解码与纠错

    检测并纠正单比特错误，返回原始数据。

    Args:
        hamming_bits: 汉明码比特列表（从第 1 位开始）

    Returns:
        (数据位列表, 错误位置, 是否有错误, 是否不可纠正)
        - 错误位置: 0 表示无错误，否则为出错的比特位置（1-indexed）
        - 不可纠正: True 表示检测到多位错误但无法纠正
    """
    total_bits = len(hamming_bits) - 1
    r = 0
    while (2 ** r) <= total_bits:
        r += 1

    error_pos = 0
    for i in range(r):
        parity_pos = 2 ** i
        parity = 0
        for j in range(parity_pos, total_bits + 1):
            if j & parity_pos:
                parity ^= hamming_bits[j]
        if parity != 0:
            error_pos += parity_pos

    has_error = error_pos > 0
    uncorrectable = False

    if has_error:
        if error_pos > total_bits:
            uncorrectable = True
        else:
            hamming_bits[error_pos] ^= 1

    data_bits = []
    for i in range(1, total_bits + 1):
        if (i & (i - 1)) != 0:
            data_bits.append(hamming_bits[i])

    return data_bits, error_pos, has_error, uncorrectable


def hamming_encode_bytes(data: bytes) -> list:
    """
    对字节数据进行汉明编码

    将每个字节编码为一个汉明码块。
    8 位数据需要 4 位校验位，共 12 位。

    Args:
        data: 输入字节数据

    Returns:
        汉明码块列表，每个块是一个比特列表
    """
    blocks = []
    for byte in data:
        bits = [(byte >> (7 - i)) & 1 for i in range(8)]
        encoded = hamming_encode(bits)
        blocks.append(encoded)
    return blocks


def hamming_decode_bytes(blocks: list) -> tuple:
    """
    对汉明码块列表进行解码，恢复字节数据

    Args:
        blocks: 汉明码块列表

    Returns:
        (恢复的字节数据, 错误信息列表)
    """
    result_bytes = []
    errors = []

    for block_idx, block in enumerate(blocks):
        block_copy = block.copy()
        data_bits, error_pos, has_error, uncorrectable = hamming_decode(block_copy)

        byte_val = 0
        for bit in data_bits:
            byte_val = (byte_val << 1) | bit

        result_bytes.append(byte_val)
        errors.append({
            'block': block_idx,
            'error_pos': error_pos,
            'has_error': has_error,
            'uncorrectable': uncorrectable
        })

    return bytes(result_bytes), errors


def flip_bit(bits: list, pos: int) -> None:
    """
    翻转指定位置的比特（模拟传输错误）

    Args:
        bits: 比特列表
        pos: 位置（1-indexed）
    """
    if 1 <= pos < len(bits):
        bits[pos] ^= 1


def hamming_error_capability(m: int = 8) -> dict:
    """
    返回汉明码的错误检测和纠错能力

    Args:
        m: 数据位数量

    Returns:
        能力说明字典
    """
    r = 0
    while (2 ** r) < (m + r + 1):
        r += 1

    return {
        "数据位数": m,
        "校验位数": r,
        "总码长": m + r,
        "码率": f"{m}/{m + r} ≈ {m / (m + r):.2f}",
        "纠错能力": "可纠正 1 个比特错误",
        "检错能力": "可检测 2 个比特错误（但无法区分是1位还是2位错，因此默认只纠正1位）",
        "最小汉明距离": 3,
        "原理说明": "通过校验位的组合定位错误位置。每个校验位检查一组特定位置的比特，"
                    "错误位置的二进制表示就是所有出错校验位的编号之和。"
    }

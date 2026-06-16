"""
CRC32 校验模块 - 查表法加速实现

标准 CRC32 多项式: 0x04C11DB7 (G(x) = x^32 + x^26 + x^23 + x^22 + x^16 + x^12 + x^11 + x^10 + x^8 + x^7 + x^5 + x^4 + x^2 + x + 1)
"""


def _crc32_generate_table(polynomial: int = 0x04C11DB7) -> list:
    """
    生成 CRC32 查找表

    对于每个字节(0-255)，预先计算其对应的 CRC32 值。
    原理：将每个字节看作一个 8 位消息，计算其 CRC32，
    后续可以将大消息按字节拆分，通过查表快速合并结果。

    Args:
        polynomial: CRC32 多项式（默认标准 0x04C11DB7）

    Returns:
        长度为 256 的查找表
    """
    table = []
    for i in range(256):
        crc = i << 24
        for _ in range(8):
            if crc & 0x80000000:
                crc = (crc << 1) ^ polynomial
            else:
                crc = crc << 1
            crc &= 0xFFFFFFFF
        table.append(crc)
    return table


CRC32_TABLE = _crc32_generate_table()


def crc32_naive(data: bytes, polynomial: int = 0x04C11DB7, init_value: int = 0xFFFFFFFF) -> int:
    """
    朴素 CRC32 实现（逐位计算）- 用于教学对比

    直接模拟多项式除法：
    - 将数据左移 32 位（相当于乘以 x^32）
    - 逐位与多项式进行模 2 除法（异或）

    Args:
        data: 输入字节数据
        polynomial: CRC32 多项式
        init_value: 初始值（预置）

    Returns:
        32 位 CRC 值
    """
    crc = init_value
    for byte in data:
        crc ^= byte << 24
        for _ in range(8):
            if crc & 0x80000000:
                crc = (crc << 1) ^ polynomial
            else:
                crc = crc << 1
            crc &= 0xFFFFFFFF
    return crc ^ 0xFFFFFFFF


def crc32_fast(data: bytes, init_value: int = 0xFFFFFFFF) -> int:
    """
    查表法 CRC32 实现 - 逐字节查表加速

    核心思想：预先计算每个字节对应的 CRC32 增量，
    实际计算时每次处理一个字节，而不是一个比特，
    速度提升约 8 倍。

    公式：CRC(message) = CRC(CRC(message[:-1]) << 8) XOR message[-1] 的 CRC

    Args:
        data: 输入字节数据
        init_value: 初始值（预置）

    Returns:
        32 位 CRC 值
    """
    crc = init_value
    for byte in data:
        index = ((crc >> 24) ^ byte) & 0xFF
        crc = ((crc << 8) ^ CRC32_TABLE[index]) & 0xFFFFFFFF
    return crc ^ 0xFFFFFFFF


def crc32_append(data: bytes, crc_value: int) -> bytes:
    """
    将 CRC32 值追加到数据末尾（小端序）

    Args:
        data: 原始数据
        crc_value: CRC32 值

    Returns:
        追加了 CRC 的数据
    """
    return data + crc_value.to_bytes(4, byteorder='little')


def crc32_verify(data_with_crc: bytes) -> tuple:
    """
    验证带有 CRC32 的数据

    Args:
        data_with_crc: 带有 CRC32 校验码的数据（最后 4 字节是 CRC）

    Returns:
        (是否正确, 原始数据, 计算出的CRC, 附加的CRC)
    """
    if len(data_with_crc) < 4:
        return False, b'', 0, 0

    data = data_with_crc[:-4]
    expected_crc = int.from_bytes(data_with_crc[-4:], byteorder='little')
    actual_crc = crc32_fast(data)

    return actual_crc == expected_crc, data, actual_crc, expected_crc


def crc32_error_detection_capability() -> dict:
    """
    返回 CRC32 的错误检测能力说明

    Returns:
        错误检测能力字典
    """
    return {
        "单比特错误": "可检测全部 1 位错误",
        "双比特错误": "可检测全部 2 位错误（码距 ≥ 3）",
        "奇数个错误": "可检测全部奇数个错误（因多项式含 x+1 因子）",
        "突发错误长度≤32": "可检测全部长度不超过 32 的突发错误",
        "突发错误长度>32": "可检测大部分长度超过 32 的突发错误",
        "检测能力总结": "32 位 CRC 可检测：所有 1、2、3 位错误，所有奇数位错误，所有 ≤32 位突发错误，以及大部分更长的突发错误",
        "纠错能力": "CRC32 本身不具备纠错能力，仅用于错误检测"
    }

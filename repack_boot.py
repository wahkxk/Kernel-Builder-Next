#!/usr/bin/env python3
"""
将编译好的 Image.gz (或 Image.gz-dtb) 重打包进 Redmi Note 11 Pro/Pro+ (pissarro)
原版 Android Boot Image v2 的 boot.img，保留原厂 ramdisk、cmdline 与 dtb。

用法:
    python repack_boot.py <原版boot.img路径> <新内核Image.gz路径> [输出boot_ksun.img路径]
"""

import hashlib
import os
import struct
import sys


def align(size: int, page_size: int) -> int:
    return ((size + page_size - 1) // page_size) * page_size


def repack_boot_v2(orig_boot_path: str, new_kernel_path: str, out_boot_path: str) -> None:
    with open(orig_boot_path, "rb") as f:
        orig = f.read()

    if orig[:8] != b"ANDROID!":
        raise ValueError("输入文件不是有效的 Android boot.img (缺少 ANDROID! 魔数)")

    # 解析 Android Boot Header v2 字段
    (
        kernel_size,
        kernel_addr,
        ramdisk_size,
        ramdisk_addr,
        second_size,
        second_addr,
        tags_addr,
        page_size,
        header_version,
        os_version,
    ) = struct.unpack("<10I", orig[8:48])

    if header_version != 2:
        raise ValueError(f"本脚本针对 Boot Header v2 编写，当前镜像版本为 v{header_version}")

    recovery_dtbo_size, recovery_dtbo_offset, header_size, dtb_size, dtb_addr = struct.unpack(
        "<IQIIQ", orig[1632:1660]
    )

    # 提取原版各段数据
    off = page_size
    off += align(kernel_size, page_size)

    ramdisk = orig[off : off + ramdisk_size]
    off += align(ramdisk_size, page_size)

    second = orig[off : off + second_size]
    off += align(second_size, page_size)

    recovery_dtbo = orig[off : off + recovery_dtbo_size]
    off += align(recovery_dtbo_size, page_size)

    dtb = orig[off : off + dtb_size]

    with open(new_kernel_path, "rb") as f:
        new_kernel = f.read()

    new_kernel_size = len(new_kernel)

    # 重新计算 SHA1 ID (Android mkbootimg 标准)
    sha = hashlib.sha1()
    for blob in (new_kernel, ramdisk, second):
        sha.update(blob)
        sha.update(struct.pack("<I", len(blob)))
    if recovery_dtbo_size > 0:
        sha.update(recovery_dtbo)
        sha.update(struct.pack("<I", recovery_dtbo_size))
    if dtb_size > 0:
        sha.update(dtb)
        sha.update(struct.pack("<I", dtb_size))
    new_id = sha.digest().ljust(32, b"\x00")

    # 构造新 Header (保留原厂所有地址、cmdline、os_version 等字段)
    header = bytearray(orig[:page_size])
    struct.pack_into("<I", header, 8, new_kernel_size)
    header[576:608] = new_id

    if recovery_dtbo_size > 0:
        new_dtbo_off = (
            page_size
            + align(new_kernel_size, page_size)
            + align(ramdisk_size, page_size)
            + align(second_size, page_size)
        )
        struct.pack_into("<Q", header, 1636, new_dtbo_off)

    # 拼接新 boot.img (不附加失效的旧 AVBf 签名尾)
    def pad(blob: bytes) -> bytes:
        rem = len(blob) % page_size
        return blob if rem == 0 else blob + b"\x00" * (page_size - rem)

    parts = [bytes(header), pad(new_kernel)]
    if ramdisk_size > 0:
        parts.append(pad(ramdisk))
    if second_size > 0:
        parts.append(pad(second))
    if recovery_dtbo_size > 0:
        parts.append(pad(recovery_dtbo))
    if dtb_size > 0:
        parts.append(pad(dtb))

    out_data = b"".join(parts)
    with open(out_boot_path, "wb") as f:
        f.write(out_data)

    print(f"重打包完成: {out_boot_path}")
    print(f"  原内核大小: {kernel_size} 字节 -> 新内核大小: {new_kernel_size} 字节")
    print(f"  保留原厂 ramdisk ({ramdisk_size} 字节) 与 dtb ({dtb_size} 字节)")
    print(f"  输出镜像大小: {len(out_data)} 字节 ({len(out_data) / 1024 / 1024:.2f} MB)")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("用法: python repack_boot.py <原版boot.img> <新内核Image.gz> [输出boot_ksun.img]")
        sys.exit(1)
    orig_boot = sys.argv[1]
    new_kern = sys.argv[2]
    out_boot = sys.argv[3] if len(sys.argv) >= 4 else os.path.join(os.path.dirname(orig_boot), "boot_ksun.img")
    repack_boot_v2(orig_boot, new_kern, out_boot)

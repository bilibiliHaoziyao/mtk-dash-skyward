#!/usr/bin/env python3
"""校验最终镜像 Skyward OS4.0.img 的完整性（不依赖基础镜像）。

用法：python scripts/verify_final.py ["Skyward OS4.0.img"]
依赖：zstandard、capstone。
"""
import hashlib
import os
import struct
import sys
import tomllib

import capstone
import zstandard

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from repack_cpio import parse  # noqa: E402

SHA_IMG = 'ae074dfc7745af63881a8d528ae52348388f6a3b555fda75f6fe2920b2a36b90'
SHA_TOML = 'e9134c9adb506d4c'
SHA_WPA = 'e107c7afb00031a12f3fdd9b7d22f104b425547ea48460a4ad560f697466ad05'
SHA_WLAN = '6432b8fb4ed6588b96f4bebcbd701f8222c22286c906de5e375f8d00187280cd'
TOTAL = 67108864
PAGE = 4096
WPA_OFF = 0x2f1ba4
WPA_ENTRY = 'system/bin/wpa_supplicant'
TOML_ENTRY = 'skyward/device.toml'
WLAN_ENTRY = 'lib/modules/wlan_drv_gen4m_6991_6639_new9gen2.ko'


def main():
    img = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'Skyward OS4.0.img')
    d = open(img, 'rb').read()
    assert len(d) == TOTAL, len(d)
    assert hashlib.sha256(d).hexdigest() == SHA_IMG, '镜像 sha256 不匹配'
    ver, page, ka, ra, vs = struct.unpack_from('<5I', d, 8)
    assert ver == 4 and page == PAGE
    o = 8 + 20 + 2048 + 4 + 16
    hsize, dtbsize = struct.unpack_from('<II', d, o)
    o += 8 + 8
    vrt_size, vrt_num, vrt_esize, bfc = struct.unpack_from('<IIII', d, o)
    dtb_off = (page + vs + page - 1) // page * page
    tbl = (dtb_off + dtbsize + page - 1) // page * page
    ents = []
    for i in range(vrt_num):
        e = d[tbl + i * vrt_esize:tbl + (i + 1) * vrt_esize]
        sz, off, typ = struct.unpack_from('<III', e, 0)
        ents.append((typ, sz, off, d[page + off:page + off + sz]))
    assert [x[0] for x in ents] == [1, 2]
    raw = zstandard.ZstdDecompressor().decompress(ents[1][3], max_output_size=1 << 30)
    entries = parse(raw)
    assert len(entries) == 909 and entries[-1]['name'] == 'TRAILER!!!'
    byname = {e['name']: e for e in entries}
    toml_bytes = byname[TOML_ENTRY]['data']
    assert hashlib.sha256(toml_bytes).hexdigest().startswith(SHA_TOML)
    cfg = tomllib.loads(toml_bytes.decode('utf-8'))
    assert cfg['wlan']['supplicant'] == '/system/bin/wpa_supplicant'
    assert cfg['wlan']['libraries'] == ['/mnt/system/system/lib64/bootstrap', '/mnt/system/system/lib64',
                                        '/vendor/lib64', '/system/lib64']
    wpa = byname[WPA_ENTRY]
    assert wpa['mode'] == 0o100755 and len(wpa['data']) == 3601352
    assert hashlib.sha256(wpa['data']).hexdigest() == SHA_WPA
    assert wpa['data'][WPA_OFF:WPA_OFF + 4].hex() == 'e0031f2a'
    md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
    ni = next(md.disasm(wpa['data'][WPA_OFF:WPA_OFF + 4], WPA_OFF))
    assert (ni.mnemonic, ni.op_str) == ('mov', 'w0, wzr')
    wlan = byname[WLAN_ENTRY]['data']
    assert hashlib.sha256(wlan).hexdigest() == SHA_WLAN
    for va, h in [(0x25d414, 'e00313aa'), (0x25d418, 'e402fc97'), (0x25d41c, 'ee000014')]:
        off = 0x5d000 + va
        assert wlan[off:off + 4].hex() == h
    print('OK: Skyward OS4.0.img sha256', SHA_IMG)
    print('  entries=909; device.toml sha prefix', SHA_TOML, '; wpa patched sha', SHA_WPA[:16], '; wlan_drv', SHA_WLAN[:16])


if __name__ == '__main__':
    main()

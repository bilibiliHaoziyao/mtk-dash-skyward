#!/usr/bin/env python3
"""构建 Skyward OS4.0.img：在基础版镜像上修复 Skyward Recovery 的 WLAN / wpa_supplicant。

基础镜像为历史版本（SHA256 见 BASE_IMAGE_SHA）；输出最终镜像 Skyward OS4.0.img。改动只有两部分：
  A. 向 recovery cpio 增加 /system/bin/wpa_supplicant（patches/wpa_supplicant.patched，4 字节补丁）；
  B. 修改 skyward/device.toml 的 [wlan] supplicant 与 libraries 两项。
驱动 ko、platform fragment、dtb 保持不变。

用法：python scripts/build_image.py [BASE_IMAGE] [OUTPUT_IMAGE]
      默认读取项目根目录 base.img，输出 Skyward OS4.0.img
"""
import hashlib
import os
import struct
import sys

import zstandard

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from repack_cpio import parse, emit  # noqa: E402

PAGE = 4096
TOTAL = 67108864
BASE22_SHA = '403eec97ebc5c164986dbeb605bf093693e32831bf9a1af9279b73922a9f1ccd'
WLAN_ENTRY = 'lib/modules/wlan_drv_gen4m_6991_6639_new9gen2.ko'
WLAN22_SHA = '6432b8fb4ed6588b96f4bebcbd701f8222c22286c906de5e375f8d00187280cd'
TOML_ENTRY = 'skyward/device.toml'
WPA_ENTRY = 'system/bin/wpa_supplicant'
WPA_SRC = os.path.join(ROOT, 'patches', 'wpa_supplicant.patched')
WPA_PATCHED_SHA = 'e107c7afb00031a12f3fdd9b7d22f104b425547ea48460a4ad560f697466ad05'
WPA_PATCH_OFF = 0x2f1ba4
WPA_PATCH_OLD = bytes.fromhex('83630194')   # bl AServiceManager_addService
WPA_PATCH_NEW = bytes.fromhex('e0031f2a')   # mov w0, wzr


def al(x):
    return (x + PAGE - 1) // PAGE * PAGE


def pieces(d):
    ver, page, ka, ra, vs = struct.unpack_from('<5I', d, 8)
    o = 8 + 20 + 2048 + 4 + 16
    hsize, dtbsize = struct.unpack_from('<II', d, o)
    o += 8 + 8
    vrt_size, vrt_num, vrt_esize, bfc = struct.unpack_from('<IIII', d, o)
    dtb_off = al(page + vs)
    dtb = d[dtb_off:dtb_off + dtbsize]
    tbl = al(dtb_off + dtbsize)
    ents = []
    for i in range(vrt_num):
        e = d[tbl + i * vrt_esize:tbl + (i + 1) * vrt_esize]
        sz, off, typ = struct.unpack_from('<III', e, 0)
        ents.append(dict(size=sz, off=off, type=typ, data=d[page + off:page + off + sz]))
    return dict(ver=ver, page=page, vs=vs, dtb=dtb, dtbsize=dtbsize,
                vrt_esize=vrt_esize, vrt_num=vrt_num, ents=ents, header=d[:PAGE])


def main():
    base = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'base.img')
    out_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, 'Skyward OS4.0.img')
    d = open(base, 'rb').read()
    assert len(d) == TOTAL and hashlib.sha256(d).hexdigest() == BASE22_SHA, 'base image sha256 mismatch'
    p = pieces(d)
    assert p['ver'] == 4 and p['page'] == PAGE
    assert [e['type'] for e in p['ents']] == [1, 2]
    print('base image', len(d), 'bytes, fragments:', [(e['type'], e['size'], e['off']) for e in p['ents']])

    dctx = zstandard.ZstdDecompressor()
    rec_raw = dctx.decompress(p['ents'][1]['data'], max_output_size=1 << 30)
    entries = parse(rec_raw)
    assert entries[-1]['name'] == 'TRAILER!!!'

    # 驱动 ko 保持底图补丁版不动
    wlan = [e for e in entries if e['name'] == WLAN_ENTRY][0]
    assert hashlib.sha256(wlan['data']).hexdigest() == WLAN22_SHA, 'wlan_drv sha mismatch'

    # ---- A. 复制 patched wpa_supplicant 进 recovery ramdisk ----
    assert not any(e['name'] == WPA_ENTRY for e in entries), WPA_ENTRY + ' already exists'
    wpa = bytearray(open(WPA_SRC, 'rb').read())
    assert len(wpa) == 3601352, len(wpa)
    assert bytes(wpa[WPA_PATCH_OFF:WPA_PATCH_OFF + 4]) == WPA_PATCH_NEW, wpa[WPA_PATCH_OFF:WPA_PATCH_OFF + 4].hex()
    assert hashlib.sha256(wpa).hexdigest() == WPA_PATCHED_SHA, 'wpa_supplicant.patched sha mismatch'
    new_ino = max(e['ino'] for e in entries) + 1
    wpa_entry = dict(ino=new_ino, mode=0o100755, uid=0, gid=0, nlink=1, mtime=0, fsize=len(wpa),
                     devmaj=0, devmin=0, rdevmaj=0, rdevmin=0, chk=0, name=WPA_ENTRY, data=bytes(wpa))
    trailer = entries.pop()  # TRAILER!!!
    entries.append(wpa_entry)
    entries.append(trailer)
    print('add %s: %d bytes, ino %d, mode 0755' % (WPA_ENTRY, len(wpa), new_ino))

    # ---- B. 改 skyward/device.toml ----
    toml_ent = [e for e in entries if e['name'] == TOML_ENTRY][0]
    text = toml_ent['data'].decode('utf-8')
    wlan_at = text.index('\n[wlan]\n')
    head, tail = text[:wlan_at], text[wlan_at:]
    old_sup = 'supplicant = "/vendor/bin/hw/wpa_supplicant"'
    new_sup = 'supplicant = "/system/bin/wpa_supplicant"'
    assert tail.count(old_sup) == 1, tail.count(old_sup)
    tail = tail.replace(old_sup, new_sup, 1)
    old_libs = 'libraries = ["/system/lib64", "/vendor/lib64"]'
    new_libs = ('libraries = ["/mnt/system/system/lib64/bootstrap", "/mnt/system/system/lib64", '
                '"/vendor/lib64", "/system/lib64"]')
    assert tail.count(old_libs) == 1, tail.count(old_libs)
    tail = tail.replace(old_libs, new_libs, 1)
    text = head + tail
    toml_ent['data'] = text.encode('utf-8')
    toml_ent['fsize'] = len(toml_ent['data'])
    print('patched %s: supplicant -> %s' % (TOML_ENTRY, new_sup))
    print('  libraries -> %s' % new_libs)

    new_cpio = emit(entries)
    print('patched recovery cpio:', len(new_cpio), 'bytes,', len(entries), 'entries')
    cctx = zstandard.ZstdCompressor(level=19, write_checksum=False,
                                    write_content_size=False, write_dict_id=False)
    new_zst = cctx.compress(new_cpio)
    print('new type2 fragment (zstd -19):', len(new_zst), '(was %d)' % p['ents'][1]['size'])

    plat_c = p['ents'][0]['data']
    out = bytearray(p['header'])
    struct.pack_into('<I', out, 8 + 16, len(plat_c) + len(new_zst))
    out += plat_c
    out += new_zst
    out += b'\0' * (al(len(out)) - len(out))
    out += p['dtb']
    out += b'\0' * (al(len(out)) - len(out))
    vrt_esize = p['vrt_esize']
    for sz, off, typ in ((len(plat_c), 0, 1), (len(new_zst), len(plat_c), 2)):
        raw2 = bytearray(vrt_esize)
        struct.pack_into('<III', raw2, 0, sz, off, typ)
        if typ == 2:
            raw2[12:12 + 32] = b'recovery' + b'\0' * 24
        out += raw2
    assert len(out) <= len(d), (len(out), len(d))
    print('used %d / %d bytes, slack %d' % (len(out), len(d), len(d) - len(out)))
    out += b'\0' * (len(d) - len(out))
    open(out_path, 'wb').write(out)
    print('wrote', out_path, len(out), hashlib.sha256(out).hexdigest())


if __name__ == '__main__':
    main()

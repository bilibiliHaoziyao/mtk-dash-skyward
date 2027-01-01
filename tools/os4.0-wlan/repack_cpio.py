#!/usr/bin/env python3
"""Replace one file inside a newc cpio archive, keeping every other entry
byte-for-byte and keeping all metadata (mode, uid, gid, mtime, ino, nlink).
Usage: repack_cpio.py <in.cpio> <out.cpio> <name-in-archive> <new-content-file>"""
import sys, os, stat

def parse(d):
    entries = []
    off = 0
    while True:
        assert d[off:off+6] == b'070701', f'bad magic at {off}'
        f = [int(d[off+6+i*8:off+6+(i+1)*8], 16) for i in range(13)]
        ino, mode, uid, gid, nlink, mtime, fsize, devmaj, devmin, rdevmaj, rdevmin, namesize, chk = f
        name = d[off+110:off+110+namesize-1].decode('utf-8', 'replace')
        dataoff = (off+110+namesize+3) & ~3
        nxt = (dataoff+fsize+3) & ~3
        entries.append(dict(ino=ino, mode=mode, uid=uid, gid=gid, nlink=nlink, mtime=mtime,
                            fsize=fsize, devmaj=devmaj, devmin=devmin, rdevmaj=rdevmaj,
                            rdevmin=rdevmin, chk=chk, name=name, data=d[dataoff:dataoff+fsize]))
        off = nxt
        if name == 'TRAILER!!!':
            break
    assert off == len(d), f'leftover {len(d)-off}'
    return entries

def emit(entries):
    out = bytearray()
    for e in entries:
        name = e['name'].encode()
        hdr = b'070701' + b''.join(f'{v:08x}'.encode() for v in (
            e['ino'], e['mode'], e['uid'], e['gid'], e['nlink'], e['mtime'],
            len(e['data']), e['devmaj'], e['devmin'], e['rdevmaj'], e['rdevmin'],
            len(name)+1, e['chk']))
        out += hdr + name + b'\0'
        out += b'\0' * ((-len(out)) % 4)
        out += e['data']
        out += b'\0' * ((-len(out)) % 4)
    return bytes(out)

def main():
    src, dst, target, content = sys.argv[1:5]
    entries = parse(open(src, 'rb').read())
    new = open(content, 'rb').read()
    hit = 0
    for e in entries:
        if e['name'] == target:
            e['data'] = new
            hit += 1
    assert hit == 1, f'{target}: found {hit} times'
    data = emit(entries)
    open(dst, 'wb').write(data)
    print(f'wrote {dst} {len(data)} bytes; {target} {len(new)} bytes; {len(entries)} entries')

if __name__ == '__main__':
    main()

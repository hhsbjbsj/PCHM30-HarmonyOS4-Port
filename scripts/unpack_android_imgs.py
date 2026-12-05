#!/usr/bin/env python3
"""Pure-Python Android sparse image unsparser (simg2img) + super.img dynamic partition extractor (lpunpack)."""
import os, struct, sys

SPARSE_MAGIC = 0xED26FF3A
LP_GEOM_MAGIC = 0x616C4467
LP_META_MAGIC = 0x414C5030

def is_sparse(path):
    with open(path, "rb") as f:
        b = f.read(4)
    return len(b) == 4 and struct.unpack("<I", b)[0] == SPARSE_MAGIC

def unsparse(src, dst):
    with open(src, "rb") as fin:
        hdr = fin.read(28)
        magic, maj, minv, fhdr_sz, chdr_sz, blk_sz, total_blks, total_chunks, checksum = struct.unpack("<IHHHHIIII", hdr)
        assert magic == SPARSE_MAGIC, f"Not sparse: {hex(magic)}"
        if fhdr_sz > 28:
            fin.seek(fhdr_sz)
        total_size = blk_sz * total_blks
        print(f"  unsparse {os.path.basename(src)}: {total_chunks} chunks, blk={blk_sz}, raw={total_size/1024/1024:.1f} MiB", flush=True)
        with open(dst, "wb") as fout:
            fout.truncate(total_size)
            out_pos = 0
            for _ in range(total_chunks):
                ch = fin.read(12)
                ctype, res, cblks, ctot = struct.unpack("<HHII", ch)
                if chdr_sz > 12:
                    fin.seek(chdr_sz - 12, os.SEEK_CUR)
                data_sz = ctot - chdr_sz
                out_bytes = cblks * blk_sz
                if ctype == 0xCAC1:  # RAW
                    fout.seek(out_pos)
                    rem = data_sz
                    while rem > 0:
                        buf = fin.read(min(rem, 8 * 1024 * 1024))
                        if not buf:
                            break
                        fout.write(buf)
                        rem -= len(buf)
                elif ctype == 0xCAC2:  # FILL
                    fill_val = fin.read(4)
                    if fill_val != b"\x00\x00\x00\x00":
                        fout.seek(out_pos)
                        pat = fill_val * (min(out_bytes, 4 * 1024 * 1024) // 4)
                        rem = out_bytes
                        while rem > 0:
                            w = min(rem, len(pat))
                            fout.write(pat[:w])
                            rem -= w
                    if data_sz > 4:
                        fin.seek(data_sz - 4, os.SEEK_CUR)
                elif ctype == 0xCAC3:  # DONT_CARE
                    if data_sz > 0:
                        fin.seek(data_sz, os.SEEK_CUR)
                elif ctype == 0xCAC4:  # CRC32
                    fin.seek(data_sz, os.SEEK_CUR)
                    out_bytes = 0
                else:
                    raise ValueError(f"Unknown sparse chunk type {hex(ctype)}")
                out_pos += out_bytes

def parse_lp_metadata(super_path):
    with open(super_path, "rb") as f:
        # Check geometry at 4096 or 8192
        geom_off = None
        for off in (4096, 8192):
            f.seek(off)
            if struct.unpack("<I", f.read(4))[0] == LP_GEOM_MAGIC:
                geom_off = off
                break
        if geom_off is None:
            raise ValueError("LP geometry magic not found in super image")
        f.seek(geom_off)
        g = f.read(52)
        gmagic, gsz, _, max_meta_sz, slot_cnt, lba_sz = struct.unpack("<II32sIII", g)
        # Primary metadata starts at 12288 (4096 + 4096*2)
        meta_off = geom_off + 8192
        f.seek(meta_off)
        mh = f.read(256)
        mmagic, mmaj, mmin, hsz = struct.unpack_from("<IHHI", mh, 0)
        assert mmagic == LP_META_MAGIC, f"Bad LP metadata magic {hex(mmagic)} at {meta_off}"
        # Table descriptors start at offset 80 in LpMetadataHeader (v10.0)
        # Header: magic(4), maj(2), min(2), hsz(4), hchk(32), tables_sz(4), tables_chk(32) = 80 bytes
        tables_sz = struct.unpack_from("<I", mh, 44)[0]
        # 4 descriptors: partitions, extents, groups, block_devices (each 12 bytes: offset, num_entries, entry_size)
        part_off, part_n, part_es = struct.unpack_from("<III", mh, 80)
        ext_off, ext_n, ext_es = struct.unpack_from("<III", mh, 92)
        f.seek(meta_off + hsz)
        tbuf = f.read(tables_sz)

        extents = []
        for i in range(ext_n):
            eoff = ext_off + i * ext_es
            num_sectors, target_type, target_data, target_source = struct.unpack_from("<QIQI", tbuf, eoff)
            extents.append((num_sectors, target_type, target_data, target_source))

        parts = []
        for i in range(part_n):
            poff = part_off + i * part_es
            name = tbuf[poff:poff+36].split(b"\x00", 1)[0].decode("ascii", "ignore")
            attrs, first_ext, num_exts, grp_idx = struct.unpack_from("<IIII", tbuf, poff + 36)
            p_exts = extents[first_ext:first_ext+num_exts]
            total_bytes = sum(e[0] * 512 for e in p_exts)
            parts.append((name, total_bytes, p_exts))
        return parts

def lpunpack(super_path, out_dir, want=None):
    os.makedirs(out_dir, exist_ok=True)
    parts = parse_lp_metadata(super_path)
    print(f"=== LP super partitions ({len(parts)}) ===", flush=True)
    with open(super_path, "rb") as fin:
        for name, total_bytes, exts in parts:
            should = (want is None) or (name in want) or (name.rstrip("_a") in want)
            tag = "EXTRACT" if (should and total_bytes > 0) else "skip   "
            print(f"  {tag} {name:24s} {total_bytes/1024/1024:8.2f} MiB ({len(exts)} extents)", flush=True)
            if should and total_bytes > 0:
                dst = os.path.join(out_dir, f"{name}.img")
                with open(dst, "wb") as fout:
                    for num_sectors, ttype, tdata, tsrc in exts:
                        nbytes = num_sectors * 512
                        if ttype == 0:  # LP_TARGET_TYPE_LINEAR = 0
                            fin.seek(tdata * 512)
                            rem = nbytes
                            while rem > 0:
                                buf = fin.read(min(rem, 8 * 1024 * 1024))
                                if not buf:
                                    break
                                fout.write(buf)
                                rem -= len(buf)
                        elif ttype == 1:  # LP_TARGET_TYPE_ZERO = 1
                            fout.seek(nbytes, os.SEEK_CUR)
                            fout.truncate()

if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "unsparse":
        unsparse(sys.argv[2], sys.argv[3])
    elif cmd == "lpunpack":
        want = set(sys.argv[4].split(",")) if len(sys.argv) > 4 else None
        lpunpack(sys.argv[2], sys.argv[3], want)

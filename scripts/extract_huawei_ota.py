#!/usr/bin/env python3
"""Stream-unpack Huawei UPDATE.APP directly from update_full_*.zip without writing full UPDATE.APP to disk."""
import os, struct, sys, zipfile

MAGIC = b"\x55\xaa\x5a\xa5"

# Partitions we want to keep (case-insensitive prefix/exact match)
WANT = {
    "SUPER", "SYSTEM", "HW_PRODUCT", "PRODUCT", "SYSTEM_EXT",
    "VERSION", "CUST", "PRELOAD", "SYS_PROD", "ENG_SYSTEM",
    "PATCH", "PATCH_HW", "VENDOR_BOOT", "BOOT", "RECOVERY_RAMDIS",
}

def read_exact(stream, n):
    chunks = []
    rem = n
    while rem > 0:
        b = stream.read(rem)
        if not b:
            break
        chunks.append(b)
        rem -= len(b)
    return b"".join(chunks)

def skip_exact(stream, n):
    rem = n
    bufsize = 4 * 1024 * 1024
    while rem > 0:
        b = stream.read(min(rem, bufsize))
        if not b:
            break
        rem -= len(b)

def unpack_zip(zip_path, out_dir, extract_all_large=False):
    os.makedirs(out_dir, exist_ok=True)
    print(f"=== Stream-unpacking {zip_path} ===", flush=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        app_name = next((n for n in zf.namelist() if n.upper().endswith("UPDATE.APP")), None)
        if not app_name:
            raise FileNotFoundError(f"No UPDATE.APP in {zip_path}")
        info = zf.getinfo(app_name)
        print(f"  {app_name}: {info.file_size/1024/1024:.1f} MiB uncompressed", flush=True)
        with zf.open(info, "r") as st:
            # Skip initial 92-byte zero header (scan until first MAGIC)
            lead = read_exact(st, 92)
            pos = len(lead)
            if lead != b"\x00" * 92:
                idx = lead.find(MAGIC)
                if idx == -1:
                    raise ValueError("Unexpected UPDATE.APP prefix")
                hdr_start = lead[idx:]
            else:
                hdr_start = b""

            entry_idx = 0
            while True:
                if len(hdr_start) < 92:
                    more = read_exact(st, 92 - len(hdr_start))
                    hdr = hdr_start + more
                    pos += len(more)
                    hdr_start = b""
                else:
                    hdr = hdr_start[:92]
                    hdr_start = hdr_start[92:]

                if len(hdr) < 92:
                    break
                if hdr[:4] != MAGIC:
                    # Sometimes padding bytes appear; scan forward up to 4096 bytes
                    idx = hdr.find(MAGIC)
                    if idx != -1:
                        hdr_start = hdr[idx:]
                        continue
                    extra = read_exact(st, 4096)
                    if not extra:
                        break
                    pos += len(extra)
                    comb = hdr + extra
                    idx = comb.find(MAGIC)
                    if idx == -1:
                        print(f"  [EOF/stop at ~{pos}]", flush=True)
                        break
                    hdr_start = comb[idx:]
                    continue

                hlen = struct.unpack_from("<I", hdr, 4)[0]
                dsize = struct.unpack_from("<I", hdr, 24)[0]
                pname = hdr[60:92].split(b"\x00", 1)[0].decode("ascii", "ignore").strip()
                # Skip remainder of header (hlen - 92 bytes)
                if hlen > 92:
                    skip_exact(st, hlen - 92)
                    pos += (hlen - 92)

                up_name = pname.upper()
                should_extract = (up_name in WANT) or (extract_all_large and dsize >= 10 * 1024 * 1024)
                tag = "EXTRACT" if should_extract else "skip   "
                print(f"  [{entry_idx:02d}] {tag} {pname:24s} {dsize/1024/1024:8.2f} MiB", flush=True)

                if should_extract and dsize > 0:
                    out_path = os.path.join(out_dir, f"{pname.lower()}.img")
                    # Avoid overwriting non-empty file if same name appears twice
                    if os.path.exists(out_path) and os.path.getsize(out_path) == dsize:
                        skip_exact(st, dsize)
                    else:
                        if os.path.exists(out_path):
                            out_path = os.path.join(out_dir, f"{pname.lower()}_{entry_idx}.img")
                        rem = dsize
                        with open(out_path, "wb") as out_f:
                            while rem > 0:
                                chunk = st.read(min(rem, 8 * 1024 * 1024))
                                if not chunk:
                                    break
                                out_f.write(chunk)
                                rem -= len(chunk)
                    pos += dsize
                else:
                    skip_exact(st, dsize)
                    pos += dsize

                # 4-byte alignment padding after hlen + dsize
                pad = (4 - ((hlen + dsize) % 4)) % 4
                if pad:
                    skip_exact(st, pad)
                    pos += pad
                entry_idx += 1

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: extract_huawei_ota.py <zip_path> <out_dir>")
        sys.exit(1)
    unpack_zip(sys.argv[1], sys.argv[2])

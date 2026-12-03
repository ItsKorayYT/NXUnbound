# apksign.py: the stored ZIP and the APK Signature Scheme v2 signer (RSA-2048, SHA-256, self-signed certificate) of mkapk.py, with the Python standard library only.
# mkapk.py builds an APK with them; apkdriver.py rebuilds an installed one with another Vulkan driver library
import hashlib, os, secrets, struct, zlib
from pathlib import Path

STREAM_CHUNK = 1 << 20
MAX_ZIP32_OFFSET = 0xFFFFFFFF
MAX_ZIP32_ENTRIES = 0xFFFF

# ---------------- RSA, DER, self-signed certificate ----------------
def is_prime(n):
    if n < 2: return False
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n % p == 0: return n == p
    d, r = n - 1, 0
    while d % 2 == 0: d //= 2; r += 1
    for _ in range(40):
        x = pow(secrets.randbelow(n - 3) + 2, d, n)
        if x in (1, n - 1): continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1: break
        else: return False
    return True
def gen_prime(bits):
    while True:
        p = secrets.randbits(bits) | (3 << (bits - 2)) | 1
        if p % 65537 != 1 and is_prime(p): return p
def gen_key():
    p, q = gen_prime(1024), gen_prime(1024)
    n, e = p * q, 65537
    return {'n': n, 'e': e, 'd': pow(e, -1, (p - 1) * (q - 1))}

def der(tag, body):
    l = len(body)
    ln = bytes([l]) if l < 0x80 else (lambda b: bytes([0x80 | len(b)]) + b)(l.to_bytes((l.bit_length() + 7) // 8, 'big'))
    return bytes([tag]) + ln + body
def der_int(v): return der(0x02, v.to_bytes(v.bit_length() // 8 + 1, 'big'))
def der_seq(*xs): return der(0x30, b''.join(xs))
def der_oid(s):
    a = [int(x) for x in s.split('.')]; out = bytes([a[0] * 40 + a[1]])
    for v in a[2:]:
        b = [v & 0x7f]; v >>= 7
        while v: b.append(0x80 | (v & 0x7f)); v >>= 7
        out += bytes(reversed(b))
    return der(0x06, out)
NULL = b'\x05\x00'
ALG_SHA256_RSA = der_seq(der_oid('1.2.840.113549.1.1.11'), NULL)
def spki(k): return der_seq(der_seq(der_oid('1.2.840.113549.1.1.1'), NULL), der(0x03, b'\0' + der_seq(der_int(k['n']), der_int(k['e']))))
def rsa_sign(k, msg):
    di = bytes.fromhex('3031300d060960864801650304020105000420') + hashlib.sha256(msg).digest()
    kl = (k['n'].bit_length() + 7) // 8
    em = b'\x00\x01' + b'\xff' * (kl - len(di) - 3) + b'\x00' + di
    return pow(int.from_bytes(em, 'big'), k['d'], k['n']).to_bytes(kl, 'big')
def cert(k):
    name = der_seq(der(0x31, der_seq(der_oid('2.5.4.3'), der(0x0c, b'nx2a probe'))))
    validity = der_seq(der(0x17, b'260101000000Z'), der(0x18, b'20560101000000Z'))
    tbs = der_seq(der(0xa0, der_int(2)), der_int(secrets.randbits(62) | 1), ALG_SHA256_RSA, name, validity, name, spki(k))
    return der_seq(tbs, ALG_SHA256_RSA, der(0x03, b'\0' + rsa_sign(k, tbs)))

# ---------------- ZIP (stored) ----------------
def build_zip(entries):   # entries: [(name, data, align)]
    out, cd = bytearray(), bytearray()
    dos_time, dos_date = 0, (2026 - 1980) << 9 | 1 << 5 | 1
    for name, data, align in entries:
        nb = name.encode(); crc = zlib.crc32(data)
        pad = -(len(out) + 30 + len(nb)) % align
        if 0 < pad < 4: pad += align   # too small for an extra field header: go to the next alignment step
        extra = struct.pack('<HH', 0xd935, pad - 4) + b'\0' * (pad - 4) if pad else b''   # 0xd935: zipalign's alignment extra field
        off = len(out)
        out += struct.pack('<IHHHHHIIIHH', 0x04034b50, 10, 0, 0, dos_time, dos_date, crc, len(data), len(data), len(nb), len(extra)) + nb + extra + data
        cd += struct.pack('<IHHHHHHIIIHHHHHII', 0x02014b50, 10, 10, 0, 0, dos_time, dos_date, crc, len(data), len(data), len(nb), 0, 0, 0, 0, 0, off) + nb
    eocd = struct.pack('<IHHHHIIH', 0x06054b50, 0, 0, len(entries), len(entries), len(cd), len(out), 0)
    return bytes(out), bytes(cd), eocd

# ---------------- APK Signature Scheme v2 ----------------
def lp(b): return struct.pack('<I', len(b)) + b
def chunked_sha256(sections):
    digests = []
    for sec in sections:
        for i in range(0, len(sec), 1 << 20):
            c = sec[i:i + (1 << 20)]
            digests.append(hashlib.sha256(b'\xa5' + struct.pack('<I', len(c)) + c).digest())
    return hashlib.sha256(b'\x5a' + struct.pack('<I', len(digests)) + b''.join(digests)).digest()
def sign_v2(zip_entries, cd, eocd, k, crt):
    ALG = 0x0103   # RSASSA-PKCS1-v1_5 with SHA2-256
    digest = chunked_sha256([zip_entries, cd, eocd])   # EOCD's CD offset still points at the CD start = where the signing block will begin
    signed = lp(lp(struct.pack('<I', ALG) + lp(digest))) + lp(lp(crt)) + lp(b'')
    signer = lp(signed) + lp(lp(struct.pack('<I', ALG) + lp(rsa_sign(k, signed)))) + lp(spki(k))
    value = lp(lp(signer))
    pair = struct.pack('<QI', 4 + len(value), 0x7109871a) + value
    size = len(pair) + 8 + 16
    block = struct.pack('<Q', size) + pair + struct.pack('<Q', size) + b'APK Sig Block 42'
    new_eocd = eocd[:16] + struct.pack('<I', len(zip_entries) + len(block)) + eocd[20:]
    return zip_entries + block + cd + new_eocd


class _ChunkedSha256Section:
    """Streaming 1 MiB APK Signature Scheme v2 chunk accumulator (bounded ~1 MiB RAM)."""
    def __init__(self, digests):
        self._digests = digests
        self._buf = bytearray()

    def update(self, data):
        mv = memoryview(data)
        pos = 0
        n = len(mv)
        while pos < n:
            need = STREAM_CHUNK - len(self._buf)
            take = min(need, n - pos)
            self._buf.extend(mv[pos:pos + take])
            pos += take
            if len(self._buf) == STREAM_CHUNK:
                self._flush_chunk()

    def finish(self):
        if self._buf:
            self._flush_chunk()

    def _flush_chunk(self):
        self._digests.append(hashlib.sha256(b'\xa5' + struct.pack('<I', len(self._buf)) + self._buf).digest())
        self._buf.clear()


def _make_v2_block(top_digest, k, crt):
    ALG = 0x0103   # RSASSA-PKCS1-v1_5 with SHA2-256
    signed = lp(lp(struct.pack('<I', ALG) + lp(top_digest))) + lp(lp(crt)) + lp(b'')
    signer = lp(signed) + lp(lp(struct.pack('<I', ALG) + lp(rsa_sign(k, signed)))) + lp(spki(k))
    value = lp(lp(signer))
    pair = struct.pack('<QI', 4 + len(value), 0x7109871a) + value
    size = len(pair) + 8 + 16
    return struct.pack('<Q', size) + pair + struct.pack('<Q', size) + b'APK Sig Block 42'


def _crc32_file(path):
    crc = 0
    size = 0
    with open(path, 'rb') as f:
        while chunk := f.read(STREAM_CHUNK):
            crc = zlib.crc32(chunk, crc)
            size += len(chunk)
    return crc & 0xFFFFFFFF, size


def write_signed_apk_stream(out_path, entry_specs, k, crt, *, max_bytes=MAX_ZIP32_OFFSET, progress=None):
    """Stream a stored, aligned ZIP and sign it with APK Signature Scheme v2 using bounded RAM.

    entry_specs: sequence of (name, data_or_path, align).
    Writes to a sibling .partial file and atomically replaces out_path.
    Returns total APK byte size.
    """
    if len(entry_specs) > MAX_ZIP32_ENTRIES:
        raise ValueError(f'APK has {len(entry_specs):,} entries, exceeding standard 32-bit ZIP limit ({MAX_ZIP32_ENTRIES:,})')
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_name(out_path.name + '.partial')
    dos_time, dos_date = 0, (2026 - 1980) << 9 | 1 << 5 | 1

    # Preflight approximate byte size before writing multi-GB data
    est_bytes = 22 + 4096   # EOCD + v2 signing block overhead
    for name, src, align in entry_specs:
        nb_len = len(name.encode('utf-8'))
        sz = len(src) if isinstance(src, (bytes, bytearray, memoryview)) else os.path.getsize(src)
        if sz > MAX_ZIP32_OFFSET:
            raise ValueError(f'APK entry {name!r} ({sz:,} bytes) exceeds 32-bit ZIP entry limit')
        est_bytes += 30 + nb_len + align + sz + 46 + nb_len
    if est_bytes > max_bytes:
        raise ValueError(f'Estimated APK size ({est_bytes:,} bytes) exceeds safe APK limit ({max_bytes:,} bytes)')

    digests = []
    sec1 = _ChunkedSha256Section(digests)
    cd = bytearray()
    offset = 0
    written_payload = 0
    try:
        with open(tmp_path, 'wb') as out:
            for name, src, align in entry_specs:
                nb = name.encode('utf-8')
                is_bytes = isinstance(src, (bytes, bytearray, memoryview))
                if is_bytes:
                    size = len(src)
                    crc = zlib.crc32(src) & 0xFFFFFFFF
                else:
                    crc, size = _crc32_file(src)
                pad = -(offset + 30 + len(nb)) % align
                if 0 < pad < 4:
                    pad += align
                extra = struct.pack('<HH', 0xd935, pad - 4) + b'\0' * (pad - 4) if pad else b''
                if offset > MAX_ZIP32_OFFSET:
                    raise ValueError(f'APK central directory offset ({offset:,}) exceeds 32-bit ZIP limit')
                lh = struct.pack('<IHHHHHIIIHH', 0x04034b50, 10, 0, 0, dos_time, dos_date, crc, size, size, len(nb), len(extra)) + nb + extra
                out.write(lh)
                sec1.update(lh)
                if is_bytes:
                    out.write(src)
                    sec1.update(src)
                    written_payload += size
                    if progress:
                        progress(written_payload)
                else:
                    with open(src, 'rb') as sf:
                        while chunk := sf.read(STREAM_CHUNK):
                            out.write(chunk)
                            sec1.update(chunk)
                            written_payload += len(chunk)
                            if progress:
                                progress(written_payload)
                cd += struct.pack('<IHHHHHHIIIHHHHHII', 0x02014b50, 10, 10, 0, 0, dos_time, dos_date, crc, size, size, len(nb), 0, 0, 0, 0, 0, offset) + nb
                offset += len(lh) + size
                if offset > max_bytes:
                    raise ValueError(f'APK size ({offset:,} bytes) exceeded safe APK limit ({max_bytes:,} bytes)')

            sec1.finish()
            eocd = struct.pack('<IHHHHIIH', 0x06054b50, 0, 0, len(entry_specs), len(entry_specs), len(cd), offset, 0)
            sec2 = _ChunkedSha256Section(digests)
            sec2.update(cd)
            sec2.finish()
            sec3 = _ChunkedSha256Section(digests)
            sec3.update(eocd)
            sec3.finish()

            top_digest = hashlib.sha256(b'\x5a' + struct.pack('<I', len(digests)) + b''.join(digests)).digest()
            block = _make_v2_block(top_digest, k, crt)
            new_cd_off = offset + len(block)
            total_size = new_cd_off + len(cd) + len(eocd)
            if new_cd_off > MAX_ZIP32_OFFSET or total_size > max_bytes:
                raise ValueError(f'Signed APK size ({total_size:,} bytes) exceeds safe APK limit ({max_bytes:,} bytes)')
            new_eocd = eocd[:16] + struct.pack('<I', new_cd_off) + eocd[20:]
            out.write(block)
            out.write(cd)
            out.write(new_eocd)
        tmp_path.replace(out_path)
        return total_size
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def extract_v2_cert_sha256(apk_path):
    """Extract the first APK Signature Scheme v2 signer certificate SHA-256 hex digest from a signed APK."""
    with open(apk_path, 'rb') as f:
        f.seek(0, os.SEEK_END)
        file_size = f.tell()
        tail_len = min(file_size, 65557)
        f.seek(file_size - tail_len)
        tail = f.read(tail_len)
        eocd_idx = tail.rfind(b'PK\x05\x06')
        if eocd_idx < 0:
            raise ValueError(f'{apk_path}: missing ZIP EOCD')
        cd_offset = struct.unpack_from('<I', tail, eocd_idx + 16)[0]
        if cd_offset < 24:
            raise ValueError(f'{apk_path}: missing APK Signing Block')
        f.seek(cd_offset - 24)
        footer = f.read(24)
        if footer[8:24] != b'APK Sig Block 42':
            raise ValueError(f'{apk_path}: missing APK Signature Scheme v2 magic')
        block_size = struct.unpack_from('<Q', footer, 0)[0]
        block_start = cd_offset - block_size - 8
        if block_start < 0 or block_size > 16 << 20:
            raise ValueError(f'{apk_path}: invalid APK Signing Block size')
        f.seek(block_start)
        block = f.read(block_size + 8)
        size_prefix = struct.unpack_from('<Q', block, 0)[0]
        if size_prefix != block_size:
            raise ValueError(f'{apk_path}: mismatched APK Signing Block sizes')
        pos = 8
        end = len(block) - 24
        while pos + 12 <= end:
            pair_len = struct.unpack_from('<Q', block, pos)[0]
            pair_id = struct.unpack_from('<I', block, pos + 8)[0]
            val = block[pos + 12:pos + 8 + pair_len]
            pos += 8 + pair_len
            if pair_id != 0x7109871a:
                continue
            # signers -> first signer -> signed_data -> digests -> certificates -> first cert
            signers_len = struct.unpack_from('<I', val, 0)[0]
            s0_len = struct.unpack_from('<I', val, 4)[0]
            s0 = val[8:8 + s0_len]
            sd_len = struct.unpack_from('<I', s0, 0)[0]
            sd = s0[4:4 + sd_len]
            digests_len = struct.unpack_from('<I', sd, 0)[0]
            certs_off = 4 + digests_len
            certs_len = struct.unpack_from('<I', sd, certs_off)[0]
            c0_len = struct.unpack_from('<I', sd, certs_off + 4)[0]
            cert_der = sd[certs_off + 8:certs_off + 8 + c0_len]
            if not cert_der:
                raise ValueError(f'{apk_path}: empty signer certificate')
            return hashlib.sha256(cert_der).hexdigest()
    raise ValueError(f'{apk_path}: no APK Signature Scheme v2 signer block found')

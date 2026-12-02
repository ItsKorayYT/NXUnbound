# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 nx2android-mali contributors
"""Regression tests for Mali Phase 2 optimizations and Vulkan validation fixes."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import host_cc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

SPV_NONWRITABLE_SRC = r'''
#include <assert.h>
#include <stdio.h>
#include "vk_spv_nonwritable.h"

static int has_nonwritable(const uint32_t *w, uint32_t nw, uint32_t var_id) {
    int cnt = 0;
    for (uint32_t i = 5; i < nw;) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        assert(n && i + n <= nw);
        if (op == 71 && n >= 3 && w[i + 1] == var_id && w[i + 2] == 24) cnt++;
        i += n;
    }
    return cnt;
}

int main(void) {
    // Module with 3 SSBO globals:
    //   var 10: StorageBuffer (read-only) -> MUST get NonWritable
    //   var 11: Uniform BufferBlock (read-only, already NonWritable) -> MUST NOT duplicate
    //   var 12: StorageBuffer (written via AccessChain + OpStore) -> MUST NOT get NonWritable
    uint32_t w[] = {
        0x07230203, 0x10300, 0, 32, 0,
        // OpDecorate %2 BufferBlock (3)
        3u << 16 | 71, 2, 3,
        // OpDecorate %11 NonWritable (24)
        3u << 16 | 71, 11, 24,
        // OpTypeInt %1 32 0
        4u << 16 | 21, 1, 32, 0,
        // OpTypeStruct %2 %1
        3u << 16 | 30, 2, 1,
        // OpTypePointer %3 StorageBuffer(12) %2
        4u << 16 | 32, 3, 12, 2,
        // OpTypePointer %4 Uniform(2) %2
        4u << 16 | 32, 4, 2, 2,
        // OpTypePointer %5 StorageBuffer(12) %1
        4u << 16 | 32, 5, 12, 1,
        // OpConstant %1 %6 0
        4u << 16 | 43, 1, 6, 0,
        // OpVariable %3 %10 StorageBuffer
        4u << 16 | 59, 3, 10, 12,
        // OpVariable %4 %11 Uniform
        4u << 16 | 59, 4, 11, 2,
        // OpVariable %3 %12 StorageBuffer
        4u << 16 | 59, 3, 12, 12,
        // OpFunction %1 %20 None %1
        5u << 16 | 54, 1, 20, 0, 1,
        // OpAccessChain %5 %21 %10 %6  (read-only load from var 10)
        5u << 16 | 65, 5, 21, 10, 6,
        // OpLoad %1 %22 %21
        4u << 16 | 61, 1, 22, 21,
        // OpAccessChain %5 %23 %12 %6  (store into var 12)
        5u << 16 | 65, 5, 23, 12, 6,
        // OpStore %23 %22
        3u << 16 | 62, 23, 22,
        // OpFunctionEnd
        1u << 16 | 56
    };
    uint32_t nw = 0;
    uint32_t *o = spv_nonwritable_ssbo(w, (uint32_t)(sizeof(w) / 4), &nw);
    assert(o && nw == sizeof(w) / 4 + 3);
    assert(has_nonwritable(o, nw, 10) == 1);
    assert(has_nonwritable(o, nw, 11) == 1);
    assert(has_nonwritable(o, nw, 12) == 0);
    // Running again on already-patched output returns NULL (nothing left to decorate)
    uint32_t nw2 = 0;
    uint32_t *o2 = spv_nonwritable_ssbo(o, nw, &nw2);
    assert(o2 == NULL);
    free(o);
    return 0;
}
'''


class MaliPhase2Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('cc'), 'a host C compiler is required')
    def test_spv_nonwritable_ssbo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / 'test_nw.c').write_text(SPV_NONWRITABLE_SRC, encoding='utf-8')
            subprocess.run(
                ['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                 '-I' + str(ROOT / 'nxnative/dm/android'),
                 str(p / 'test_nw.c'), '-o', str(p / 'test_nw')],
                check=True,
            )
            subprocess.run([str(p / 'test_nw')], check=True)


    @unittest.skipUnless(host_cc.posix(), 'POSIX host C compiler required')
    def test_nvn_dirty_sync_mali(self):
        dirty = (ROOT / 'nxnative/dm/gfx/nvn/nvn_dirty.c').read_text(encoding='utf-8')
        dirty = '\n'.join(s for s in dirty.splitlines() if not s.startswith('#include'))
        harness = r'''
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
typedef struct { uint32_t numer, denom; } mach_timebase_info_data_t;
static void mach_timebase_info(mach_timebase_info_data_t *t) { t->numer = t->denom = 1; }
static uint64_t mach_absolute_time(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (uint64_t)t.tv_sec * 1000000000ull + t.tv_nsec; }
#define LOG(...) ((void)0)
#define die(...) abort()
static int (*fault_hook)(void *, int, void *);
static void (*write_hook)(void *, size_t);
static void dm_fault_hook_register(int (*fn)(void *, int, void *)) { fault_hook = fn; }
static void dm_guest_write_prep_register(void (*fn)(void *, size_t)) { write_hook = fn; }
''' + dirty + r'''
static void segv(int sig, siginfo_t *si, void *uc) { (void)sig; if (!fault_hook || !fault_hook(si->si_addr, 1, uc)) _exit(99); }
static size_t cb_calls, cb_bytes;
static void clean_cb(const void *p, size_t n) { (void)p; cb_calls++; cb_bytes += n; }
int main(void) {
    struct sigaction sa = {0}; sa.sa_sigaction = segv; sa.sa_flags = SA_SIGINFO;
    assert(sigaction(SIGSEGV, &sa, NULL) == 0 && sigaction(SIGBUS, &sa, NULL) == 0);
    size_t pg = (size_t)sysconf(_SC_PAGESIZE), blk = 262144, len = 4 * blk;
    uint8_t *mem = mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(mem != MAP_FAILED);
    nvn_dirty_add_range(mem, len);
    const void *sp = nvn_dirty_span(mem, len);
    assert(sp != NULL);
    nvn_dirty_protect(mem, len);
    uint64_t stamp = nvn_dirty_now(), cleaned = 0;
    // Untouched range: O(1) skip, zero callbacks, zero cleaned bytes.
    assert(nvn_dirty_sync_mali(sp, mem, len, stamp, &cleaned, clean_cb) == 0);
    assert(cleaned == 0 && cb_calls == 0 && cb_bytes == 0);
    // Initial sync after nvn_dirty_protect subdivides into 256 KiB fault-release spans.
    mem[0] = 0x11;
    assert(nvn_dirty_sync_mali(sp, mem, len, stamp, &cleaned, clean_cb) > 0);
    assert(cleaned == len && cb_bytes == len);
    // Range is now re-protected in 256 KiB spans: untouched sync skips in O(1).
    stamp = nvn_dirty_now(); cb_calls = cb_bytes = 0; cleaned = 0;
    assert(nvn_dirty_sync_mali(sp, mem, len, stamp, &cleaned, clean_cb) == 0);
    assert(cleaned == 0 && cb_calls == 0 && cb_bytes == 0);
    // Write two non-adjacent 256 KiB spans (span 0 and span 2); spans 1 and 3 stay untouched.
    mem[3 * pg + 8] = 0x5a;
    mem[2 * blk + 2 * pg + 16] = 0xa5;
    int synced = nvn_dirty_sync_mali(sp, mem, len, stamp, &cleaned, clean_cb);
    assert(synced > 0 && cleaned == 2 * blk && cb_bytes == 2 * blk && cb_calls == 2);
    // Subsequent write to span 1 triggers fault and syncs exactly 1 span.
    stamp = nvn_dirty_now(); cb_calls = cb_bytes = 0; cleaned = 0;
    mem[blk + pg] = 0x77;
    assert(nvn_dirty_sync_mali(sp, mem, len, stamp, &cleaned, clean_cb) > 0);
    assert(cleaned == blk && cb_bytes == blk && cb_calls == 1);
    nvn_dirty_remove_range(mem);
    munmap(mem, len);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / 'test_dirty.c').write_text(harness, encoding='utf-8')
            subprocess.run(
                ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Wno-unused-function',
                 str(p / 'test_dirty.c'), '-o', str(p / 'test_dirty'), '-pthread'],
                check=True,
            )
            subprocess.run([str(p / 'test_dirty')], check=True)


if __name__ == '__main__':
    unittest.main()

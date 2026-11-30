// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 nx2android-mali contributors
// Android port, Vulkan backend: low-overhead optional profiling and diagnostic instrumentation.
#define _GNU_SOURCE
#include "gfx_vk_prof.h"
#include "vk_perf_recorder.h"
#include "nvn_dirty.h"
#include <android/trace.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

_Atomic int g_vk_tl_active;
_Atomic int g_vk_drop_log_on;
static _Atomic int g_lp_state;   // 0 uninit, 1 off, 2 load_prof, 3 drop_log_only, 4 both
int g_vk_atrace_on;
int g_vk_dbg_markers_on;
int g_vk_pipe_stats_on;
int g_vk_bench_noswap_on;

static uint64_t prof_mono_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000ull + (uint64_t)t.tv_nsec;
}
uint64_t vk_prof_now_ns(void) { return prof_mono_ns(); }

// ---------------- Loading Pipeline Profiler (DM_LOAD_PROF) & Drop Attribution (DM_VK_DROP_LOG) ----------------
static _Atomic uint64_t g_lp_n[DM_LP_COUNT], g_lp_b[DM_LP_COUNT], g_lp_ns[DM_LP_COUNT];
static _Atomic int g_last_early_kick_pass;
static uint64_t g_lp_boot_ns;

static void lp_init_once(void) {
    int st = atomic_load_explicit(&g_lp_state, memory_order_acquire);
    if (st) return;
    const char *lp = getenv("DM_LOAD_PROF"), *dl = getenv("DM_VK_DROP_LOG");
    int lon = (lp && atoi(lp) != 0) ? 1 : 0;
    int don = (dl && atoi(dl) != 0) ? 1 : 0;
    if (don) atomic_store_explicit(&g_vk_drop_log_on, 1, memory_order_release);
    if (!g_lp_boot_ns) g_lp_boot_ns = prof_mono_ns();
    int next = (lon && don) ? 4 : lon ? 2 : don ? 3 : 1;
    atomic_store_explicit(&g_lp_state, next, memory_order_release);
}
int dm_load_prof_enabled(void) {
    if (vk_rec_enabled()) return 1;
    int st = atomic_load_explicit(&g_lp_state, memory_order_relaxed);
    if (!st) { lp_init_once(); st = atomic_load_explicit(&g_lp_state, memory_order_relaxed); }
    return st >= 2;
}
void dm_load_prof_snapshot(uint64_t n[DM_LP_COUNT], uint64_t b[DM_LP_COUNT], uint64_t ns[DM_LP_COUNT]) {
    for (int i = 0; i < DM_LP_COUNT; i++) {
        n[i] = atomic_load_explicit(&g_lp_n[i], memory_order_relaxed);
        b[i] = atomic_load_explicit(&g_lp_b[i], memory_order_relaxed);
        ns[i] = atomic_load_explicit(&g_lp_ns[i], memory_order_relaxed);
    }
}
static int lp_file_on(void) {
    int st = atomic_load_explicit(&g_lp_state, memory_order_relaxed);
    return st == 2 || st == 4;
}
void dm_load_prof_add(int kind, uint64_t count, uint64_t bytes, uint64_t ns) {
    if (!dm_load_prof_enabled() || (unsigned)kind >= DM_LP_COUNT) return;
    if (count) atomic_fetch_add_explicit(&g_lp_n[kind], count, memory_order_relaxed);
    if (bytes) atomic_fetch_add_explicit(&g_lp_b[kind], bytes, memory_order_relaxed);
    if (ns) atomic_fetch_add_explicit(&g_lp_ns[kind], ns, memory_order_relaxed);
}
void dm_load_prof_milestone(const char *tag, uint64_t extra_n, uint64_t ns) {
    if (!lp_file_on()) return;
    uint64_t now = prof_mono_ns();
    VKLOG("[loadprof] milestone %s: n=%llu dur=%.1f ms (t=%.2f s)", tag, (unsigned long long)extra_n, ns / 1e6,
          g_lp_boot_ns ? (now - g_lp_boot_ns) / 1e9 : 0.0);
}
void vk_prof_note_early_kick(int pass_idx) {
    atomic_store_explicit(&g_last_early_kick_pass, pass_idx, memory_order_relaxed);
    vk_rec_note_early_kick(pass_idx);
}

enum { DROP_RING = 64 };
typedef struct {
    uint64_t frame;
    int valid;
    uint64_t tick_ns, wall_ns;
    uint64_t disp_actual_ns, disp_iv_ns;
    uint64_t gpu_busy_ns, gpu_span_ns, gpu_bubble_ns, pres_gpu_ns;
    uint64_t replay_ns, desc_ns, pipe_ns, qsub_ns, tex_up_ns, tex_up_bytes;
    uint64_t pools_sync_ns, sync_wait_ns;
    uint32_t draws, passes, splits, pipes_new;
    int early_kick_pass;
    // Deltas from loading buckets over this frame window
    uint64_t pool_add_ns, pool_del_ns, bc_ns, defrag_ns, sweep_ns, adpf_ns, fs_ns, sh_ns, sleep_ns;
} drop_rec_t;
static drop_rec_t g_drop[DROP_RING];
static pthread_mutex_t g_drop_mu = PTHREAD_MUTEX_INITIALIZER;
static FILE *g_drop_file, *g_lp_file;
static uint64_t g_drop_prev_tick, g_drop_prev_disp, g_drop_logged;
static uint64_t g_drop_prev_lp[DM_LP_COUNT];
static uint64_t g_lp_prev_ns[DM_LP_COUNT], g_lp_prev_n[DM_LP_COUNT], g_lp_prev_b[DM_LP_COUNT];
static uint64_t g_lp_prev_traps, g_lp_prev_faults, g_lp_prev_preps, g_lp_prev_mp_c, g_lp_prev_mp_ns, g_lp_last_tick;

static void lp_flush_window(uint64_t frame, uint64_t now, int force) {
    if (!lp_file_on()) return;
    if (!g_lp_last_tick) g_lp_last_tick = g_lp_boot_ns ? g_lp_boot_ns : now;
    uint64_t dt = now > g_lp_last_tick ? now - g_lp_last_tick : 0;
    if (!force && dt < 1000000000ull) return;
    uint64_t cn[DM_LP_COUNT], cb[DM_LP_COUNT], cns[DM_LP_COUNT];
    uint64_t dn[DM_LP_COUNT], db[DM_LP_COUNT], dns[DM_LP_COUNT];
    for (int i = 0; i < DM_LP_COUNT; i++) {
        cn[i] = atomic_load_explicit(&g_lp_n[i], memory_order_relaxed);
        cb[i] = atomic_load_explicit(&g_lp_b[i], memory_order_relaxed);
        cns[i] = atomic_load_explicit(&g_lp_ns[i], memory_order_relaxed);
        dn[i] = cn[i] - g_lp_prev_n[i];
        db[i] = cb[i] - g_lp_prev_b[i];
        dns[i] = cns[i] - g_lp_prev_ns[i];
        g_lp_prev_n[i] = cn[i]; g_lp_prev_b[i] = cb[i]; g_lp_prev_ns[i] = cns[i];
    }
    uint64_t traps = nvn_dirty_traps(), flt = 0, prep = 0, mpc = 0, mpp = 0, mpns = 0;
    nvn_dirty_stats(&flt, &prep); nvn_dirty_mp_stats(&mpc, &mpp, &mpns);
    uint64_t dtraps = traps - g_lp_prev_traps, dflt = flt - g_lp_prev_faults, dprep = prep - g_lp_prev_preps;
    uint64_t dmpc = mpc - g_lp_prev_mp_c, dmpns = mpns - g_lp_prev_mp_ns;
    g_lp_prev_traps = traps; g_lp_prev_faults = flt; g_lp_prev_preps = prep; g_lp_prev_mp_c = mpc; g_lp_prev_mp_ns = mpns;
    g_lp_last_tick = now;

    if (!g_lp_file) {
        const char *root = getenv("DM_ROOT");
        char path[1024]; snprintf(path, sizeof path, "%s/load_prof.tsv", root ? root : ".");
        g_lp_file = fopen(path, "w");
        if (g_lp_file) {
            fprintf(g_lp_file,
                "t_s\tframe\tdt_ms\tfs_open_n\tfs_open_ms\tfs_read_n\tfs_read_mb\tfs_read_ms\tfs_prep_ms\tfs_efault\t"
                "pool_add_n\tpool_add_mb\tpool_add_ms\tahb_alloc_ms\tahb_fd_ms\tzc_copy_ms\tvk_imp_ms\t"
                "pool_del_n\tpool_del_mb\tpool_del_ms\tcopy_back_ms\tdf_wait_ms\t"
                "pcache_ms\tsh_zstd_n\tsh_zstd_ms\tsh_rw_ms\tsh_mod_ms\tsh_lock_ms\tgfx_pipe_n\tgfx_pipe_ms\tcomp_pipe_n\tcomp_pipe_ms\t"
                "tex_new_n\ttex_new_ms\ttex_clr_ms\tdeswiz_ms\tbc_n\tbc_mb\tbc_ms\tpkg_hash_ms\ttex_prot_ms\t"
                "defrag_ms\tsweep_ms\tadpf_ms\tsync_wait_ms\tguest_sleep_ms\tsig_traps\tfault_pgs\tprep_pgs\tmp_calls\tmp_ms\n");
        }
    }
    double ts = g_lp_boot_ns ? (now - g_lp_boot_ns) / 1e9 : 0.0;
    if (g_lp_file) {
        fprintf(g_lp_file,
            "%.3f\t%llu\t%.1f\t%llu\t%.2f\t%llu\t%.2f\t%.2f\t%.2f\t%llu\t"
            "%llu\t%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t"
            "%llu\t%.2f\t%.2f\t%.2f\t%.2f\t"
            "%.2f\t%llu\t%.2f\t%.2f\t%.2f\t%.2f\t%llu\t%.2f\t%llu\t%.2f\t"
            "%llu\t%.2f\t%.2f\t%.2f\t%llu\t%.2f\t%.2f\t%.2f\t%.2f\t"
            "%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t%llu\t%llu\t%llu\t%llu\t%.2f\n",
            ts, (unsigned long long)frame, dt / 1e6,
            (unsigned long long)dn[DM_LP_FS_OPEN], dns[DM_LP_FS_OPEN] / 1e6,
            (unsigned long long)dn[DM_LP_FS_READ], db[DM_LP_FS_READ] / 1048576.0, dns[DM_LP_FS_READ] / 1e6,
            dns[DM_LP_FS_PREP] / 1e6, (unsigned long long)dn[DM_LP_FS_EFAULT],
            (unsigned long long)dn[DM_LP_POOL_ADD], db[DM_LP_POOL_ADD] / 1048576.0, dns[DM_LP_POOL_ADD] / 1e6,
            dns[DM_LP_POOL_AHB_ALLOC] / 1e6, dns[DM_LP_POOL_AHB_FD] / 1e6, dns[DM_LP_POOL_ZC_COPY] / 1e6, dns[DM_LP_POOL_VK_IMPORT] / 1e6,
            (unsigned long long)dn[DM_LP_POOL_DEL], db[DM_LP_POOL_DEL] / 1048576.0, dns[DM_LP_POOL_DEL] / 1e6,
            dns[DM_LP_POOL_COPY_BACK] / 1e6, dns[DM_LP_POOL_DF_WAIT] / 1e6,
            dns[DM_LP_PCACHE_LOAD] / 1e6,
            (unsigned long long)dn[DM_LP_SH_ZSTD], dns[DM_LP_SH_ZSTD] / 1e6, dns[DM_LP_SH_REWRITE] / 1e6,
            dns[DM_LP_SH_MOD] / 1e6, dns[DM_LP_SH_LOCK_WAIT] / 1e6,
            (unsigned long long)dn[DM_LP_GFX_PIPE], dns[DM_LP_GFX_PIPE] / 1e6,
            (unsigned long long)dn[DM_LP_COMP_PIPE], dns[DM_LP_COMP_PIPE] / 1e6,
            (unsigned long long)dn[DM_LP_TEX_NEW], dns[DM_LP_TEX_NEW] / 1e6, dns[DM_LP_TEX_CLEAR] / 1e6,
            dns[DM_LP_TEX_DESWIZ] / 1e6, (unsigned long long)dn[DM_LP_BC_DECODE], db[DM_LP_BC_DECODE] / 1048576.0, dns[DM_LP_BC_DECODE] / 1e6,
            dns[DM_LP_PKG_HASH] / 1e6, dns[DM_LP_TEX_PROTECT] / 1e6,
            dns[DM_LP_DEFRAG] / 1e6, dns[DM_LP_SWEEP] / 1e6, dns[DM_LP_ADPF_SCAN] / 1e6,
            dns[DM_LP_SYNC_WAIT] / 1e6, dns[DM_LP_GUEST_SLEEP] / 1e6,
            (unsigned long long)dtraps, (unsigned long long)dflt, (unsigned long long)dprep,
            (unsigned long long)dmpc, dmpns / 1e6);
        fflush(g_lp_file);
    }
    uint64_t load_tot = dns[DM_LP_FS_READ] + dns[DM_LP_POOL_ADD] + dns[DM_LP_POOL_DEL] + dns[DM_LP_BC_DECODE] +
                        dns[DM_LP_TEX_DESWIZ] + dns[DM_LP_GFX_PIPE] + dns[DM_LP_COMP_PIPE] + dns[DM_LP_DEFRAG] + dns[DM_LP_PCACHE_LOAD];
    if (load_tot >= 15000000ull || force) {
        VKLOG("[loadprof] f=%llu (%.2fs, dt=%.0fms): FS %.1fms (%.1fMB, open %.1f, prep %.1f) | poolAdd %.1fms (ahb %.1f fd %.1f copy %.1f imp %.1f) poolDel %.1fms (cb %.1f wait %.1f) | sh %.1fms (zstd %.1f rw %.1f mod %.1f lock %.1f) pipe %.1f+%0.1fms | texNew %.1f clr %.1f desw %.1f BC %.1fms (%llu, %.1fMB) hash %.1f prot %.1f | defrag %.1f sweep %.1f adpf %.1f | traps %llu (pgs %llu, mp %llu/%.1fms) | sleep %.1fms",
              (unsigned long long)frame, ts, dt / 1e6,
              dns[DM_LP_FS_READ] / 1e6, db[DM_LP_FS_READ] / 1048576.0, dns[DM_LP_FS_OPEN] / 1e6, dns[DM_LP_FS_PREP] / 1e6,
              dns[DM_LP_POOL_ADD] / 1e6, dns[DM_LP_POOL_AHB_ALLOC] / 1e6, dns[DM_LP_POOL_AHB_FD] / 1e6, dns[DM_LP_POOL_ZC_COPY] / 1e6, dns[DM_LP_POOL_VK_IMPORT] / 1e6,
              dns[DM_LP_POOL_DEL] / 1e6, dns[DM_LP_POOL_COPY_BACK] / 1e6, dns[DM_LP_POOL_DF_WAIT] / 1e6,
              (dns[DM_LP_SH_ZSTD] + dns[DM_LP_SH_REWRITE] + dns[DM_LP_SH_MOD]) / 1e6, dns[DM_LP_SH_ZSTD] / 1e6, dns[DM_LP_SH_REWRITE] / 1e6, dns[DM_LP_SH_MOD] / 1e6, dns[DM_LP_SH_LOCK_WAIT] / 1e6,
              dns[DM_LP_GFX_PIPE] / 1e6, dns[DM_LP_COMP_PIPE] / 1e6,
              dns[DM_LP_TEX_NEW] / 1e6, dns[DM_LP_TEX_CLEAR] / 1e6, dns[DM_LP_TEX_DESWIZ] / 1e6, dns[DM_LP_BC_DECODE] / 1e6, (unsigned long long)dn[DM_LP_BC_DECODE], db[DM_LP_BC_DECODE] / 1048576.0,
              dns[DM_LP_PKG_HASH] / 1e6, dns[DM_LP_TEX_PROTECT] / 1e6,
              dns[DM_LP_DEFRAG] / 1e6, dns[DM_LP_SWEEP] / 1e6, dns[DM_LP_ADPF_SCAN] / 1e6,
              (unsigned long long)dtraps, (unsigned long long)dflt, (unsigned long long)dmpc, dmpns / 1e6,
              dns[DM_LP_GUEST_SLEEP] / 1e6);
    }
}

static void drop_emit_locked(const drop_rec_t *r) {
    if (!r->valid) return;
    int is_drop = r->disp_iv_ns > 20000000ull || r->wall_ns > 22000000ull || r->gpu_busy_ns > 16500000ull;
    if (!is_drop || r->frame < 8) return;
    if (!g_drop_file) {
        const char *root = getenv("DM_ROOT");
        char path[1024]; snprintf(path, sizeof path, "%s/vk_drops.tsv", root ? root : ".");
        g_drop_file = fopen(path, "w");
        if (g_drop_file) {
            fprintf(g_drop_file,
                "frame\tt_s\tdisp_iv_ms\twall_ms\tgpu_busy_ms\tgpu_span_ms\tgpu_bubble_ms\tpres_gpu_ms\t"
                "replay_ms\tdesc_ms\tpipe_ms\tpipes_new\ttex_ms\tbc_ms\tpools_sync_ms\tpool_add_ms\tpool_del_ms\t"
                "defrag_ms\tsweep_ms\tadpf_ms\tsync_wait_ms\tfs_ms\tsh_ms\tsleep_ms\tdraws\tpasses\tsplits\tek_pass\n");
        }
    }
    double ts = g_lp_boot_ns && r->tick_ns > g_lp_boot_ns ? (r->tick_ns - g_lp_boot_ns) / 1e9 : 0.0;
    if (g_drop_file) {
        fprintf(g_drop_file,
            "%llu\t%.3f\t%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t"
            "%.2f\t%.2f\t%.2f\t%u\t%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t"
            "%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t%u\t%u\t%u\t%d\n",
            (unsigned long long)r->frame, ts, r->disp_iv_ns / 1e6, r->wall_ns / 1e6,
            r->gpu_busy_ns / 1e6, r->gpu_span_ns / 1e6, r->gpu_bubble_ns / 1e6, r->pres_gpu_ns / 1e6,
            r->replay_ns / 1e6, r->desc_ns / 1e6, r->pipe_ns / 1e6, r->pipes_new,
            r->tex_up_ns / 1e6, r->bc_ns / 1e6, r->pools_sync_ns / 1e6, r->pool_add_ns / 1e6, r->pool_del_ns / 1e6,
            r->defrag_ns / 1e6, r->sweep_ns / 1e6, r->adpf_ns / 1e6, r->sync_wait_ns / 1e6,
            r->fs_ns / 1e6, r->sh_ns / 1e6, r->sleep_ns / 1e6, r->draws, r->passes, r->splits, r->early_kick_pass);
        fflush(g_drop_file);
    }
    if (g_drop_logged++ < 250) {
        VKLOG("[drop] f=%llu (%.2fs) disp=%.1f wall=%.1f | GPU busy=%.1f span=%.1f bub=%.1f pres=%.1f | rep=%.1f (desc=%.1f pipe=%.1f/%u tex=%.1f bc=%.1f psync=%.1f) | pool=+%.1f/-%.1f defrag=%.1f swp=%.1f adpf=%.1f sync=%.1f fs=%.1f | d=%u p=%u sp=%u ek=%d",
              (unsigned long long)r->frame, ts, r->disp_iv_ns / 1e6, r->wall_ns / 1e6,
              r->gpu_busy_ns / 1e6, r->gpu_span_ns / 1e6, r->gpu_bubble_ns / 1e6, r->pres_gpu_ns / 1e6,
              r->replay_ns / 1e6, r->desc_ns / 1e6, r->pipe_ns / 1e6, r->pipes_new,
              r->tex_up_ns / 1e6, r->bc_ns / 1e6, r->pools_sync_ns / 1e6,
              r->pool_add_ns / 1e6, r->pool_del_ns / 1e6, r->defrag_ns / 1e6, r->sweep_ns / 1e6,
              r->adpf_ns / 1e6, r->sync_wait_ns / 1e6, r->fs_ns / 1e6,
              r->draws, r->passes, r->splits, r->early_kick_pass);
    }
}

static drop_rec_t *drop_slot_locked(uint64_t frame) {
    if (!atomic_load_explicit(&g_vk_drop_log_on, memory_order_relaxed)) return NULL;
    drop_rec_t *r = &g_drop[frame & (DROP_RING - 1)];
    if (!r->valid || r->frame != frame) {
        memset(r, 0, sizeof *r);
        r->frame = frame;
        r->valid = 1;
    }
    return r;
}

static uint64_t g_prof_t0_ns;

// ---------------- ATrace & Vulkan Debug Labels ----------------
void vk_prof_atrace_begin(const char *name) {
    if (!g_vk_atrace_on || !ATrace_isEnabled()) return;
    ATrace_beginSection(name);
}
void vk_prof_atrace_beginf(const char *fmt, ...) {
    if (!g_vk_atrace_on || !ATrace_isEnabled()) return;
    char buf[128];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof buf, fmt, ap);
    va_end(ap);
    ATrace_beginSection(buf);
}
void vk_prof_atrace_end(void) {
    if (!g_vk_atrace_on || !ATrace_isEnabled()) return;
    ATrace_endSection();
}

void dm_prof_atrace_begin(const char *name) { vk_prof_atrace_begin(name); }
void dm_prof_atrace_end(void) { vk_prof_atrace_end(); }

void vk_prof_cmd_label_begin(VkCommandBuffer cb, const char *fmt, ...) {
    if (!g_vk_dbg_markers_on || !V.p_cmd_begin_label) return;
    char buf[128];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof buf, fmt, ap);
    va_end(ap);
    VkDebugUtilsLabelEXT l = {VK_STRUCTURE_TYPE_DEBUG_UTILS_LABEL_EXT, NULL, buf, {0.2f, 0.7f, 0.9f, 1.0f}};
    V.p_cmd_begin_label(cb, &l);
}
void vk_prof_cmd_label_end(VkCommandBuffer cb) {
    if (!g_vk_dbg_markers_on || !V.p_cmd_end_label) return;
    V.p_cmd_end_label(cb);
}

// ---------------- Calibrated Timestamps (GPU <-> CLOCK_MONOTONIC) ----------------
static pthread_mutex_t g_cal_mu = PTHREAD_MUTEX_INITIALIZER;
static int g_cal_valid;
static uint64_t g_cal_gpu_tick, g_cal_mono_ns, g_cal_max_dev_ns, g_cal_last_ns;

void vk_prof_calibrate(int force) {
    if (!V.has_cal_ts || !V.p_get_cal_ts) return;
    uint64_t now = prof_mono_ns();
    if (!force && g_cal_valid && now - g_cal_last_ns < 1000000000ull) return;
    VkCalibratedTimestampInfoKHR infos[2] = {
        {VK_STRUCTURE_TYPE_CALIBRATED_TIMESTAMP_INFO_KHR, NULL, VK_TIME_DOMAIN_DEVICE_KHR},
        {VK_STRUCTURE_TYPE_CALIBRATED_TIMESTAMP_INFO_KHR, NULL, VK_TIME_DOMAIN_CLOCK_MONOTONIC_KHR},
    };
    uint64_t ts[2] = {0, 0}, max_dev = 0;
    VkResult r = V.p_get_cal_ts(V.dev, 2, infos, ts, &max_dev);
    if (r == VK_SUCCESS && ts[0] && ts[1]) {
        pthread_mutex_lock(&g_cal_mu);
        int first = !g_cal_valid;
        g_cal_gpu_tick = ts[0];
        g_cal_mono_ns = ts[1];
        g_cal_max_dev_ns = max_dev;
        g_cal_last_ns = now;
        g_cal_valid = 1;
        pthread_mutex_unlock(&g_cal_mu);
        if (first) {
            VKLOG("[prof] calibrated timestamps active (maxDeviation %.2f us, timestampPeriod %.6f ns)",
                  max_dev / 1e3, (double)V.props.limits.timestampPeriod);
        }
    } else if (force && !g_cal_valid) {
        VKLOG("[prof] calibrated timestamps query failed: %d", r);
    }
}

int vk_prof_has_calibration(void) { return g_cal_valid; }

uint64_t vk_prof_gpu_to_mono_ns(uint64_t gpu_tick) {
    if (!gpu_tick || !g_cal_valid) return 0;
    pthread_mutex_lock(&g_cal_mu);
    uint64_t g0 = g_cal_gpu_tick, m0 = g_cal_mono_ns;
    pthread_mutex_unlock(&g_cal_mu);
    double period = (double)V.props.limits.timestampPeriod;
    int64_t dt_ticks = (int64_t)(gpu_tick - g0);
    int64_t dt_ns = (int64_t)((double)dt_ticks * period);
    return (uint64_t)((int64_t)m0 + dt_ns);
}

// ---------------- Correlated Per-Frame Timeline (DM_VK_TIMELINE) ----------------
enum { TL_CAP = 2048, TL_DRAIN = 16 };
typedef struct {
    uint64_t frame;
    int used;
    // Acquire & pacing (game thread)
    uint64_t acq_t0, acq_t1, pace_ns, pq_ns, acq_sync_fence;
    int acq_idx;
    // Guest sync waits (game thread)
    uint32_t sync_waits, sync_already, sync_kind;
    uint64_t sync_wait_ns, sync_max_ns, sync_wait_fence, sync_cur_fence, sync_t0, sync_t1;
    // Submit / replay / pools sync (game or replay thread)
    uint32_t sub_count, splits, draws, passes, pipes_built;
    uint64_t sub_t0, sub_t1, pools_sync_ns, pools_sync_bytes, pools_mprot;
    uint64_t faults_start, faults_end;
    uint64_t replay_ns, desc_ns, pipe_ns, qsub_ns, tex_up_ns, tex_up_bytes;
    uint64_t fence_first, fence_last;
    // GPU execution & completion (completion thread)
    uint32_t gpu_parts;
    uint64_t gpu_t0, gpu_t1, gpu_span_ns, gpu_busy_ns, gpu_bubble_ns;
    uint64_t comp_wake, comp_done;
    // Present & display timing (game thread + present thread)
    uint64_t pres_call_t0, pres_call_t1;
    uint32_t pres_id;
    uint64_t pres_acq_t0, pres_acq_t1, pres_sub_t0, pres_sub_t1;
    uint64_t pres_gpu_t0, pres_gpu_t1;
    uint64_t disp_desired, disp_actual, disp_earliest, disp_margin, disp_refresh;
} tl_rec_t;

static pthread_mutex_t g_tl_mu = PTHREAD_MUTEX_INITIALIZER;
static tl_rec_t *g_tl;
static uint64_t g_tl_start, g_tl_end;   // capture [g_tl_start, g_tl_end)
static int g_tl_state;                  // 0 off, 1 waiting for start, 2 capturing, 3 draining

static tl_rec_t *tl_slot_locked(uint64_t frame) {
    if (!g_tl || g_tl_state < 2 || frame < g_tl_start || frame >= g_tl_end) return NULL;
    tl_rec_t *r = &g_tl[frame - g_tl_start];
    if (!r->used) {
        memset(r, 0, sizeof *r);
        r->frame = frame;
        r->used = 1;
    }
    return r;
}

static int dbl_cmp(const void *a, const void *b) {
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}
static double pct_of(double *v, int n, int p) {
    if (n <= 0) return 0;
    qsort(v, (size_t)n, sizeof *v, dbl_cmp);
    int idx = (n * p) / 100;
    if (idx >= n) idx = n - 1;
    return v[idx];
}

static void tl_flush_locked(void) {
    uint64_t n = g_tl_end > g_tl_start ? g_tl_end - g_tl_start : 0;
    const char *root = getenv("DM_ROOT");
    char path[1024];
    snprintf(path, sizeof path, "%s/vk_timeline.tsv", root ? root : ".");
    FILE *f = fopen(path, "w");
    if (!f) {
        VKLOG("[RED] [prof] cannot open %s", path);
        return;
    }
    fprintf(f, "# correlated CPU/GPU/Display timeline; all *_ms timestamps are CLOCK_MONOTONIC ms relative to t0 (calibrated=%d, max_dev_us=%.2f, period_ns=%.6f)\n",
            g_cal_valid, g_cal_max_dev_ns / 1e3, (double)V.props.limits.timestampPeriod);
    fprintf(f,
        "frame\tacq_t0\tacq_t1\tpace_ms\tpq_ms\tacq_idx\tacq_sync_f\t"
        "sync_n\tsync_alr\tsync_ms\tsync_max_ms\tsync_kind\tsync_f\tsync_cur_f\tsync_t0\tsync_t1\t"
        "subs\tsub_t0\tsub_t1\tpools_ms\tpools_mb\tpools_mprot\tfault_pgs\t"
        "replay_ms\tdesc_ms\tpipe_ms\tqsub_ms\tsplits\tdraws\tpasses\tpipes_new\ttex_ms\ttex_mb\tfence0\tfence1\t"
        "gpu_parts\tgpu_t0\tgpu_t1\tgpu_span_ms\tgpu_busy_ms\tgpu_bubble_ms\tcomp_wake\tcomp_done\t"
        "pres_call\tpres_id\tpres_acq_ms\tpres_sub_ms\tpres_gpu_t0\tpres_gpu_t1\tpres_gpu_ms\t"
        "disp_desired\tdisp_actual\tdisp_earliest\tdisp_margin_ms\tdisp_iv_ms\trefresh_ms\n");

    double *iv_all = calloc((size_t)n + 1, sizeof(double));
    double *gpu_busy_all = calloc((size_t)n + 1, sizeof(double));
    double *gpu_span_all = calloc((size_t)n + 1, sizeof(double));
    double *gpu_bub_all = calloc((size_t)n + 1, sizeof(double));
    double *sync_all = calloc((size_t)n + 1, sizeof(double));
    double *pools_all = calloc((size_t)n + 1, sizeof(double));
    double *replay_all = calloc((size_t)n + 1, sizeof(double));
    double *pres_gpu_all = calloc((size_t)n + 1, sizeof(double));
    int n_iv = 0, n_gpu = 0, n_sync = 0, n_pools = 0, n_rep = 0, n_pgpu = 0;
    int ok_cnt = 0, miss_cnt = 0;
    double ok_gbusy = 0, ok_gspan = 0, ok_gbub = 0, ok_sync = 0, ok_pools = 0, ok_rep = 0, ok_pgpu = 0;
    double ms_gbusy = 0, ms_gspan = 0, ms_gbub = 0, ms_sync = 0, ms_pools = 0, ms_rep = 0, ms_pgpu = 0;

    uint64_t prev_disp = 0;
    for (uint64_t i = 0; i < n; i++) {
        const tl_rec_t *r = &g_tl[i];
        if (!r->used) continue;
        double rel = (double)g_prof_t0_ns;
#define REL(x) ((x) ? ((double)(x) - rel) / 1e6 : 0.0)
        double disp_iv = (r->disp_actual && prev_disp && r->disp_actual > prev_disp) ? (double)(r->disp_actual - prev_disp) / 1e6 : 0.0;
        if (r->disp_actual) prev_disp = r->disp_actual;
        double pres_gpu_ms = (r->pres_gpu_t1 > r->pres_gpu_t0) ? (double)(r->pres_gpu_t1 - r->pres_gpu_t0) / 1e6 : 0.0;
        uint64_t fpg = r->faults_end >= r->faults_start ? r->faults_end - r->faults_start : 0;

        fprintf(f,
            "%llu\t%.3f\t%.3f\t%.3f\t%.3f\t%d\t%llu\t"
            "%u\t%u\t%.3f\t%.3f\t%u\t%llu\t%llu\t%.3f\t%.3f\t"
            "%u\t%.3f\t%.3f\t%.3f\t%.3f\t%llu\t%llu\t"
            "%.3f\t%.3f\t%.3f\t%.3f\t%u\t%u\t%u\t%u\t%.3f\t%.3f\t%llu\t%llu\t"
            "%u\t%.3f\t%.3f\t%.3f\t%.3f\t%.3f\t%.3f\t%.3f\t"
            "%.3f\t%u\t%.3f\t%.3f\t%.3f\t%.3f\t%.3f\t"
            "%.3f\t%.3f\t%.3f\t%.3f\t%.3f\t%.3f\n",
            (unsigned long long)r->frame, REL(r->acq_t0), REL(r->acq_t1), r->pace_ns / 1e6, r->pq_ns / 1e6, r->acq_idx, (unsigned long long)r->acq_sync_fence,
            r->sync_waits, r->sync_already, r->sync_wait_ns / 1e6, r->sync_max_ns / 1e6, r->sync_kind, (unsigned long long)r->sync_wait_fence, (unsigned long long)r->sync_cur_fence, REL(r->sync_t0), REL(r->sync_t1),
            r->sub_count, REL(r->sub_t0), REL(r->sub_t1), r->pools_sync_ns / 1e6, r->pools_sync_bytes / 1048576.0, (unsigned long long)r->pools_mprot, (unsigned long long)fpg,
            r->replay_ns / 1e6, r->desc_ns / 1e6, r->pipe_ns / 1e6, r->qsub_ns / 1e6, r->splits, r->draws, r->passes, r->pipes_built, r->tex_up_ns / 1e6, r->tex_up_bytes / 1048576.0, (unsigned long long)r->fence_first, (unsigned long long)r->fence_last,
            r->gpu_parts, REL(r->gpu_t0), REL(r->gpu_t1), r->gpu_span_ns / 1e6, r->gpu_busy_ns / 1e6, r->gpu_bubble_ns / 1e6, REL(r->comp_wake), REL(r->comp_done),
            REL(r->pres_call_t0), r->pres_id, (r->pres_acq_t1 > r->pres_acq_t0 ? (r->pres_acq_t1 - r->pres_acq_t0) / 1e6 : 0.0), (r->pres_sub_t1 > r->pres_sub_t0 ? (r->pres_sub_t1 - r->pres_sub_t0) / 1e6 : 0.0),
            REL(r->pres_gpu_t0), REL(r->pres_gpu_t1), pres_gpu_ms,
            REL(r->disp_desired), REL(r->disp_actual), REL(r->disp_earliest), ((int64_t)r->disp_margin) / 1e6, disp_iv, r->disp_refresh / 1e6);
#undef REL
        if (disp_iv > 0) {
            iv_all[n_iv++] = disp_iv;
            if (disp_iv <= 20.0) {
                ok_cnt++; ok_gbusy += r->gpu_busy_ns / 1e6; ok_gspan += r->gpu_span_ns / 1e6; ok_gbub += r->gpu_bubble_ns / 1e6;
                ok_sync += r->sync_wait_ns / 1e6; ok_pools += r->pools_sync_ns / 1e6; ok_rep += r->replay_ns / 1e6; ok_pgpu += pres_gpu_ms;
            } else {
                miss_cnt++; ms_gbusy += r->gpu_busy_ns / 1e6; ms_gspan += r->gpu_span_ns / 1e6; ms_gbub += r->gpu_bubble_ns / 1e6;
                ms_sync += r->sync_wait_ns / 1e6; ms_pools += r->pools_sync_ns / 1e6; ms_rep += r->replay_ns / 1e6; ms_pgpu += pres_gpu_ms;
            }
        }
        if (r->gpu_span_ns > 0) {
            gpu_busy_all[n_gpu] = r->gpu_busy_ns / 1e6;
            gpu_span_all[n_gpu] = r->gpu_span_ns / 1e6;
            gpu_bub_all[n_gpu] = r->gpu_bubble_ns / 1e6;
            n_gpu++;
        }
        sync_all[n_sync++] = r->sync_wait_ns / 1e6;
        pools_all[n_pools++] = r->pools_sync_ns / 1e6;
        replay_all[n_rep++] = r->replay_ns / 1e6;
        if (pres_gpu_ms > 0) pres_gpu_all[n_pgpu++] = pres_gpu_ms;
    }
    fclose(f);
    VKLOG("[prof] timeline written: %llu frames [%llu..%llu) -> %s",
          (unsigned long long)n, (unsigned long long)g_tl_start, (unsigned long long)g_tl_end, path);
    VKLOG("[prof] timeline summary: disp_iv p50 %.2f / p95 %.2f / p99 %.2f ms (%d); GPU busy p50 %.2f / p95 %.2f ms, GPU span p50 %.2f / p95 %.2f ms, GPU bubble p50 %.2f / p95 %.2f ms; pres GPU p50 %.2f / p95 %.2f ms; syncWait p50 %.2f / p95 %.2f ms; poolsSync p50 %.2f / p95 %.2f ms; replay p50 %.2f / p95 %.2f ms",
          pct_of(iv_all, n_iv, 50), pct_of(iv_all, n_iv, 95), pct_of(iv_all, n_iv, 99), n_iv,
          pct_of(gpu_busy_all, n_gpu, 50), pct_of(gpu_busy_all, n_gpu, 95),
          pct_of(gpu_span_all, n_gpu, 50), pct_of(gpu_span_all, n_gpu, 95),
          pct_of(gpu_bub_all, n_gpu, 50), pct_of(gpu_bub_all, n_gpu, 95),
          pct_of(pres_gpu_all, n_pgpu, 50), pct_of(pres_gpu_all, n_pgpu, 95),
          pct_of(sync_all, n_sync, 50), pct_of(sync_all, n_sync, 95),
          pct_of(pools_all, n_pools, 50), pct_of(pools_all, n_pools, 95),
          pct_of(replay_all, n_rep, 50), pct_of(replay_all, n_rep, 95));
    if (ok_cnt || miss_cnt) {
        VKLOG("[prof] timeline on-time (<=20ms, n=%d): mean GPU busy %.2f / span %.2f / bubble %.2f / presGPU %.2f / sync %.2f / pools %.2f / replay %.2f ms",
              ok_cnt, ok_cnt ? ok_gbusy / ok_cnt : 0, ok_cnt ? ok_gspan / ok_cnt : 0, ok_cnt ? ok_gbub / ok_cnt : 0,
              ok_cnt ? ok_pgpu / ok_cnt : 0, ok_cnt ? ok_sync / ok_cnt : 0, ok_cnt ? ok_pools / ok_cnt : 0, ok_cnt ? ok_rep / ok_cnt : 0);
        VKLOG("[prof] timeline missed (>20ms, n=%d): mean GPU busy %.2f / span %.2f / bubble %.2f / presGPU %.2f / sync %.2f / pools %.2f / replay %.2f ms",
              miss_cnt, miss_cnt ? ms_gbusy / miss_cnt : 0, miss_cnt ? ms_gspan / miss_cnt : 0, miss_cnt ? ms_gbub / miss_cnt : 0,
              miss_cnt ? ms_pgpu / miss_cnt : 0, miss_cnt ? ms_sync / miss_cnt : 0, miss_cnt ? ms_pools / miss_cnt : 0, miss_cnt ? ms_rep / miss_cnt : 0);
    }
    free(iv_all); free(gpu_busy_all); free(gpu_span_all); free(gpu_bub_all);
    free(sync_all); free(pools_all); free(replay_all); free(pres_gpu_all);
}

void vk_prof_init(void) {
    g_prof_t0_ns = prof_mono_ns();
    lp_init_once();
    const char *e;
    g_vk_atrace_on = (e = getenv("DM_VK_ATRACE")) && atoi(e) != 0;
    g_vk_dbg_markers_on = (e = getenv("DM_VK_DEBUG_MARKERS")) && atoi(e) != 0;
    g_vk_pipe_stats_on = (e = getenv("DM_VK_PIPE_STATS")) && atoi(e) != 0;
    g_vk_bench_noswap_on = (e = getenv("DM_VK_BENCH_NOSWAP")) && atoi(e) != 0;
    if (g_vk_atrace_on) VKLOG("[prof] ATrace markers enabled (DM_VK_ATRACE=1)");
    if (g_vk_dbg_markers_on) VKLOG("[prof] Vulkan debug labels enabled (DM_VK_DEBUG_MARKERS=1, fn=%s)", V.p_cmd_begin_label ? "loaded" : "missing");
    if (g_vk_pipe_stats_on) VKLOG("[prof] pipeline executable stats enabled (DM_VK_PIPE_STATS=1, ext=%s)", V.has_pipe_exec ? "yes" : "no");
    if (g_vk_bench_noswap_on) VKLOG("[BENCH] DM_VK_BENCH_NOSWAP=1: presentation skipped (diagnostic throughput mode only)");
    if (lp_file_on()) VKLOG("[loadprof] loading-pipeline profiler active (DM_LOAD_PROF=1)");
    if (atomic_load_explicit(&g_vk_drop_log_on, memory_order_relaxed)) VKLOG("[drop] per-frame drop attribution active (DM_VK_DROP_LOG=1)");
    vk_rec_init();
    vk_prof_calibrate(1);
}

void vk_prof_frame_tick(uint64_t frame) {
    // Live toggle for DM_VK_DROP_LOG
    { const char *dl = getenv("DM_VK_DROP_LOG");
      int want = (dl && atoi(dl) != 0) ? 1 : 0;
      if (want != atomic_load_explicit(&g_vk_drop_log_on, memory_order_relaxed)) {
          atomic_store_explicit(&g_vk_drop_log_on, want, memory_order_release);
          if (want) {
              int st = atomic_load_explicit(&g_lp_state, memory_order_relaxed);
              if (st == 1) atomic_store_explicit(&g_lp_state, 3, memory_order_release);
              else if (st == 2) atomic_store_explicit(&g_lp_state, 4, memory_order_release);
              vk_prof_calibrate(1);
          }
      }
    }
    uint64_t now = (lp_file_on() || atomic_load_explicit(&g_vk_drop_log_on, memory_order_relaxed) || vk_rec_enabled()) ? prof_mono_ns() : 0;
    if (vk_rec_enabled()) vk_rec_frame_tick(frame, now);
    if (atomic_load_explicit(&g_vk_drop_log_on, memory_order_relaxed)) {
        pthread_mutex_lock(&g_drop_mu);
        uint64_t wall = g_drop_prev_tick && now > g_drop_prev_tick ? now - g_drop_prev_tick : 0;
        g_drop_prev_tick = now;
        drop_rec_t *r = drop_slot_locked(frame);
        if (r) {
            r->tick_ns = now;
            r->wall_ns = wall;
            r->early_kick_pass = atomic_exchange_explicit(&g_last_early_kick_pass, 0, memory_order_relaxed);
            uint64_t cur_lp[DM_LP_COUNT];
            for (int i = 0; i < DM_LP_COUNT; i++) {
                cur_lp[i] = atomic_load_explicit(&g_lp_ns[i], memory_order_relaxed);
            }
            if (frame > 0) {
                r->pool_add_ns = cur_lp[DM_LP_POOL_ADD] - g_drop_prev_lp[DM_LP_POOL_ADD];
                r->pool_del_ns = cur_lp[DM_LP_POOL_DEL] - g_drop_prev_lp[DM_LP_POOL_DEL];
                r->bc_ns = cur_lp[DM_LP_BC_DECODE] - g_drop_prev_lp[DM_LP_BC_DECODE];
                r->defrag_ns = cur_lp[DM_LP_DEFRAG] - g_drop_prev_lp[DM_LP_DEFRAG];
                r->sweep_ns = cur_lp[DM_LP_SWEEP] - g_drop_prev_lp[DM_LP_SWEEP];
                r->adpf_ns = cur_lp[DM_LP_ADPF_SCAN] - g_drop_prev_lp[DM_LP_ADPF_SCAN];
                r->fs_ns = (cur_lp[DM_LP_FS_READ] - g_drop_prev_lp[DM_LP_FS_READ]) + (cur_lp[DM_LP_FS_OPEN] - g_drop_prev_lp[DM_LP_FS_OPEN]);
                r->sh_ns = (cur_lp[DM_LP_SH_ZSTD] - g_drop_prev_lp[DM_LP_SH_ZSTD]) + (cur_lp[DM_LP_SH_REWRITE] - g_drop_prev_lp[DM_LP_SH_REWRITE]) + (cur_lp[DM_LP_SH_MOD] - g_drop_prev_lp[DM_LP_SH_MOD]);
                r->sleep_ns = cur_lp[DM_LP_GUEST_SLEEP] - g_drop_prev_lp[DM_LP_GUEST_SLEEP];
            }
            memcpy(g_drop_prev_lp, cur_lp, sizeof cur_lp);
        }
        if (frame >= 16) {
            drop_rec_t *old = &g_drop[(frame - 12) & (DROP_RING - 1)];
            if (old->valid && old->frame == frame - 12) {
                drop_emit_locked(old);
                old->valid = 0;
            }
        }
        pthread_mutex_unlock(&g_drop_mu);
    }
    if (lp_file_on()) {
        int force = (frame > 0 && frame % 300 == 0);
        lp_flush_window(frame, now, force);
    }
    // Poll live DM_VK_TIMELINE when idle
    if (g_tl_state == 0) {
        const char *e = getenv("DM_VK_TIMELINE");
        if (e && *e && atoi(e) > 0) {
            int count = atoi(e);
            if (count == 1) count = 300;
            if (count > TL_CAP) count = TL_CAP;
            uint64_t start = frame + 1;
            const char *at = strchr(e, '@');
            if (at && atoll(at + 1) > 0) {
                uint64_t req = (uint64_t)atoll(at + 1);
                if (req > start) start = req;
            }
            setenv("DM_VK_TIMELINE", "0", 1);
            pthread_mutex_lock(&g_tl_mu);
            if (!g_tl) g_tl = calloc(TL_CAP, sizeof *g_tl);
            else memset(g_tl, 0, sizeof *g_tl * TL_CAP);
            g_tl_start = start;
            g_tl_end = start + (uint64_t)count;
            g_tl_state = frame + 1 >= start ? 2 : 1;
            if (g_tl_state == 2) atomic_store_explicit(&g_vk_tl_active, 1, memory_order_release);
            pthread_mutex_unlock(&g_tl_mu);
            vk_prof_calibrate(1);
            VKLOG("[prof] timeline armed: %d frames [%llu..%llu)", count, (unsigned long long)g_tl_start, (unsigned long long)g_tl_end);
        }
        return;
    }
    if (g_tl_state == 1 && frame + 1 >= g_tl_start) {
        pthread_mutex_lock(&g_tl_mu);
        g_tl_state = 2;
        atomic_store_explicit(&g_vk_tl_active, 1, memory_order_release);
        pthread_mutex_unlock(&g_tl_mu);
        vk_prof_calibrate(1);
        return;
    }
    if (g_tl_state == 2) {
        if ((frame - g_tl_start) % 60 == 0) vk_prof_calibrate(0);
        if (frame >= g_tl_end) {
            pthread_mutex_lock(&g_tl_mu);
            g_tl_state = 3;
            pthread_mutex_unlock(&g_tl_mu);
        }
        return;
    }
    if (g_tl_state == 3 && frame >= g_tl_end + TL_DRAIN) {
        pthread_mutex_lock(&g_tl_mu);
        atomic_store_explicit(&g_vk_tl_active, 0, memory_order_release);
        tl_flush_locked();
        g_tl_state = 0;
        pthread_mutex_unlock(&g_tl_mu);
    }
}

// ---------------- Strong hooks called from hle_nvn.c ----------------
void dm_prof_nvn_acquire(uint64_t frame, uint64_t t0, uint64_t t1, uint64_t pace_ns, uint64_t pq_ns, int idx, uint64_t sync_fence) {
    if (!vk_prof_timeline_active()) return;
    if (vk_rec_enabled()) vk_rec_on_acquire(frame, t1 > t0 ? t1 - t0 : 0, pace_ns);
    if (atomic_load_explicit(&g_vk_tl_active, memory_order_relaxed)) {
        pthread_mutex_lock(&g_tl_mu);
        tl_rec_t *r = tl_slot_locked(frame);
        if (r) {
            if (!r->acq_t0) r->acq_t0 = t0;
            r->acq_t1 = t1;
            r->pace_ns += pace_ns;
            r->pq_ns += pq_ns;
            r->acq_idx = idx;
            r->acq_sync_fence = sync_fence;
        }
        pthread_mutex_unlock(&g_tl_mu);
    }
}

void dm_prof_nvn_syncwait(uint64_t frame, uint64_t t0, uint64_t t1, uint32_t kind, uint64_t wait_fence, uint64_t cur_fence, int already) {
    uint64_t dt = (!already && t1 > t0) ? t1 - t0 : 0;
    if (dt && dm_load_prof_enabled()) dm_load_prof_add(DM_LP_SYNC_WAIT, 1, 0, dt);
    if (!vk_prof_timeline_active()) return;
    if (vk_rec_enabled()) vk_rec_on_syncwait(frame, dt, already);
    if (atomic_load_explicit(&g_vk_tl_active, memory_order_relaxed)) {
        pthread_mutex_lock(&g_tl_mu);
        tl_rec_t *r = tl_slot_locked(frame);
        if (r) {
            if (already) r->sync_already++;
            else {
                r->sync_waits++;
                r->sync_wait_ns += dt;
                if (dt >= r->sync_max_ns) {
                    r->sync_max_ns = dt;
                    r->sync_kind = kind;
                    r->sync_wait_fence = wait_fence;
                    r->sync_cur_fence = cur_fence;
                    r->sync_t0 = t0;
                    r->sync_t1 = t1;
                }
            }
        }
        pthread_mutex_unlock(&g_tl_mu);
    }
    if (dt && atomic_load_explicit(&g_vk_drop_log_on, memory_order_relaxed)) {
        pthread_mutex_lock(&g_drop_mu);
        drop_rec_t *dr = drop_slot_locked(frame);
        if (dr) dr->sync_wait_ns += dt;
        pthread_mutex_unlock(&g_drop_mu);
    }
}

void dm_prof_nvn_present(uint64_t frame, uint64_t t0, uint64_t t1, int idx) {
    (void)idx;
    if (!atomic_load_explicit(&g_vk_tl_active, memory_order_relaxed)) return;
    pthread_mutex_lock(&g_tl_mu);
    tl_rec_t *r = tl_slot_locked(frame);
    if (r) {
        r->pres_call_t0 = t0;
        r->pres_call_t1 = t1;
    }
    pthread_mutex_unlock(&g_tl_mu);
}

// ---------------- Vulkan-side Timeline Hooks ----------------
void vk_prof_tl_pools_sync(uint64_t frame, uint64_t ns, uint64_t bytes, uint64_t mprot_calls) {
    if (!vk_prof_timeline_active()) return;
    if (vk_rec_enabled()) vk_rec_on_pools_sync(frame, ns);
    if (atomic_load_explicit(&g_vk_tl_active, memory_order_relaxed)) {
        pthread_mutex_lock(&g_tl_mu);
        tl_rec_t *r = tl_slot_locked(frame);
        if (r) {
            r->pools_sync_ns += ns;
            r->pools_sync_bytes += bytes;
            r->pools_mprot += mprot_calls;
        }
        pthread_mutex_unlock(&g_tl_mu);
    }
    if (atomic_load_explicit(&g_vk_drop_log_on, memory_order_relaxed)) {
        pthread_mutex_lock(&g_drop_mu);
        drop_rec_t *dr = drop_slot_locked(frame);
        if (dr) dr->pools_sync_ns += ns;
        pthread_mutex_unlock(&g_drop_mu);
    }
}

void vk_prof_tl_submit_cpu(uint64_t frame, uint64_t t0, uint64_t t1, uint64_t replay_ns, uint64_t desc_ns,
                           uint64_t pipe_ns, uint64_t qsub_ns, uint32_t splits, uint32_t draws, uint32_t passes,
                           uint32_t pipes_built, uint64_t tex_up_ns, uint64_t tex_up_bytes, uint64_t fence,
                           uint64_t faults_now) {
    if (!vk_prof_timeline_active()) return;
    if (vk_rec_enabled()) {
        vk_rec_on_submit_cpu(frame, t0, t1, replay_ns, desc_ns, pipe_ns, qsub_ns, splits, draws, passes,
                             pipes_built, tex_up_ns, tex_up_bytes);
    }
    if (atomic_load_explicit(&g_vk_tl_active, memory_order_relaxed)) {
        pthread_mutex_lock(&g_tl_mu);
        tl_rec_t *r = tl_slot_locked(frame);
        if (r) {
            if (!r->sub_count) {
                r->sub_t0 = t0;
                r->fence_first = fence;
                r->faults_start = faults_now;
            }
            r->sub_count++;
            r->sub_t1 = t1;
            r->fence_last = fence;
            r->faults_end = faults_now;
            r->replay_ns += replay_ns;
            r->desc_ns += desc_ns;
            r->pipe_ns += pipe_ns;
            r->qsub_ns += qsub_ns;
            r->splits += splits;
            r->draws += draws;
            r->passes += passes;
            r->pipes_built += pipes_built;
            r->tex_up_ns += tex_up_ns;
            r->tex_up_bytes += tex_up_bytes;
        }
        pthread_mutex_unlock(&g_tl_mu);
    }
    if (atomic_load_explicit(&g_vk_drop_log_on, memory_order_relaxed)) {
        pthread_mutex_lock(&g_drop_mu);
        drop_rec_t *dr = drop_slot_locked(frame);
        if (dr) {
            dr->replay_ns += replay_ns;
            dr->desc_ns += desc_ns;
            dr->pipe_ns += pipe_ns;
            dr->qsub_ns += qsub_ns;
            dr->splits += splits;
            dr->draws += draws;
            dr->passes += passes;
            dr->pipes_new += pipes_built;
            dr->tex_up_ns += tex_up_ns;
            dr->tex_up_bytes += tex_up_bytes;
        }
        pthread_mutex_unlock(&g_drop_mu);
    }
}

void vk_prof_tl_gpu_complete(uint64_t frame, uint64_t fence, int nparts, const uint64_t *part_t0,
                             const uint64_t *part_t1, uint64_t wake_ns, uint64_t done_ns) {
    (void)fence;
    if (!vk_prof_timeline_active() || nparts <= 0) return;
    double period = (double)V.props.limits.timestampPeriod;
    uint64_t s[32], e[32];
    int m = 0;
    for (int i = 0; i < nparts && i < 32; i++) {
        if (part_t0[i] && part_t1[i] > part_t0[i]) { s[m] = part_t0[i]; e[m] = part_t1[i]; m++; }
    }
    uint64_t busy_ns = 0, first_tick = 0, last_tick = 0, span_ns = 0;
    if (m > 0) {
        for (int i = 1; i < m; i++) {
            uint64_t ks = s[i], ke = e[i]; int j = i - 1;
            while (j >= 0 && s[j] > ks) { s[j + 1] = s[j]; e[j + 1] = e[j]; j--; }
            s[j + 1] = ks; e[j + 1] = ke;
        }
        first_tick = s[0];
        uint64_t cur_s = s[0], cur_e = e[0], busy_ticks = 0;
        for (int i = 1; i < m; i++) {
            if (s[i] <= cur_e) {
                if (e[i] > cur_e) cur_e = e[i];
            } else {
                busy_ticks += cur_e - cur_s;
                cur_s = s[i]; cur_e = e[i];
            }
        }
        busy_ticks += cur_e - cur_s;
        last_tick = cur_e;
        busy_ns = (uint64_t)((double)busy_ticks * period);
        span_ns = (last_tick > first_tick) ? (uint64_t)((double)(last_tick - first_tick) * period) : 0;
    }
    uint64_t bubble_ns = span_ns > busy_ns ? span_ns - busy_ns : 0;
    uint64_t part0_ns = (part_t0[0] && part_t1[0] > part_t0[0]) ? (uint64_t)((double)(part_t1[0] - part_t0[0]) * period) : 0;

    if (vk_rec_enabled()) {
        uint64_t m0 = vk_prof_gpu_to_mono_ns(first_tick);
        uint64_t m1 = vk_prof_gpu_to_mono_ns(last_tick);
        vk_rec_on_gpu_complete(frame, nparts, busy_ns, span_ns, bubble_ns, part0_ns, m0, m1);
    }

    if (atomic_load_explicit(&g_vk_tl_active, memory_order_relaxed)) {
        uint64_t m0 = vk_prof_gpu_to_mono_ns(first_tick);
        uint64_t m1 = vk_prof_gpu_to_mono_ns(last_tick);
        pthread_mutex_lock(&g_tl_mu);
        tl_rec_t *r = tl_slot_locked(frame);
        if (r) {
            r->gpu_parts += (uint32_t)nparts;
            if (m0 && (!r->gpu_t0 || m0 < r->gpu_t0)) r->gpu_t0 = m0;
            if (m1 > r->gpu_t1) r->gpu_t1 = m1;
            r->gpu_span_ns += span_ns;
            r->gpu_busy_ns += busy_ns;
            r->gpu_bubble_ns += bubble_ns;
            if (!r->comp_wake || wake_ns > r->comp_wake) r->comp_wake = wake_ns;
            if (done_ns > r->comp_done) r->comp_done = done_ns;
        }
        pthread_mutex_unlock(&g_tl_mu);
    }
    if (atomic_load_explicit(&g_vk_drop_log_on, memory_order_relaxed)) {
        pthread_mutex_lock(&g_drop_mu);
        drop_rec_t *dr = drop_slot_locked(frame);
        if (dr) {
            dr->gpu_busy_ns += busy_ns;
            dr->gpu_span_ns += span_ns;
            dr->gpu_bubble_ns += bubble_ns;
        }
        pthread_mutex_unlock(&g_drop_mu);
    }
}

void vk_prof_tl_present_win(uint64_t frame, uint32_t pid, uint64_t acq_t0, uint64_t acq_t1,
                            uint64_t sub_t0, uint64_t sub_t1) {
    if (vk_rec_enabled()) {
        vk_rec_on_present_win(frame, acq_t1 > acq_t0 ? acq_t1 - acq_t0 : 0, sub_t1 > sub_t0 ? sub_t1 - sub_t0 : 0);
    }
    if (!atomic_load_explicit(&g_vk_tl_active, memory_order_relaxed)) return;
    pthread_mutex_lock(&g_tl_mu);
    tl_rec_t *r = tl_slot_locked(frame);
    if (r) {
        r->pres_id = pid;
        r->pres_acq_t0 = acq_t0;
        r->pres_acq_t1 = acq_t1;
        r->pres_sub_t0 = sub_t0;
        r->pres_sub_t1 = sub_t1;
    }
    pthread_mutex_unlock(&g_tl_mu);
}

void vk_prof_tl_present_gpu(uint64_t frame, uint64_t gpu_t0, uint64_t gpu_t1) {
    if (!vk_prof_timeline_active() || !gpu_t0 || gpu_t1 <= gpu_t0) return;
    double period = (double)V.props.limits.timestampPeriod;
    uint64_t pres_ns = (uint64_t)((double)(gpu_t1 - gpu_t0) * period);
    if (vk_rec_enabled()) vk_rec_on_present_gpu(frame, pres_ns);
    if (atomic_load_explicit(&g_vk_tl_active, memory_order_relaxed)) {
        uint64_t m0 = vk_prof_gpu_to_mono_ns(gpu_t0);
        uint64_t m1 = vk_prof_gpu_to_mono_ns(gpu_t1);
        if (!m0 || m1 <= m0) { m0 = 1; m1 = 1 + pres_ns; }
        pthread_mutex_lock(&g_tl_mu);
        tl_rec_t *r = tl_slot_locked(frame);
        if (r) {
            r->pres_gpu_t0 = m0;
            r->pres_gpu_t1 = m1;
        }
        pthread_mutex_unlock(&g_tl_mu);
    }
    if (atomic_load_explicit(&g_vk_drop_log_on, memory_order_relaxed)) {
        pthread_mutex_lock(&g_drop_mu);
        drop_rec_t *dr = drop_slot_locked(frame);
        if (dr) dr->pres_gpu_ns += pres_ns;
        pthread_mutex_unlock(&g_drop_mu);
    }
}

void vk_prof_tl_display_timing(uint64_t frame, uint64_t desired_ns, uint64_t actual_ns,
                               uint64_t earliest_ns, uint64_t margin_ns, uint64_t refresh_ns) {
    if (!vk_prof_timeline_active()) return;
    if (vk_rec_enabled() && actual_ns) {
        vk_rec_on_display_timing(frame, actual_ns, (int64_t)margin_ns, refresh_ns);
    }
    if (atomic_load_explicit(&g_vk_tl_active, memory_order_relaxed)) {
        pthread_mutex_lock(&g_tl_mu);
        tl_rec_t *r = tl_slot_locked(frame);
        if (r) {
            r->disp_desired = desired_ns;
            r->disp_actual = actual_ns;
            r->disp_earliest = earliest_ns;
            r->disp_margin = margin_ns;
            r->disp_refresh = refresh_ns;
        }
        pthread_mutex_unlock(&g_tl_mu);
    }
    if (atomic_load_explicit(&g_vk_drop_log_on, memory_order_relaxed) && actual_ns) {
        pthread_mutex_lock(&g_drop_mu);
        drop_rec_t *dr = drop_slot_locked(frame);
        if (dr) {
            dr->disp_actual_ns = actual_ns;
            if (g_drop_prev_disp && actual_ns > g_drop_prev_disp) dr->disp_iv_ns = actual_ns - g_drop_prev_disp;
            g_drop_prev_disp = actual_ns;
        }
        pthread_mutex_unlock(&g_drop_mu);
    }
}

// ---------------- Pipeline Executable Properties (DM_VK_PIPE_STATS=1) ----------------
static pthread_mutex_t g_ps_mu = PTHREAD_MUTEX_INITIALIZER;
static FILE *g_ps_file;

static void ps_dump_pipeline(VkPipeline pipe, const char *kind, uint64_t k0, uint64_t k1, uint64_t k2,
                             uint32_t ncol, uint32_t cfmt0, uint32_t dfmt) {
    if (!g_vk_pipe_stats_on || !V.has_pipe_exec || !V.p_get_pipe_exec_props || !V.p_get_pipe_exec_stats) return;
    if (!pipe || pipe == (VkPipeline)1) return;
    VkPipelineInfoKHR pi = {VK_STRUCTURE_TYPE_PIPELINE_INFO_KHR, NULL, pipe};
    uint32_t nexec = 0;
    if (V.p_get_pipe_exec_props(V.dev, &pi, &nexec, NULL) != VK_SUCCESS || !nexec) return;
    if (nexec > 16) nexec = 16;
    VkPipelineExecutablePropertiesKHR props[16];
    for (uint32_t i = 0; i < nexec; i++) props[i] = (VkPipelineExecutablePropertiesKHR){VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_PROPERTIES_KHR};
    if (V.p_get_pipe_exec_props(V.dev, &pi, &nexec, props) != VK_SUCCESS) return;

    pthread_mutex_lock(&g_ps_mu);
    if (!g_ps_file) {
        const char *root = getenv("DM_ROOT");
        char path[1024];
        snprintf(path, sizeof path, "%s/vk_pipe_stats.tsv", root ? root : ".");
        g_ps_file = fopen(path, "w");
        if (g_ps_file) {
            fprintf(g_ps_file, "kind\tvs_or_cs\tfs\tgs\tncol\tcfmt0\tdfmt\texec_idx\tstages\texec_name\tsubgroup_size\tstats\n");
            VKLOG("[prof] pipeline executable stats -> %s", path);
        }
    }
    if (g_ps_file) {
        for (uint32_t i = 0; i < nexec; i++) {
            VkPipelineExecutableInfoKHR ei = {VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_INFO_KHR, NULL, pipe, i};
            uint32_t nstat = 0;
            if (V.p_get_pipe_exec_stats(V.dev, &ei, &nstat, NULL) != VK_SUCCESS) nstat = 0;
            if (nstat > 64) nstat = 64;
            VkPipelineExecutableStatisticKHR stats[64];
            for (uint32_t j = 0; j < nstat; j++) stats[j] = (VkPipelineExecutableStatisticKHR){VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_STATISTIC_KHR};
            if (nstat && V.p_get_pipe_exec_stats(V.dev, &ei, &nstat, stats) != VK_SUCCESS) nstat = 0;
            fprintf(g_ps_file, "%s\t%016llx\t%016llx\t%016llx\t%u\t%u\t%u\t%u\t%#x\t%s\t%u\t",
                    kind, (unsigned long long)k0, (unsigned long long)k1, (unsigned long long)k2,
                    ncol, cfmt0, dfmt, i, props[i].stages, props[i].name, props[i].subgroupSize);
            for (uint32_t j = 0; j < nstat; j++) {
                if (j) fputc(';', g_ps_file);
                fprintf(g_ps_file, "%s=", stats[j].name);
                switch (stats[j].format) {
                case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_BOOL32_KHR: fprintf(g_ps_file, "%u", stats[j].value.b32); break;
                case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_INT64_KHR:  fprintf(g_ps_file, "%lld", (long long)stats[j].value.i64); break;
                case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_UINT64_KHR: fprintf(g_ps_file, "%llu", (unsigned long long)stats[j].value.u64); break;
                case VK_PIPELINE_EXECUTABLE_STATISTIC_FORMAT_FLOAT64_KHR: fprintf(g_ps_file, "%.4g", stats[j].value.f64); break;
                default: fprintf(g_ps_file, "?"); break;
                }
            }
            fputc('\n', g_ps_file);
        }
        fflush(g_ps_file);
    }
    pthread_mutex_unlock(&g_ps_mu);
}

void vk_prof_pipe_stats_gfx(VkPipeline pipe, uint64_t vs, uint64_t fs, uint64_t gs,
                            uint32_t ncol, uint32_t cfmt0, uint32_t dfmt) {
    ps_dump_pipeline(pipe, "gfx", vs, fs, gs, ncol, cfmt0, dfmt);
}

void vk_prof_pipe_stats_comp(VkPipeline pipe, uint64_t cs) {
    ps_dump_pipeline(pipe, "comp", cs, 0, 0, 0, 0, 0);
}

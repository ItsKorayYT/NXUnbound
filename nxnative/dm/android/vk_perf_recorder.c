// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 nx2android-mali contributors
// Low-overhead real-time rolling performance flight recorder (DM_VK_RECORDER=1).
//
// Design:
//  - Fixed 256-frame ring buffer in RAM (zero per-frame heap allocation, zero disk I/O on frame threads).
//  - Async system telemetry sampler thread ("dm-vk-sys", 250 ms period, nice +10) reads cpufreq policies,
//    optional GPU sysfs, process RSS, and Android NDK thermal status/headroom into atomics.
//  - Whenever a frame misses its deadline (disp_iv > 20 ms, wall > 21 ms, or gpu_busy > 16.2 ms),
//    captures a coalesced context window (12 pre + drops + 6 post, up to 96 frames) and enqueues it
//    for the async low-priority writer thread ("dm-vk-rec", nice +10) -> $DM_ROOT/perf_recorder.tsv
//    and $DM_ROOT/perf_recorder_summary.txt.
#define _GNU_SOURCE
#include "vk_perf_recorder.h"
#include "vk_perf_recorder_core.h"
#include "gfx_vk_prof.h"
#include "gfx_vk_workers.h"
#include "nvn_dirty.h"
#include <dirent.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

_Atomic int g_vk_rec_on;

// Hooks implemented in peer runtime translation units (weak fallbacks keep standalone linking clean).
extern void dm_load_prof_snapshot(uint64_t n[DM_LP_COUNT], uint64_t b[DM_LP_COUNT], uint64_t ns[DM_LP_COUNT]);
__attribute__((weak)) uint32_t vk_df_pending_count(void) { return 0; }
__attribute__((weak)) void vk_early_kick_snapshot(int *mode, int *cur_pass, int *chunk_passes, int *max_splits) {
    if (mode) *mode = 0;
    if (cur_pass) *cur_pass = 0;
    if (chunk_passes) *chunk_passes = 0;
    if (max_splits) *max_splits = 0;
}
__attribute__((weak)) void vk_rec_exec_counters(uint64_t *dispatches, uint64_t *ro_depth, uint64_t *bar_full,
                                                uint64_t *bar_skip, uint32_t *prewarm_rem) {
    if (dispatches) *dispatches = 0;
    if (ro_depth) *ro_depth = 0;
    if (bar_full) *bar_full = 0;
    if (bar_skip) *bar_skip = 0;
    if (prewarm_rem) *prewarm_rem = 0;
}
__attribute__((weak)) void vk_present_timing_counters(uint64_t *resyncs, uint64_t *late) {
    if (resyncs) *resyncs = 0;
    if (late) *late = 0;
}
__attribute__((weak)) uint64_t dm_perf_boost_count(void) { return 0; }

// ---------------- Async 250 ms System Telemetry Sampler ("dm-vk-sys") ----------------
typedef struct {
    _Atomic int32_t cpu_mhz[3];
    _Atomic int32_t gpu_mhz;
    _Atomic int32_t gpu_util;
    _Atomic uint32_t rss_mb;
    _Atomic int32_t thermal_status;
    _Atomic int32_t thermal_headroom_pct;
} rec_sys_snap_t;

static rec_sys_snap_t g_sys;
static _Atomic int g_rec_stop;

static int read_int64_fd(int fd, int64_t *out) {
    if (fd < 0) return 0;
    char buf[96];
    ssize_t n = pread(fd, buf, sizeof buf - 1, 0);
    if (n <= 0) return 0;
    buf[n] = 0;
    char *end = NULL;
    long long v = strtoll(buf, &end, 10);
    if (end == buf) return 0;
    *out = (int64_t)v;
    return 1;
}

typedef struct AThermalManager AThermalManager;
typedef AThermalManager *(*fn_th_acquire)(void);
typedef int (*fn_th_status)(AThermalManager *);
typedef float (*fn_th_headroom)(AThermalManager *, int);

static void *sys_sampler_main(void *arg) {
    (void)arg;
    pthread_setname_np(pthread_self(), "dm-vk-sys");
    setpriority(PRIO_PROCESS, 0, 10);

    // Discover up to 3 distinct cpufreq policy clusters dynamically.
    int cpu_fd[3] = {-1, -1, -1};
    int ncpu_fd = 0;
    DIR *dir = opendir("/sys/devices/system/cpu/cpufreq");
    if (dir) {
        int pols[16], np = 0;
        struct dirent *de;
        while ((de = readdir(dir)) != NULL && np < 16) {
            if (!strncmp(de->d_name, "policy", 6)) {
                pols[np++] = atoi(de->d_name + 6);
            }
        }
        closedir(dir);
        // Sort ascending by policy index (typically little/mid -> big -> prime).
        for (int i = 0; i < np; i++) {
            for (int j = i + 1; j < np; j++) {
                if (pols[j] < pols[i]) { int t = pols[i]; pols[i] = pols[j]; pols[j] = t; }
            }
        }
        for (int i = 0; i < np && ncpu_fd < 3; i++) {
            char p[128];
            snprintf(p, sizeof p, "/sys/devices/system/cpu/cpufreq/policy%d/scaling_cur_freq", pols[i]);
            int fd = open(p, O_RDONLY | O_CLOEXEC);
            if (fd >= 0) cpu_fd[ncpu_fd++] = fd;
        }
    }

    // Optional GPU frequency / utilization sysfs (auto-probed once; stays -1 when SELinux hides them).
    const char *gpu_freq_paths[] = {
        "/sys/class/kgsl/kgsl-3d0/gpuclk",
        "/sys/kernel/gpu/gpu_clock",
        "/sys/class/misc/mali0/device/dvfs",
        NULL
    };
    const char *gpu_util_paths[] = {
        "/sys/class/misc/mali0/device/utilization",
        "/sys/kernel/ged/hal/gpu_utilization",
        "/sys/kernel/gpu/gpu_busy",
        NULL
    };
    int gpu_freq_fd = -1, gpu_util_fd = -1;
    for (int i = 0; gpu_freq_paths[i] && gpu_freq_fd < 0; i++)
        gpu_freq_fd = open(gpu_freq_paths[i], O_RDONLY | O_CLOEXEC);
    for (int i = 0; gpu_util_paths[i] && gpu_util_fd < 0; i++)
        gpu_util_fd = open(gpu_util_paths[i], O_RDONLY | O_CLOEXEC);

    int statm_fd = open("/proc/self/statm", O_RDONLY | O_CLOEXEC);
    long page_kb = sysconf(_SC_PAGESIZE) >> 10;
    if (page_kb <= 0) page_kb = 4;

    // Android NDK Thermal API (loaded dynamically via dlsym).
    fn_th_acquire p_acq = (fn_th_acquire)dlsym(RTLD_DEFAULT, "AThermal_acquireManager");
    fn_th_status p_stat = (fn_th_status)dlsym(RTLD_DEFAULT, "AThermal_getCurrentThermalStatus");
    fn_th_headroom p_hr = (fn_th_headroom)dlsym(RTLD_DEFAULT, "AThermal_getThermalHeadroom");
    AThermalManager *thm = p_acq ? p_acq() : NULL;
    uint32_t tick = 0;

    while (!atomic_load_explicit(&g_rec_stop, memory_order_relaxed)) {
        for (int i = 0; i < 3; i++) {
            int64_t khz = 0;
            if (read_int64_fd(cpu_fd[i], &khz) && khz > 0) {
                atomic_store_explicit(&g_sys.cpu_mhz[i], (int32_t)(khz / 1000), memory_order_relaxed);
            }
        }
        if (gpu_freq_fd >= 0) {
            int64_t v = 0;
            if (read_int64_fd(gpu_freq_fd, &v) && v > 0) {
                int32_t mhz = v > 10000000ll ? (int32_t)(v / 1000000ll) : v > 10000ll ? (int32_t)(v / 1000ll) : (int32_t)v;
                atomic_store_explicit(&g_sys.gpu_mhz, mhz, memory_order_relaxed);
            }
        }
        if (gpu_util_fd >= 0) {
            int64_t v = 0;
            if (read_int64_fd(gpu_util_fd, &v) && v >= 0 && v <= 100) {
                atomic_store_explicit(&g_sys.gpu_util, (int32_t)v, memory_order_relaxed);
            }
        }
        if (statm_fd >= 0) {
            char buf[96];
            ssize_t n = pread(statm_fd, buf, sizeof buf - 1, 0);
            if (n > 0) {
                buf[n] = 0;
                unsigned long sz = 0, rss = 0;
                if (sscanf(buf, "%lu %lu", &sz, &rss) == 2) {
                    atomic_store_explicit(&g_sys.rss_mb, (uint32_t)((rss * (unsigned long)page_kb) >> 10), memory_order_relaxed);
                }
            }
        }
        // Poll thermal status every 1 s, headroom every 2 s (Android rate-limits headroom calls).
        if (thm && p_stat && (tick % 4 == 0)) {
            atomic_store_explicit(&g_sys.thermal_status, (int32_t)p_stat(thm), memory_order_relaxed);
        }
        if (thm && p_hr && (tick % 8 == 0)) {
            float hr = p_hr(thm, 10);
            if (hr == hr && hr >= 0.0f && hr < 10.0f) {
                atomic_store_explicit(&g_sys.thermal_headroom_pct, (int32_t)(hr * 100.0f), memory_order_relaxed);
            }
        }
        tick++;
        struct timespec sl = {0, 250000000l};
        nanosleep(&sl, NULL);
    }

    for (int i = 0; i < 3; i++) if (cpu_fd[i] >= 0) close(cpu_fd[i]);
    if (gpu_freq_fd >= 0) close(gpu_freq_fd);
    if (gpu_util_fd >= 0) close(gpu_util_fd);
    if (statm_fd >= 0) close(statm_fd);
    return NULL;
}

// ---------------- Async Background Incident Writer ("dm-vk-rec") ----------------
enum { REC_Q_CAP = 16, REC_TOP_WORST = 24 };

typedef struct {
    uint32_t id;
    uint64_t trigger_frame;
    double t_s;
    uint32_t drops;
    double max_disp_ms;
    int cat;
    double gpu_busy_ms, gpu_bub_ms, tail_ms, rep_ms, sync_ms;
    uint32_t draws, passes;
    int32_t f0, f1, f2, th;
} rec_worst_t;

static pthread_mutex_t g_q_mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t g_q_cv = PTHREAD_COND_INITIALIZER;
static vk_rec_incident_t *g_q_buf;
static uint32_t g_q_head, g_q_tail, g_q_dropped;

// Session summary snapshot (updated atomically/under g_q_mu).
static uint64_t g_sum_total, g_sum_dropped, g_sum_gt25, g_sum_gt35, g_sum_cats[VK_RC_COUNT];
static int g_sum_dirty;
static rec_worst_t g_worst[REC_TOP_WORST];
static int g_nworst;

static void writer_record_worst(const vk_rec_incident_t *inc) {
    // Pick the worst drop frame inside the incident for the summary table.
    const vk_rec_frame_t *w = NULL;
    uint64_t best = 0;
    for (uint32_t i = 0; i < inc->count; i++) {
        const vk_rec_frame_t *f = &inc->frames[i];
        if (!f->is_drop) continue;
        uint64_t sc = f->disp_iv_ns > f->wall_ns ? f->disp_iv_ns : f->wall_ns;
        if (!w || sc > best) { w = f; best = sc; }
    }
    if (!w) return;
    rec_worst_t e = {
        inc->incident_id, inc->trigger_frame, w->t_rel_ns / 1e9, inc->drop_count,
        inc->max_disp_ns / 1e6, inc->primary_cat,
        w->gpu_busy_ns / 1e6, w->gpu_bubble_ns / 1e6, w->sub_to_gpu_end_ns / 1e6,
        w->replay_ns / 1e6, w->sync_wait_ns / 1e6,
        w->draws, w->passes, w->cpu_f0_mhz, w->cpu_f1_mhz, w->cpu_f2_mhz, w->thermal_status
    };
    int pos = g_nworst < REC_TOP_WORST ? g_nworst++ : REC_TOP_WORST - 1;
    if (pos == REC_TOP_WORST - 1 && g_nworst == REC_TOP_WORST && e.max_disp_ms <= g_worst[pos].max_disp_ms) return;
    g_worst[pos] = e;
    for (int i = pos; i > 0 && g_worst[i].max_disp_ms > g_worst[i - 1].max_disp_ms; i--) {
        rec_worst_t tmp = g_worst[i]; g_worst[i] = g_worst[i - 1]; g_worst[i - 1] = tmp;
    }
}

static void writer_flush_summary(const char *root) {
    char path[1024], tmp[1040];
    snprintf(path, sizeof path, "%s/perf_recorder_summary.txt", root);
    snprintf(tmp, sizeof tmp, "%s/perf_recorder_summary.tmp", root);
    FILE *f = fopen(tmp, "w");
    if (!f) return;
    uint64_t tot = g_sum_total, drp = g_sum_dropped, g25 = g_sum_gt25, g35 = g_sum_gt35;
    double pct = tot ? (100.0 * (double)drp / (double)tot) : 0.0;
    fprintf(f, "Phase 4 Rolling Performance Recorder Summary\n");
    fprintf(f, "frames=%llu  dropped=%llu (%.2f%%)  gt25ms=%llu  gt35ms=%llu  queue_dropped=%u\n\n",
            (unsigned long long)tot, (unsigned long long)drp, pct,
            (unsigned long long)g25, (unsigned long long)g35, g_q_dropped);
    fprintf(f, "Drop Category Breakdown:\n");
    for (int c = 1; c < VK_RC_COUNT; c++) {
        if (g_sum_cats[c]) {
            fprintf(f, "  %-14s %llu (%.1f%% of drops)\n", vk_rec_cat_name(c),
                    (unsigned long long)g_sum_cats[c], drp ? 100.0 * (double)g_sum_cats[c] / (double)drp : 0.0);
        }
    }
    fprintf(f, "\nTop %d Worst Incidents:\n", g_nworst);
    fprintf(f, "  id   t_s    trig_f  drops  max_disp  category       gBusy  gBub   tail   rep    sync   draws pass  cpu_mhz(0/1/2)  th\n");
    for (int i = 0; i < g_nworst; i++) {
        const rec_worst_t *w = &g_worst[i];
        fprintf(f, "  %-4u %6.1f %-7llu %-6u %7.2fms  %-14s %5.2f  %5.2f  %5.2f  %5.2f  %5.2f  %-5u %-4u  %4d/%4d/%4d   %d\n",
                w->id, w->t_s, (unsigned long long)w->trigger_frame, w->drops, w->max_disp_ms,
                vk_rec_cat_name(w->cat), w->gpu_busy_ms, w->gpu_bub_ms, w->tail_ms, w->rep_ms, w->sync_ms,
                w->draws, w->passes, w->f0, w->f1, w->f2, w->th);
    }
    fclose(f);
    rename(tmp, path);
}

static void writer_write_incident(FILE *fp, const vk_rec_incident_t *inc) {
    for (uint32_t i = 0; i < inc->count; i++) {
        const vk_rec_frame_t *r = &inc->frames[i];
        const char *role = r->is_drop ? "DROP" : (r->frame < inc->trigger_frame ? "pre" : "post");
        fprintf(fp,
            "%u\t%s\t%s\t%llu\t%.3f\t%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t%.3f\t%u\t%u\t"
            "%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t%u\t%.2f\t%.2f\t%.2f\t"
            "%u\t%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t%u\t%u\t%u\t%u\t%u\t%u\t%u\t"
            "%d\t%d\t%d\t%d\t%d\t"
            "%.2f\t%.2f\t%u\t%u\t%.2f\t"
            "%u\t%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t%u\t"
            "%u\t%.2f\t%.2f\t%.2f\t%u\t%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t"
            "%u\t%.2f\t%u\t%.2f\t%.2f\t%u\t%.2f\t%.2f\t%u\t%u\t%u\t%.2f\t%.2f\t%.2f\t"
            "%d\t%d\t%d\t%d\t%u\t%u\t%d\t%d\t%d\t%d\t%u\t%.2f\t%.2f\t%u\n",
            inc->incident_id, role, vk_rec_cat_name(r->category),
            (unsigned long long)r->frame, r->t_rel_ns / 1e9,
            r->wall_ns / 1e6, r->acq_ns / 1e6, r->pace_ns / 1e6,
            r->disp_iv_ns / 1e6, r->disp_margin_ns / 1e6, r->refresh_ns / 1e6,
            r->disp_resyncs, r->disp_late,
            r->gpu_busy_ns / 1e6, r->gpu_span_ns / 1e6, r->gpu_bubble_ns / 1e6, r->gpu_part0_ns / 1e6,
            r->sub_to_gpu_end_ns / 1e6, r->gpu_start_delay_ns / 1e6, r->gpu_parts,
            r->pres_acq_ns / 1e6, r->pres_sub_ns / 1e6, r->pres_gpu_ns / 1e6,
            r->subs, r->replay_ns / 1e6, r->desc_ns / 1e6, r->pipe_ns / 1e6, r->qsub_ns / 1e6, r->pools_sync_ns / 1e6,
            r->draws, r->passes, r->dispatches, r->splits, r->ro_depth_passes, r->bar_full, r->bar_skip,
            r->ek_mode, r->ek_first_pass, r->ek_cur_pass, r->ek_chunk_passes, r->ek_max_splits,
            r->sync_wait_ns / 1e6, r->sync_max_ns / 1e6, r->sync_calls, r->sync_already, r->guest_sleep_ns / 1e6,
            r->pipes_new, r->gfx_pipe_ns / 1e6, r->comp_pipe_ns / 1e6,
            r->sh_zstd_ns / 1e6, r->sh_rw_ns / 1e6, r->sh_mod_ns / 1e6, r->sh_lock_ns / 1e6, r->prewarm_rem,
            r->tex_new_n, r->tex_new_ns / 1e6, r->tex_up_ns / 1e6, r->tex_up_bytes / 1048576.0,
            r->bc_n, r->bc_bytes / 1048576.0, r->bc_ns / 1e6, r->deswiz_ns / 1e6, r->hash_ns / 1e6, r->tex_prot_ns / 1e6,
            r->pool_add_n, r->pool_add_ns / 1e6, r->pool_del_n, r->pool_del_ns / 1e6,
            r->df_wait_ns / 1e6, r->df_pending, r->defrag_ns / 1e6, r->sweep_ns / 1e6,
            r->dirty_traps, r->dirty_fault_pgs, r->mprotect_n, r->mprotect_ns / 1e6,
            r->fs_read_ns / 1e6, r->fs_read_bytes / 1048576.0,
            r->cpu_f0_mhz, r->cpu_f1_mhz, r->cpu_f2_mhz, r->replay_cpu, r->replay_nivcsw, r->rss_mb,
            r->thermal_status, r->thermal_headroom_pct, r->gpu_freq_mhz, r->gpu_util_pct,
            r->worker_runs, r->worker_ns / 1e6, r->adpf_scan_ns / 1e6, r->adpf_boosts);
    }
    fflush(fp);
}

static void *writer_main(void *arg) {
    (void)arg;
    pthread_setname_np(pthread_self(), "dm-vk-rec");
    setpriority(PRIO_PROCESS, 0, 10);

    const char *env_root = getenv("DM_ROOT");
    char root[512];
    snprintf(root, sizeof root, "%s", env_root && *env_root ? env_root : ".");
    char tsv_path[1024];
    snprintf(tsv_path, sizeof tsv_path, "%s/perf_recorder.tsv", root);

    FILE *fp = fopen(tsv_path, "w");
    if (fp) {
        fprintf(fp,
            "incident\trole\tcategory\tframe\tt_s\twall_ms\tacq_ms\tpace_ms\tdisp_iv_ms\tdisp_margin_ms\trefresh_ms\tresyncs\tlate\t"
            "gpu_busy_ms\tgpu_span_ms\tgpu_bubble_ms\tgpu_part0_ms\tsub_to_gpu_end_ms\tgpu_start_delay_ms\tgpu_parts\tpres_acq_ms\tpres_sub_ms\tpres_gpu_ms\t"
            "subs\treplay_ms\tdesc_ms\tpipe_ms\tqsub_ms\tpools_sync_ms\tdraws\tpasses\tdispatches\tsplits\tro_depth\tbar_full\tbar_skip\t"
            "ek_mode\tek_first\tek_cur\tek_chunk\tek_maxsp\t"
            "sync_wait_ms\tsync_max_ms\tsync_calls\tsync_alr\tsleep_ms\t"
            "pipes_new\tgfx_pipe_ms\tcomp_pipe_ms\tsh_zstd_ms\tsh_rw_ms\tsh_mod_ms\tsh_lock_ms\tprewarm_rem\t"
            "tex_new_n\ttex_new_ms\ttex_up_ms\ttex_up_mb\tbc_n\tbc_mb\tbc_ms\tdeswiz_ms\thash_ms\ttex_prot_ms\t"
            "pool_add_n\tpool_add_ms\tpool_del_n\tpool_del_ms\tdf_wait_ms\tdf_pending\tdefrag_ms\tsweep_ms\ttraps\tfault_pgs\tmp_n\tmp_ms\tfs_read_ms\tfs_read_mb\t"
            "cpu_f0_mhz\tcpu_f1_mhz\tcpu_f2_mhz\treplay_cpu\treplay_nivcsw\trss_mb\tthermal\theadroom_pct\tgpu_mhz\tgpu_util\t"
            "worker_runs\tworker_ms\tadpf_scan_ms\tadpf_boosts\n");
        fflush(fp);
        VKLOG("[rec] rolling performance recorder active -> %s (ring=%d, pre=%d, post=%d)",
              tsv_path, VK_REC_RING, VK_REC_PRE, VK_REC_POST);
    }

    vk_rec_incident_t *local = malloc(sizeof *local);
    for (;;) {
        int have = 0, do_sum = 0;
        pthread_mutex_lock(&g_q_mu);
        while (g_q_head == g_q_tail && !g_sum_dirty && !atomic_load_explicit(&g_rec_stop, memory_order_relaxed)) {
            struct timespec dl;
            clock_gettime(CLOCK_REALTIME, &dl);
            dl.tv_sec += 2;
            pthread_cond_timedwait(&g_q_cv, &g_q_mu, &dl);
        }
        if (g_q_head != g_q_tail && local) {
            *local = g_q_buf[g_q_head % REC_Q_CAP];
            g_q_head++;
            have = 1;
        }
        if (g_sum_dirty) { g_sum_dirty = 0; do_sum = 1; }
        int stop = atomic_load_explicit(&g_rec_stop, memory_order_relaxed);
        pthread_mutex_unlock(&g_q_mu);

        if (have && fp) {
            writer_write_incident(fp, local);
            writer_record_worst(local);
            do_sum = 1;
        }
        if (do_sum) writer_flush_summary(root);
        if (stop && !have) break;
    }
    free(local);
    if (fp) fclose(fp);
    return NULL;
}

// ---------------- Frame-Side Ring Buffer (Protected by Short Microsecond Mutex) ----------------
static pthread_mutex_t g_rec_mu = PTHREAD_MUTEX_INITIALIZER;
static vk_rec_ring_t g_ring;
static uint64_t g_rec_boot_ns;
static uint64_t g_rec_prev_tick;
static uint64_t g_rec_prev_disp;
static uint64_t g_rec_prev_lp_n[DM_LP_COUNT], g_rec_prev_lp_b[DM_LP_COUNT], g_rec_prev_lp_ns[DM_LP_COUNT];
static uint64_t g_rec_prev_traps, g_rec_prev_faults, g_rec_prev_mp_c, g_rec_prev_mp_ns;
static uint64_t g_rec_prev_w_runs, g_rec_prev_w_ns, g_rec_prev_boosts;
static uint64_t g_rec_prev_disp_n, g_rec_prev_ro_d, g_rec_prev_bar_f, g_rec_prev_bar_s;
static uint64_t g_rec_prev_resync, g_rec_prev_late;
static _Atomic int g_rec_first_ek;
static int g_rec_inited;
static vk_rec_incident_t g_tmp_inc;

static void enqueue_incident_locked(const vk_rec_incident_t *inc) {
    pthread_mutex_lock(&g_q_mu);
    if (g_q_tail - g_q_head < REC_Q_CAP && g_q_buf) {
        g_q_buf[g_q_tail % REC_Q_CAP] = *inc;
        g_q_tail++;
    } else {
        g_q_dropped++;
    }
    g_sum_total = g_ring.total_frames;
    g_sum_dropped = g_ring.dropped_frames;
    g_sum_gt25 = g_ring.drop_gt25ms;
    g_sum_gt35 = g_ring.drop_gt35ms;
    memcpy(g_sum_cats, g_ring.cat_counts, sizeof g_sum_cats);
    g_sum_dirty = 1;
    pthread_cond_signal(&g_q_cv);
    pthread_mutex_unlock(&g_q_mu);
}

void vk_rec_init(void) {
    const char *e = getenv("DM_VK_RECORDER");
    if (!e || !*e || atoi(e) == 0) return;
    pthread_mutex_lock(&g_rec_mu);
    if (!g_rec_inited) {
        g_rec_inited = 1;
        vk_rec_ring_init(&g_ring);
        g_rec_boot_ns = vk_prof_now_ns();
        for (int i = 0; i < 3; i++) atomic_store_explicit(&g_sys.cpu_mhz[i], -1, memory_order_relaxed);
        atomic_store_explicit(&g_sys.gpu_mhz, -1, memory_order_relaxed);
        atomic_store_explicit(&g_sys.gpu_util, -1, memory_order_relaxed);
        atomic_store_explicit(&g_sys.thermal_status, -1, memory_order_relaxed);
        atomic_store_explicit(&g_sys.thermal_headroom_pct, -1, memory_order_relaxed);
        g_q_buf = calloc(REC_Q_CAP, sizeof *g_q_buf);
        if (g_q_buf) {
            pthread_t ts, tw;
            if (!pthread_create(&ts, NULL, sys_sampler_main, NULL)) pthread_detach(ts);
            if (!pthread_create(&tw, NULL, writer_main, NULL)) pthread_detach(tw);
            atomic_store_explicit(&g_vk_rec_on, 1, memory_order_release);
        }
    }
    pthread_mutex_unlock(&g_rec_mu);
}

void vk_rec_note_early_kick(int first_pass) {
    if (!vk_rec_enabled()) return;
    int expected = 0;
    atomic_compare_exchange_strong_explicit(&g_rec_first_ek, &expected, first_pass,
                                            memory_order_relaxed, memory_order_relaxed);
}

void vk_rec_frame_tick(uint64_t frame, uint64_t now_ns) {
    if (!vk_rec_enabled()) return;
    // Periodically refresh GPU-to-CPU calibrated clock alignment (~5 us every 300 frames).
    if (frame > 0 && frame % 300 == 0) vk_prof_calibrate(0);

    uint64_t lp_n[DM_LP_COUNT], lp_b[DM_LP_COUNT], lp_ns[DM_LP_COUNT];
    dm_load_prof_snapshot(lp_n, lp_b, lp_ns);

    uint64_t traps = nvn_dirty_traps(), flt = 0, prep = 0, mpc = 0, mpp = 0, mpns = 0;
    nvn_dirty_stats(&flt, &prep);
    nvn_dirty_mp_stats(&mpc, &mpp, &mpns);

    uint64_t w_runs = 0, w_ns = 0; uint32_t w_act = 0;
    vk_workers_stats(&w_runs, &w_ns, &w_act);
    uint64_t boosts = dm_perf_boost_count();

    uint64_t disp_n = 0, ro_d = 0, bar_f = 0, bar_s = 0; uint32_t pw_rem = 0;
    vk_rec_exec_counters(&disp_n, &ro_d, &bar_f, &bar_s, &pw_rem);
    uint64_t resync = 0, late = 0;
    vk_present_timing_counters(&resync, &late);
    int ek_mode = 0, ek_cur = 0, ek_chunk = 0, ek_max = 0;
    vk_early_kick_snapshot(&ek_mode, &ek_cur, &ek_chunk, &ek_max);

    pthread_mutex_lock(&g_rec_mu);
    uint64_t wall = g_rec_prev_tick && now_ns > g_rec_prev_tick ? now_ns - g_rec_prev_tick : 0;
    g_rec_prev_tick = now_ns;

    vk_rec_frame_t *r = vk_rec_slot(&g_ring, frame);
    r->t_rel_ns = now_ns > g_rec_boot_ns ? now_ns - g_rec_boot_ns : 0;
    r->wall_ns = wall;
    r->ek_mode = ek_mode;
    r->ek_first_pass = atomic_exchange_explicit(&g_rec_first_ek, 0, memory_order_relaxed);
    r->ek_cur_pass = ek_cur;
    r->ek_chunk_passes = ek_chunk;
    r->ek_max_splits = ek_max;
    r->prewarm_rem = pw_rem;
    r->df_pending = vk_df_pending_count();

    // Latest async system snapshot (zero syscalls).
    r->cpu_f0_mhz = atomic_load_explicit(&g_sys.cpu_mhz[0], memory_order_relaxed);
    r->cpu_f1_mhz = atomic_load_explicit(&g_sys.cpu_mhz[1], memory_order_relaxed);
    r->cpu_f2_mhz = atomic_load_explicit(&g_sys.cpu_mhz[2], memory_order_relaxed);
    r->gpu_freq_mhz = atomic_load_explicit(&g_sys.gpu_mhz, memory_order_relaxed);
    r->gpu_util_pct = atomic_load_explicit(&g_sys.gpu_util, memory_order_relaxed);
    r->rss_mb = atomic_load_explicit(&g_sys.rss_mb, memory_order_relaxed);
    r->thermal_status = atomic_load_explicit(&g_sys.thermal_status, memory_order_relaxed);
    r->thermal_headroom_pct = atomic_load_explicit(&g_sys.thermal_headroom_pct, memory_order_relaxed);

    if (frame > 0) {
        r->gfx_pipe_ns = lp_ns[DM_LP_GFX_PIPE] - g_rec_prev_lp_ns[DM_LP_GFX_PIPE];
        r->comp_pipe_ns = lp_ns[DM_LP_COMP_PIPE] - g_rec_prev_lp_ns[DM_LP_COMP_PIPE];
        r->sh_zstd_ns = lp_ns[DM_LP_SH_ZSTD] - g_rec_prev_lp_ns[DM_LP_SH_ZSTD];
        r->sh_rw_ns = lp_ns[DM_LP_SH_REWRITE] - g_rec_prev_lp_ns[DM_LP_SH_REWRITE];
        r->sh_mod_ns = lp_ns[DM_LP_SH_MOD] - g_rec_prev_lp_ns[DM_LP_SH_MOD];
        r->sh_lock_ns = lp_ns[DM_LP_SH_LOCK_WAIT] - g_rec_prev_lp_ns[DM_LP_SH_LOCK_WAIT];
        r->tex_new_n = (uint32_t)(lp_n[DM_LP_TEX_NEW] - g_rec_prev_lp_n[DM_LP_TEX_NEW]);
        r->tex_new_ns = lp_ns[DM_LP_TEX_NEW] - g_rec_prev_lp_ns[DM_LP_TEX_NEW];
        r->bc_n = (uint32_t)(lp_n[DM_LP_BC_DECODE] - g_rec_prev_lp_n[DM_LP_BC_DECODE]);
        r->bc_bytes = lp_b[DM_LP_BC_DECODE] - g_rec_prev_lp_b[DM_LP_BC_DECODE];
        r->bc_ns = lp_ns[DM_LP_BC_DECODE] - g_rec_prev_lp_ns[DM_LP_BC_DECODE];
        r->deswiz_ns = lp_ns[DM_LP_TEX_DESWIZ] - g_rec_prev_lp_ns[DM_LP_TEX_DESWIZ];
        r->hash_ns = lp_ns[DM_LP_PKG_HASH] - g_rec_prev_lp_ns[DM_LP_PKG_HASH];
        r->tex_prot_ns = lp_ns[DM_LP_TEX_PROTECT] - g_rec_prev_lp_ns[DM_LP_TEX_PROTECT];
        r->pool_add_n = (uint32_t)(lp_n[DM_LP_POOL_ADD] - g_rec_prev_lp_n[DM_LP_POOL_ADD]);
        r->pool_add_ns = lp_ns[DM_LP_POOL_ADD] - g_rec_prev_lp_ns[DM_LP_POOL_ADD];
        r->pool_del_n = (uint32_t)(lp_n[DM_LP_POOL_DEL] - g_rec_prev_lp_n[DM_LP_POOL_DEL]);
        r->pool_del_ns = lp_ns[DM_LP_POOL_DEL] - g_rec_prev_lp_ns[DM_LP_POOL_DEL];
        r->df_wait_ns = lp_ns[DM_LP_POOL_DF_WAIT] - g_rec_prev_lp_ns[DM_LP_POOL_DF_WAIT];
        r->defrag_ns = lp_ns[DM_LP_DEFRAG] - g_rec_prev_lp_ns[DM_LP_DEFRAG];
        r->sweep_ns = lp_ns[DM_LP_SWEEP] - g_rec_prev_lp_ns[DM_LP_SWEEP];
        r->adpf_scan_ns = lp_ns[DM_LP_ADPF_SCAN] - g_rec_prev_lp_ns[DM_LP_ADPF_SCAN];
        r->guest_sleep_ns = lp_ns[DM_LP_GUEST_SLEEP] - g_rec_prev_lp_ns[DM_LP_GUEST_SLEEP];
        r->fs_read_ns = (lp_ns[DM_LP_FS_READ] - g_rec_prev_lp_ns[DM_LP_FS_READ]) +
                        (lp_ns[DM_LP_FS_OPEN] - g_rec_prev_lp_ns[DM_LP_FS_OPEN]);
        r->fs_read_bytes = lp_b[DM_LP_FS_READ] - g_rec_prev_lp_b[DM_LP_FS_READ];
        r->dirty_traps = (uint32_t)(traps - g_rec_prev_traps);
        r->dirty_fault_pgs = (uint32_t)(flt - g_rec_prev_faults);
        r->mprotect_n = (uint32_t)(mpc - g_rec_prev_mp_c);
        r->mprotect_ns = mpns - g_rec_prev_mp_ns;
        r->worker_runs = (uint32_t)(w_runs - g_rec_prev_w_runs);
        r->worker_ns = w_ns - g_rec_prev_w_ns;
        r->adpf_boosts = (uint32_t)(boosts - g_rec_prev_boosts);
        r->dispatches = (uint32_t)(disp_n - g_rec_prev_disp_n);
        r->ro_depth_passes = (uint32_t)(ro_d - g_rec_prev_ro_d);
        r->bar_full = (uint32_t)(bar_f - g_rec_prev_bar_f);
        r->bar_skip = (uint32_t)(bar_s - g_rec_prev_bar_s);
        r->disp_resyncs = (uint32_t)(resync - g_rec_prev_resync);
        r->disp_late = (uint32_t)(late - g_rec_prev_late);
    }
    memcpy(g_rec_prev_lp_n, lp_n, sizeof lp_n);
    memcpy(g_rec_prev_lp_b, lp_b, sizeof lp_b);
    memcpy(g_rec_prev_lp_ns, lp_ns, sizeof lp_ns);
    g_rec_prev_traps = traps; g_rec_prev_faults = flt;
    g_rec_prev_mp_c = mpc; g_rec_prev_mp_ns = mpns;
    g_rec_prev_w_runs = w_runs; g_rec_prev_w_ns = w_ns; g_rec_prev_boosts = boosts;
    g_rec_prev_disp_n = disp_n; g_rec_prev_ro_d = ro_d; g_rec_prev_bar_f = bar_f; g_rec_prev_bar_s = bar_s;
    g_rec_prev_resync = resync; g_rec_prev_late = late;

    // Finalize frame (frame - VK_REC_DRAIN_LAG), whose GPU + display timing have completed.
    int emit = 0;
    if (frame >= VK_REC_DRAIN_LAG) {
        uint64_t fin = frame - VK_REC_DRAIN_LAG;
        vk_rec_frame_t *fr = &g_ring.ring[fin & (VK_REC_RING - 1)];
        if (fr->valid && fr->frame == fin) {
            if (fr->sub_t1_ns && fr->gpu_t1_ns) fr->sub_to_gpu_end_ns = (int64_t)fr->gpu_t1_ns - (int64_t)fr->sub_t1_ns;
            if (fr->sub_t0_ns && fr->gpu_t0_ns) fr->gpu_start_delay_ns = (int64_t)fr->gpu_t0_ns - (int64_t)fr->sub_t0_ns;
        }
        emit = vk_rec_on_finalize(&g_ring, fin, &g_tmp_inc);
    }

    int periodic_sum = (frame > 0 && frame % 300 == 0);
    if (emit) {
        enqueue_incident_locked(&g_tmp_inc);
    } else if (periodic_sum) {
        pthread_mutex_lock(&g_q_mu);
        g_sum_total = g_ring.total_frames;
        g_sum_dropped = g_ring.dropped_frames;
        g_sum_gt25 = g_ring.drop_gt25ms;
        g_sum_gt35 = g_ring.drop_gt35ms;
        memcpy(g_sum_cats, g_ring.cat_counts, sizeof g_sum_cats);
        g_sum_dirty = 1;
        pthread_cond_signal(&g_q_cv);
        pthread_mutex_unlock(&g_q_mu);
    }
    pthread_mutex_unlock(&g_rec_mu);
}

void vk_rec_on_acquire(uint64_t frame, uint64_t acq_ns, uint64_t pace_ns) {
    if (!vk_rec_enabled()) return;
    pthread_mutex_lock(&g_rec_mu);
    vk_rec_frame_t *r = vk_rec_slot(&g_ring, frame);
    r->acq_ns += acq_ns;
    r->pace_ns += pace_ns;
    pthread_mutex_unlock(&g_rec_mu);
}

void vk_rec_on_syncwait(uint64_t frame, uint64_t dt_ns, int already) {
    if (!vk_rec_enabled()) return;
    pthread_mutex_lock(&g_rec_mu);
    vk_rec_frame_t *r = vk_rec_slot(&g_ring, frame);
    if (already) r->sync_already++;
    else {
        r->sync_calls++;
        r->sync_wait_ns += dt_ns;
        if (dt_ns > r->sync_max_ns) r->sync_max_ns = dt_ns;
    }
    pthread_mutex_unlock(&g_rec_mu);
}

void vk_rec_on_pools_sync(uint64_t frame, uint64_t ns) {
    if (!vk_rec_enabled()) return;
    pthread_mutex_lock(&g_rec_mu);
    vk_rec_frame_t *r = vk_rec_slot(&g_ring, frame);
    r->pools_sync_ns += ns;
    pthread_mutex_unlock(&g_rec_mu);
}

void vk_rec_on_submit_cpu(uint64_t frame, uint64_t t0, uint64_t t1, uint64_t replay_ns, uint64_t desc_ns,
                          uint64_t pipe_ns, uint64_t qsub_ns, uint32_t splits, uint32_t draws, uint32_t passes,
                          uint32_t pipes_built, uint64_t tex_up_ns, uint64_t tex_up_bytes) {
    if (!vk_rec_enabled()) return;
    int cpu = sched_getcpu();
    uint32_t nivcsw_d = 0;
#ifdef RUSAGE_THREAD
    static __thread long tls_prev_nivcsw = -1;
    struct rusage ru;
    if (getrusage(RUSAGE_THREAD, &ru) == 0) {
        if (tls_prev_nivcsw >= 0 && ru.ru_nivcsw >= tls_prev_nivcsw)
            nivcsw_d = (uint32_t)(ru.ru_nivcsw - tls_prev_nivcsw);
        tls_prev_nivcsw = ru.ru_nivcsw;
    }
#endif
    pthread_mutex_lock(&g_rec_mu);
    vk_rec_frame_t *r = vk_rec_slot(&g_ring, frame);
    r->subs++;
    if (!r->sub_t0_ns || t0 < r->sub_t0_ns) r->sub_t0_ns = t0;
    if (t1 > r->sub_t1_ns) r->sub_t1_ns = t1;
    r->replay_ns += replay_ns;
    r->desc_ns += desc_ns;
    r->pipe_ns += pipe_ns;
    r->qsub_ns += qsub_ns;
    r->splits += splits;
    r->draws += draws;
    r->passes += passes;
    r->pipes_new += pipes_built;
    r->tex_up_ns += tex_up_ns;
    r->tex_up_bytes += tex_up_bytes;
    r->replay_cpu = cpu;
    r->replay_nivcsw += nivcsw_d;
    pthread_mutex_unlock(&g_rec_mu);
}

void vk_rec_on_gpu_complete(uint64_t frame, int nparts, uint64_t busy_ns, uint64_t span_ns, uint64_t bubble_ns,
                            uint64_t part0_ns, uint64_t mono_t0, uint64_t mono_t1) {
    if (!vk_rec_enabled()) return;
    pthread_mutex_lock(&g_rec_mu);
    vk_rec_frame_t *r = vk_rec_slot(&g_ring, frame);
    r->gpu_parts += (uint32_t)nparts;
    r->gpu_busy_ns += busy_ns;
    r->gpu_span_ns += span_ns;
    r->gpu_bubble_ns += bubble_ns;
    if (part0_ns > r->gpu_part0_ns) r->gpu_part0_ns = part0_ns;
    if (mono_t0 && (!r->gpu_t0_ns || mono_t0 < r->gpu_t0_ns)) r->gpu_t0_ns = mono_t0;
    if (mono_t1 > r->gpu_t1_ns) r->gpu_t1_ns = mono_t1;
    pthread_mutex_unlock(&g_rec_mu);
}

void vk_rec_on_present_win(uint64_t frame, uint64_t acq_ns, uint64_t sub_ns) {
    if (!vk_rec_enabled()) return;
    pthread_mutex_lock(&g_rec_mu);
    vk_rec_frame_t *r = vk_rec_slot(&g_ring, frame);
    r->pres_acq_ns += acq_ns;
    r->pres_sub_ns += sub_ns;
    pthread_mutex_unlock(&g_rec_mu);
}

void vk_rec_on_present_gpu(uint64_t frame, uint64_t pres_gpu_ns) {
    if (!vk_rec_enabled()) return;
    pthread_mutex_lock(&g_rec_mu);
    vk_rec_frame_t *r = vk_rec_slot(&g_ring, frame);
    r->pres_gpu_ns += pres_gpu_ns;
    pthread_mutex_unlock(&g_rec_mu);
}

void vk_rec_on_display_timing(uint64_t frame, uint64_t actual_ns, int64_t margin_ns, uint64_t refresh_ns) {
    if (!vk_rec_enabled() || !actual_ns) return;
    pthread_mutex_lock(&g_rec_mu);
    vk_rec_frame_t *r = vk_rec_slot(&g_ring, frame);
    r->disp_actual_ns = actual_ns;
    r->disp_margin_ns = margin_ns;
    r->refresh_ns = refresh_ns;
    if (g_rec_prev_disp && actual_ns > g_rec_prev_disp) r->disp_iv_ns = actual_ns - g_rec_prev_disp;
    g_rec_prev_disp = actual_ns;
    pthread_mutex_unlock(&g_rec_mu);
}

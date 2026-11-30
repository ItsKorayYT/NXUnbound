// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 nx2android-mali contributors
// Android port, Vulkan backend: low-overhead optional profiling and diagnostic instrumentation.
// Switches (all default off, registered in nxnative/dm/settings.tsv):
//   DM_VK_ATRACE=1        : emit Android ATrace sections with frame IDs for Perfetto correlation
//   DM_VK_DEBUG_MARKERS=1 : emit VK_EXT_debug_utils command buffer labels on render passes
//   DM_VK_TIMELINE=N[@S]  : capture N frames (optionally starting at frame S) of correlated
//                           CPU / GPU (calibrated timestamps, per-CB-part busy vs bubble) /
//                           display (VK_GOOGLE_display_timing) timeline to $DM_ROOT/vk_timeline.tsv
//   DM_VK_PIPE_STATS=1    : enable VK_KHR_pipeline_executable_properties and log ARM Mali compiler
//                           statistics per pipeline to $DM_ROOT/vk_pipe_stats.tsv
//   DM_VK_BENCH_NOSWAP=1  : diagnostic presentation-independent throughput mode (skips swapchain)
//   DM_LOAD_PROF=1        : profile the complete loading pipeline to $DM_ROOT/load_prof.tsv
//   DM_VK_DROP_LOG=1      : log per-frame attribution for dropped/slow frames to $DM_ROOT/vk_drops.tsv
#pragma once
#include <stdint.h>
#include "gfx_vk.h"

void vk_prof_init(void);
void vk_prof_calibrate(int force);
uint64_t vk_prof_gpu_to_mono_ns(uint64_t gpu_tick);
int vk_prof_has_calibration(void);

// Fast atomic check: returns 1 only while a timeline capture window, drop logger, or rolling recorder is active.
extern _Atomic int g_vk_tl_active;
extern _Atomic int g_vk_drop_log_on;
extern _Atomic int g_vk_rec_on;
static inline int vk_prof_timeline_active(void) {
    return atomic_load_explicit(&g_vk_tl_active, memory_order_relaxed) != 0 ||
           atomic_load_explicit(&g_vk_drop_log_on, memory_order_relaxed) != 0 ||
           atomic_load_explicit(&g_vk_rec_on, memory_order_relaxed) != 0;
}

// Fast check for ATrace & debug markers (zero overhead when off).
extern int g_vk_atrace_on;
extern int g_vk_dbg_markers_on;
extern int g_vk_pipe_stats_on;
extern int g_vk_bench_noswap_on;

// Loading-pipeline profiler buckets (DM_LOAD_PROF=1 / DM_VK_DROP_LOG=1).
enum {
    DM_LP_FS_OPEN = 0,
    DM_LP_FS_READ,
    DM_LP_FS_PREP,
    DM_LP_FS_EFAULT,
    DM_LP_POOL_ADD,
    DM_LP_POOL_DEL,
    DM_LP_POOL_AHB_ALLOC,
    DM_LP_POOL_AHB_FD,
    DM_LP_POOL_ZC_COPY,
    DM_LP_POOL_VK_IMPORT,
    DM_LP_POOL_COPY_BACK,
    DM_LP_POOL_DF_WAIT,
    DM_LP_PCACHE_LOAD,
    DM_LP_SH_ZSTD,
    DM_LP_SH_REWRITE,
    DM_LP_SH_MOD,
    DM_LP_SH_LOCK_WAIT,
    DM_LP_GFX_PIPE,
    DM_LP_COMP_PIPE,
    DM_LP_TEX_NEW,
    DM_LP_TEX_CLEAR,
    DM_LP_TEX_DESWIZ,
    DM_LP_BC_DECODE,
    DM_LP_PKG_HASH,
    DM_LP_TEX_PROTECT,
    DM_LP_DEFRAG,
    DM_LP_SWEEP,
    DM_LP_ADPF_SCAN,
    DM_LP_SYNC_WAIT,
    DM_LP_GUEST_SLEEP,
    DM_LP_COUNT
};
int dm_load_prof_enabled(void);
void dm_load_prof_add(int kind, uint64_t count, uint64_t bytes, uint64_t ns);
void dm_load_prof_milestone(const char *tag, uint64_t extra_n, uint64_t ns);
void vk_prof_note_early_kick(int pass_idx);
uint64_t vk_prof_now_ns(void);

void vk_prof_atrace_begin(const char *name);
void vk_prof_atrace_beginf(const char *fmt, ...);
void vk_prof_atrace_end(void);

void vk_prof_cmd_label_begin(VkCommandBuffer cb, const char *fmt, ...);
void vk_prof_cmd_label_end(VkCommandBuffer cb);

// Called once per frame at present boundary to arm/drain/flush DM_VK_TIMELINE.
void vk_prof_frame_tick(uint64_t frame);

// Timeline recording hooks (no-op unless vk_prof_timeline_active()).
void vk_prof_tl_pools_sync(uint64_t frame, uint64_t ns, uint64_t bytes, uint64_t mprot_calls);
void vk_prof_tl_submit_cpu(uint64_t frame, uint64_t t0, uint64_t t1, uint64_t replay_ns, uint64_t desc_ns,
                           uint64_t pipe_ns, uint64_t qsub_ns, uint32_t splits, uint32_t draws, uint32_t passes,
                           uint32_t pipes_built, uint64_t tex_up_ns, uint64_t tex_up_bytes, uint64_t fence,
                           uint64_t faults_now);
void vk_prof_tl_gpu_complete(uint64_t frame, uint64_t fence, int nparts, const uint64_t *part_t0,
                             const uint64_t *part_t1, uint64_t wake_ns, uint64_t done_ns);
void vk_prof_tl_present_win(uint64_t frame, uint32_t pid, uint64_t acq_t0, uint64_t acq_t1,
                            uint64_t sub_t0, uint64_t sub_t1);
void vk_prof_tl_present_gpu(uint64_t frame, uint64_t gpu_t0, uint64_t gpu_t1);
void vk_prof_tl_display_timing(uint64_t frame, uint64_t desired_ns, uint64_t actual_ns,
                               uint64_t earliest_ns, uint64_t margin_ns, uint64_t refresh_ns);

// Pipeline executable statistics dump (DM_VK_PIPE_STATS=1).
void vk_prof_pipe_stats_gfx(VkPipeline pipe, uint64_t vs, uint64_t fs, uint64_t gs,
                            uint32_t ncol, uint32_t cfmt0, uint32_t dfmt);
void vk_prof_pipe_stats_comp(VkPipeline pipe, uint64_t cs);

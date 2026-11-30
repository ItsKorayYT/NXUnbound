// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 nx2android-mali contributors
// Pure-C rolling frame-drop flight recorder ring buffer, window coalescing, and root-cause classifier.
// Shared directly between the Android Vulkan runtime (vk_perf_recorder.c) and unit tests.
#pragma once
#include <stdint.h>
#include <string.h>

enum {
    VK_REC_RING = 256,       // rolling in-memory history (~4.2 s at 60 fps)
    VK_REC_PRE = 12,         // frames retained BEFORE a missed deadline
    VK_REC_POST = 6,         // frames retained AFTER a missed deadline
    VK_REC_MAX_BURST = 96,   // max frames in one coalesced incident capture
    VK_REC_MERGE_GAP = 4,    // merge back-to-back drops within 4 frames of post window
    VK_REC_DRAIN_LAG = 12,   // finalize frame F once F + 12 arrives (display_timing + GPU complete)
};

enum {
    VK_RC_OK = 0,
    VK_RC_SHADER_PIPE,       // new pipeline build or shader zstd/rewrite/module compile stall
    VK_RC_TEX_BC,            // CPU BC decode or texture upload/deswizzle/create stall
    VK_RC_POOL_MEM,          // memory pool alloc/import/copy or teardown/copy_back stall
    VK_RC_DEFRAG_SWEEP,      // dirty-page defrag or texture sweep stall
    VK_RC_FS_IO,             // guest filesystem open/read/write-prepare stall
    VK_RC_PRESENT_STALL,     // swapchain acquire, present submit, or present GPU spike
    VK_RC_GPU_BUSY,          // GPU execution time itself >= 15.5 ms
    VK_RC_GPU_BUBBLE,        // inter-part GPU idle bubble >= 3.0 ms pushing span over budget
    VK_RC_GPU_CSF_TAIL,      // Mali CSF submit-to-GPU launch/tail latency pushed completion late
    VK_RC_CPU_PREEMPT,       // replay thread involuntarily preempted or CPU freq dropped
    VK_RC_CPU_REPLAY,        // pure CPU replay / descriptor / draw recording spike
    VK_RC_THERMAL,           // device thermal status >= MODERATE (throttling)
    VK_RC_PACE_RESYNC,       // display timing resync / pacing slip without work overrun
    VK_RC_GUEST_SYNC,        // long guest fence wait / game cadence stall
    VK_RC_OTHER,
    VK_RC_COUNT
};

static inline const char *vk_rec_cat_name(int cat) {
    switch (cat) {
    case VK_RC_OK:           return "OK";
    case VK_RC_SHADER_PIPE:  return "SHADER_PIPE";
    case VK_RC_TEX_BC:       return "TEX_BC";
    case VK_RC_POOL_MEM:     return "POOL_MEM";
    case VK_RC_DEFRAG_SWEEP: return "DEFRAG_SWEEP";
    case VK_RC_FS_IO:        return "FS_IO";
    case VK_RC_PRESENT_STALL:return "PRESENT_STALL";
    case VK_RC_GPU_BUSY:     return "GPU_BUSY";
    case VK_RC_GPU_BUBBLE:   return "GPU_BUBBLE";
    case VK_RC_GPU_CSF_TAIL: return "GPU_CSF_TAIL";
    case VK_RC_CPU_PREEMPT:  return "CPU_PREEMPT";
    case VK_RC_CPU_REPLAY:   return "CPU_REPLAY";
    case VK_RC_THERMAL:      return "THERMAL";
    case VK_RC_PACE_RESYNC:  return "PACE_RESYNC";
    case VK_RC_GUEST_SYNC:   return "GUEST_SYNC";
    default:                 return "OTHER";
    }
}

typedef struct {
    uint64_t frame;
    int valid;
    int is_drop;
    int category;

    // Wall clock, acquire & display timing (ns)
    uint64_t t_rel_ns;
    uint64_t wall_ns;
    uint64_t acq_ns;
    uint64_t pace_ns;
    uint64_t disp_actual_ns;
    uint64_t disp_iv_ns;
    int64_t  disp_margin_ns;
    uint64_t refresh_ns;
    uint32_t disp_resyncs;
    uint32_t disp_late;

    // GPU execution & present timing (ns)
    uint64_t gpu_busy_ns;
    uint64_t gpu_span_ns;
    uint64_t gpu_bubble_ns;
    uint64_t gpu_part0_ns;
    uint64_t sub_t0_ns;
    uint64_t sub_t1_ns;
    uint64_t gpu_t0_ns;
    uint64_t gpu_t1_ns;
    int64_t  sub_to_gpu_end_ns;   // gpu_t1 - sub_t1 (calibrated wall tail after CPU submit)
    int64_t  gpu_start_delay_ns;  // gpu_t0 - sub_t0 (calibrated launch delay)
    uint32_t gpu_parts;
    uint64_t pres_acq_ns;
    uint64_t pres_sub_ns;
    uint64_t pres_gpu_ns;

    // Command replay & rendering workload
    uint32_t subs;
    uint64_t replay_ns;
    uint64_t desc_ns;
    uint64_t pipe_ns;
    uint64_t qsub_ns;
    uint64_t pools_sync_ns;
    uint32_t draws;
    uint32_t passes;
    uint32_t dispatches;
    uint32_t splits;
    uint32_t ro_depth_passes;
    uint32_t bar_full;
    uint32_t bar_skip;

    // Adaptive early-kick controller state
    int32_t  ek_mode;
    int32_t  ek_first_pass;
    int32_t  ek_cur_pass;
    int32_t  ek_chunk_passes;
    int32_t  ek_max_splits;

    // Guest fence waits & sleep
    uint64_t sync_wait_ns;
    uint64_t sync_max_ns;
    uint32_t sync_calls;
    uint32_t sync_already;
    uint64_t guest_sleep_ns;

    // Shader & pipeline compilation deltas
    uint32_t pipes_new;
    uint64_t gfx_pipe_ns;
    uint64_t comp_pipe_ns;
    uint64_t sh_zstd_ns;
    uint64_t sh_rw_ns;
    uint64_t sh_mod_ns;
    uint64_t sh_lock_ns;
    uint32_t prewarm_rem;

    // Texture decoding & upload deltas
    uint32_t tex_new_n;
    uint64_t tex_new_ns;
    uint64_t tex_up_ns;
    uint64_t tex_up_bytes;
    uint32_t bc_n;
    uint64_t bc_bytes;
    uint64_t bc_ns;
    uint64_t deswiz_ns;
    uint64_t hash_ns;
    uint64_t tex_prot_ns;

    // Memory pool, dirty-page, and FS deltas
    uint32_t pool_add_n;
    uint64_t pool_add_ns;
    uint32_t pool_del_n;
    uint64_t pool_del_ns;
    uint64_t df_wait_ns;
    uint32_t df_pending;
    uint64_t defrag_ns;
    uint64_t sweep_ns;
    uint32_t dirty_traps;
    uint32_t dirty_fault_pgs;
    uint32_t mprotect_n;
    uint64_t mprotect_ns;
    uint64_t fs_read_ns;
    uint64_t fs_read_bytes;

    // CPU scheduling, frequencies, thermal & background worker snapshot
    int32_t  cpu_f0_mhz;
    int32_t  cpu_f1_mhz;
    int32_t  cpu_f2_mhz;
    int32_t  replay_cpu;
    uint32_t replay_nivcsw;
    uint32_t rss_mb;
    int32_t  thermal_status;
    int32_t  thermal_headroom_pct;
    int32_t  gpu_freq_mhz;
    int32_t  gpu_util_pct;
    uint32_t worker_runs;
    uint64_t worker_ns;
    uint64_t adpf_scan_ns;
    uint32_t adpf_boosts;
} vk_rec_frame_t;

typedef struct {
    vk_rec_frame_t ring[VK_REC_RING];
    uint64_t oldest_frame;
    uint64_t newest_finalized;

    // Active incident window state
    int win_open;
    uint32_t next_incident_id;
    uint32_t cur_incident_id;
    uint64_t win_start;
    uint64_t win_end;
    uint64_t win_trigger;
    uint32_t win_drops;
    uint64_t win_max_disp_ns;

    // Running session totals
    uint64_t total_frames;
    uint64_t dropped_frames;
    uint64_t drop_gt25ms;
    uint64_t drop_gt35ms;
    uint64_t cat_counts[VK_RC_COUNT];
} vk_rec_ring_t;

typedef struct {
    uint32_t incident_id;
    uint64_t trigger_frame;
    uint32_t drop_count;
    uint64_t max_disp_ns;
    int primary_cat;
    uint32_t count;
    vk_rec_frame_t frames[VK_REC_MAX_BURST];
} vk_rec_incident_t;

static inline int vk_rec_is_drop(const vk_rec_frame_t *f) {
    if (!f || !f->valid) return 0;
    // Miss threshold: > 20.0 ms on-screen interval (e.g. 24.96+ ms on 120 Hz / 60 fps target),
    // > 21.0 ms CPU frame wall cadence, or GPU busy itself exceeding 16.2 ms.
    return f->disp_iv_ns > 20000000ull ||
           f->wall_ns > 21000000ull ||
           f->gpu_busy_ns > 16200000ull;
}

static inline int vk_rec_classify(const vk_rec_frame_t *f) {
    if (!vk_rec_is_drop(f)) return VK_RC_OK;
    if (f->pipes_new > 0 || f->gfx_pipe_ns + f->comp_pipe_ns + f->sh_zstd_ns + f->sh_rw_ns + f->sh_mod_ns >= 3000000ull)
        return VK_RC_SHADER_PIPE;
    if (f->bc_ns + f->tex_up_ns + f->tex_new_ns + f->deswiz_ns >= 4000000ull)
        return VK_RC_TEX_BC;
    if (f->pool_add_ns + f->pool_del_ns + f->df_wait_ns >= 4000000ull)
        return VK_RC_POOL_MEM;
    if (f->defrag_ns + f->sweep_ns >= 3000000ull)
        return VK_RC_DEFRAG_SWEEP;
    if (f->fs_read_ns >= 8000000ull)
        return VK_RC_FS_IO;
    if (f->pres_gpu_ns >= 3500000ull || f->pres_acq_ns + f->pres_sub_ns >= 4000000ull)
        return VK_RC_PRESENT_STALL;
    if (f->thermal_status >= 2)
        return VK_RC_THERMAL;
    if (f->gpu_busy_ns >= 15500000ull)
        return VK_RC_GPU_BUSY;
    if (f->gpu_bubble_ns >= 3000000ull && f->gpu_span_ns >= 15000000ull)
        return VK_RC_GPU_BUBBLE;
    if (f->sub_to_gpu_end_ns >= 14500000ll && f->gpu_busy_ns > 0 &&
        (uint64_t)f->sub_to_gpu_end_ns > f->gpu_busy_ns + 2500000ull)
        return VK_RC_GPU_CSF_TAIL;
    if (f->replay_nivcsw >= 4 && f->replay_ns >= 4500000ull)
        return VK_RC_CPU_PREEMPT;
    if (f->replay_ns >= 6000000ull)
        return VK_RC_CPU_REPLAY;
    if (f->disp_resyncs > 0 || f->disp_late > 0)
        return VK_RC_PACE_RESYNC;
    if (f->sync_wait_ns >= 13500000ull)
        return VK_RC_GUEST_SYNC;
    return VK_RC_OTHER;
}

static inline void vk_rec_ring_init(vk_rec_ring_t *r) {
    memset(r, 0, sizeof *r);
    r->next_incident_id = 1;
}

static inline vk_rec_frame_t *vk_rec_slot(vk_rec_ring_t *r, uint64_t frame) {
    vk_rec_frame_t *s = &r->ring[frame & (VK_REC_RING - 1)];
    if (!s->valid || s->frame != frame) {
        memset(s, 0, sizeof *s);
        s->frame = frame;
        s->valid = 1;
        s->cpu_f0_mhz = s->cpu_f1_mhz = s->cpu_f2_mhz = -1;
        s->replay_cpu = -1;
        s->thermal_status = -1;
        s->thermal_headroom_pct = -1;
        s->gpu_freq_mhz = -1;
        s->gpu_util_pct = -1;
    }
    return s;
}

static inline void vk_rec_extract_incident(const vk_rec_ring_t *r, vk_rec_incident_t *out) {
    memset(out, 0, sizeof *out);
    out->incident_id = r->cur_incident_id;
    out->trigger_frame = r->win_trigger;
    out->drop_count = r->win_drops;
    out->max_disp_ns = r->win_max_disp_ns;
    int primary = VK_RC_OTHER;
    uint64_t worst_score = 0;
    for (uint64_t f = r->win_start; f <= r->win_end && out->count < VK_REC_MAX_BURST; f++) {
        const vk_rec_frame_t *s = &r->ring[f & (VK_REC_RING - 1)];
        if (!s->valid || s->frame != f) continue;
        out->frames[out->count++] = *s;
        if (s->is_drop) {
            uint64_t sc = s->disp_iv_ns > s->wall_ns ? s->disp_iv_ns : s->wall_ns;
            if (sc >= worst_score) {
                worst_score = sc;
                primary = s->category;
            }
        }
    }
    out->primary_cat = primary;
}

// Finalize a frame once its GPU + display timing data have drained.
// Returns 1 and fills *out when a complete pre/drop/post incident window is ready to flush.
static inline int vk_rec_on_finalize(vk_rec_ring_t *r, uint64_t frame, vk_rec_incident_t *out) {
    vk_rec_frame_t *f = &r->ring[frame & (VK_REC_RING - 1)];
    if (!f->valid || f->frame != frame) return 0;

    if (r->total_frames == 0) r->oldest_frame = frame;
    if (frame > r->oldest_frame + VK_REC_RING - 1) r->oldest_frame = frame - (VK_REC_RING - 1);
    r->newest_finalized = frame;
    r->total_frames++;

    f->is_drop = vk_rec_is_drop(f);
    f->category = vk_rec_classify(f);
    r->cat_counts[f->category]++;

    if (f->is_drop && frame >= 10) {
        r->dropped_frames++;
        if (f->disp_iv_ns > 25000000ull || f->wall_ns > 25000000ull) r->drop_gt25ms++;
        if (f->disp_iv_ns > 35000000ull || f->wall_ns > 35000000ull) r->drop_gt35ms++;

        if (!r->win_open) {
            r->win_open = 1;
            r->cur_incident_id = r->next_incident_id++;
            r->win_start = frame > VK_REC_PRE ? frame - VK_REC_PRE : 0;
            if (r->win_start < r->oldest_frame) r->win_start = r->oldest_frame;
            r->win_end = frame + VK_REC_POST;
            r->win_trigger = frame;
            r->win_drops = 1;
            r->win_max_disp_ns = f->disp_iv_ns;
        } else if (frame <= r->win_end + VK_REC_MERGE_GAP) {
            uint64_t max_end = r->win_start + VK_REC_MAX_BURST - 1;
            uint64_t want_end = frame + VK_REC_POST;
            r->win_end = want_end < max_end ? want_end : max_end;
            r->win_drops++;
            if (f->disp_iv_ns > r->win_max_disp_ns) r->win_max_disp_ns = f->disp_iv_ns;
        }
    }

    if (r->win_open && frame >= r->win_end) {
        if (out) vk_rec_extract_incident(r, out);
        r->win_open = 0;
        return 1;
    }
    return 0;
}

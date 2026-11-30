// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 nx2android-mali contributors
// General-purpose adaptive pipelined early GPU submission controller (DM_VK_EARLY_KICK=auto|0|N).
// Pure C header so both the Vulkan replay backend and host unit tests share the exact logic.
#pragma once
#include <stdatomic.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

enum {
    VK_EK_OFF = 0,
    VK_EK_FIXED = 1,
    VK_EK_AUTO = 2,
};

typedef struct {
    int mode;               // VK_EK_OFF, VK_EK_FIXED, VK_EK_AUTO
    int fixed_pass;         // explicit N when mode == VK_EK_FIXED
    int kicked;             // number of early kicks performed in this submission
    int kicked_pass;        // pass index of the most recent kick in this submission (0 if none)
    int first_kicked_pass;  // pass index of the first kick in this submission (0 if none)
    uint64_t sub_t0_ns;     // start timestamp of current submission
    uint64_t sub_draws0;    // g_vkst.draws at submission start

    // Rolling main-submission statistics (updated on submissions with >= 4 passes and >= 16 draws).
    int have_ema;
    uint32_t ema_passes;    // Q8 fixed-point (passes << 8)
    uint32_t ema_draws;     // Q8 fixed-point (draws << 8)
    uint64_t ema_replay_ns; // nanoseconds
    uint64_t ema_busy_ns;   // GPU busy EMA from completion feedback (0 until first feedback)

    // Closed-loop adaptive state (replay thread owns writes; completion thread posts feedback atomically).
    int cur_pass;           // adaptive first-kick pass threshold (4..6)
    int chunk_passes;       // adaptive pass interval for subsequent pipelined kicks (8..12)
    int max_splits;         // adaptive split cap per submission (1 for GPU-light, 3 for GPU-heavy)
    int bad_streak;         // consecutive frames where Part 0 was very light (<1.2 ms) and bubbled (>2.2 ms)
    int good_streak;        // consecutive frames where Part 0 was ample (>3.5 ms) with low bubble (<0.8 ms)

    // Lock-free single-slot GPU feedback channel (completion thread -> replay thread).
    _Atomic uint64_t fb_seq;
    _Atomic uint64_t fb_part0_ns;
    _Atomic uint64_t fb_bubble_ns;
    _Atomic uint64_t fb_busy_ns;
    uint64_t fb_seen;
} vk_early_kick_t;

static inline void vk_ek_parse(vk_early_kick_t *ek, const char *env, int is_mali) {
    int want_mode = is_mali ? VK_EK_AUTO : VK_EK_OFF;
    int want_fixed = 0;
    if (env && *env) {
        if (!strcmp(env, "auto") || !strcmp(env, "AUTO") || !strcmp(env, "-1")) {
            want_mode = VK_EK_AUTO;
        } else {
            int v = atoi(env);
            if (v <= 0) {
                want_mode = VK_EK_OFF;
            } else {
                want_mode = VK_EK_FIXED;
                want_fixed = v;
            }
        }
    }
    if (ek->mode != want_mode || ek->fixed_pass != want_fixed) {
        ek->mode = want_mode;
        ek->fixed_pass = want_fixed;
        ek->cur_pass = 5;
        ek->chunk_passes = 8;
        ek->max_splits = 3;
        ek->bad_streak = 0;
        ek->good_streak = 0;
        ek->ema_busy_ns = 0;
    }
}

static inline void vk_ek_consume_feedback(vk_early_kick_t *ek) {
    uint64_t seq = atomic_load_explicit(&ek->fb_seq, memory_order_acquire);
    if (seq == ek->fb_seen) return;
    ek->fb_seen = seq;
    uint64_t part0_ns = atomic_load_explicit(&ek->fb_part0_ns, memory_order_relaxed);
    uint64_t bubble_ns = atomic_load_explicit(&ek->fb_bubble_ns, memory_order_relaxed);
    uint64_t busy_ns = atomic_load_explicit(&ek->fb_busy_ns, memory_order_relaxed);
    if (ek->mode != VK_EK_AUTO) return;

    if (busy_ns > 0) {
        uint64_t clamped = busy_ns > 40000000ull ? 40000000ull : busy_ns;
        ek->ema_busy_ns = ek->ema_busy_ns ? ((ek->ema_busy_ns * 7ull + clamped) >> 3) : clamped;
        // GPU-light scenes (< 4 ms busy) need at most 1 early kick; heavy scenes (> 6 ms) benefit from
        // pipelined 3-split submission so Mali CSF overlaps early passes with CPU replay and keeps tail compact.
        if (ek->ema_busy_ns < 4000000ull) {
            ek->max_splits = 1;
        } else if (ek->ema_busy_ns > 6000000ull) {
            ek->max_splits = 3;
        }
    }

    // Keep first kick early (4..6 passes) so GPU starts promptly under CPU replay; if Part 0 is light and
    // bubbling, nudge cur_pass up to 6 and WIDEN chunk_passes (never shrink below 8, which increases bubbles).
    if (part0_ns < 1200000ull && bubble_ns > 2200000ull) {
        ek->good_streak = 0;
        if (++ek->bad_streak >= 4) {
            ek->bad_streak = 0;
            if (ek->cur_pass < 6) ek->cur_pass++;
            if (ek->chunk_passes < 12) ek->chunk_passes++;
        }
    } else if (part0_ns > 3500000ull && bubble_ns < 800000ull) {
        ek->bad_streak = 0;
        if (++ek->good_streak >= 12) {
            ek->good_streak = 0;
            if (ek->cur_pass > 4) ek->cur_pass--;
            if (ek->chunk_passes > 8) ek->chunk_passes--;
        }
    } else if (bubble_ns < 1500000ull) {
        ek->bad_streak = 0;
    }
}

static inline void vk_ek_post_feedback(vk_early_kick_t *ek, uint64_t part0_ns, uint64_t bubble_ns, uint64_t busy_ns) {
    atomic_store_explicit(&ek->fb_part0_ns, part0_ns, memory_order_relaxed);
    atomic_store_explicit(&ek->fb_bubble_ns, bubble_ns, memory_order_relaxed);
    atomic_store_explicit(&ek->fb_busy_ns, busy_ns, memory_order_relaxed);
    atomic_fetch_add_explicit(&ek->fb_seq, 1, memory_order_release);
}

static inline void vk_ek_begin_sub(vk_early_kick_t *ek, uint64_t now_ns, uint64_t total_draws_now) {
    vk_ek_consume_feedback(ek);
    ek->kicked = 0;
    ek->kicked_pass = 0;
    ek->first_kicked_pass = 0;
    ek->sub_t0_ns = now_ns;
    ek->sub_draws0 = total_draws_now;
    if (ek->cur_pass < 4) ek->cur_pass = 5;
    if (ek->chunk_passes < 8) ek->chunk_passes = 8;
    if (ek->max_splits < 1) ek->max_splits = 3;
}

static inline int vk_ek_should_split(vk_early_kick_t *ek, int sub_pass, int cb_draws, uint64_t now_ns, int cb_draws_limit) {
    (void)now_ns;
    if (cb_draws_limit != 0 || ek->mode == VK_EK_OFF) return 0;
    if (ek->mode == VK_EK_FIXED) {
        return !ek->kicked && ek->fixed_pass > 0 && sub_pass >= ek->fixed_pass;
    }
    // VK_EK_AUTO: general-purpose adaptive pipelined chunking.
    if (!ek->have_ema) {
        return !ek->kicked && sub_pass >= 5 && cb_draws >= 48;
    }
    uint32_t avg_p = ek->ema_passes >> 8;
    uint32_t avg_d = ek->ema_draws >> 8;
    // Skip splitting on light/UI/loading submissions.
    if (avg_p < 12 || avg_d < 80) return 0;
    if (ek->kicked >= ek->max_splits) return 0;
    // Keep at least 5 passes in the tail chunk so we never emit a tiny final submission.
    if (sub_pass + 5 > (int)avg_p) return 0;

    if (ek->kicked == 0) {
        int first_draws = (int)(avg_d / 5u);
        if (first_draws < 40) first_draws = 40;
        if (first_draws > 96) first_draws = 96;
        return sub_pass >= ek->cur_pass || (sub_pass >= 4 && cb_draws >= first_draws);
    }

    // Subsequent pipelined chunks only on substantial multi-pass 3D scenes (at least 6 passes per chunk).
    if (avg_p < 20 || avg_d < 160) return 0;
    int chunk_draws = (int)(avg_d / 4u);
    if (chunk_draws < 64) chunk_draws = 64;
    if (chunk_draws > 110) chunk_draws = 110;
    int dp = sub_pass - ek->kicked_pass;
    return dp >= ek->chunk_passes || (dp >= 6 && cb_draws >= chunk_draws);
}

static inline void vk_ek_note_kicked(vk_early_kick_t *ek, int sub_pass) {
    if (ek->kicked == 0) ek->first_kicked_pass = sub_pass;
    ek->kicked++;
    ek->kicked_pass = sub_pass;
}

static inline void vk_ek_end_sub(vk_early_kick_t *ek, uint32_t passes, uint32_t draws, uint64_t replay_ns) {
    // Ignore tiny secondary submissions (e.g., upload/clear helper CBs) so they never pollute frame EMAs.
    if (passes < 4 || draws < 16) return;
    // Clamp transient loading-frame spikes (BC decode / pipeline build) so they don't skew steady-state replay EMA.
    uint64_t clamped_rep = replay_ns > 15000000ull ? 15000000ull : replay_ns;
    uint32_t p_q8 = passes << 8;
    uint32_t d_q8 = draws << 8;
    if (!ek->have_ema) {
        ek->ema_passes = p_q8;
        ek->ema_draws = d_q8;
        ek->ema_replay_ns = clamped_rep;
        ek->have_ema = 1;
        return;
    }
    // Exponential moving average (alpha = 1/8).
    ek->ema_passes = (ek->ema_passes * 7u + p_q8) >> 3;
    ek->ema_draws = (ek->ema_draws * 7u + d_q8) >> 3;
    ek->ema_replay_ns = (ek->ema_replay_ns * 7ull + clamped_rep) >> 3;
}

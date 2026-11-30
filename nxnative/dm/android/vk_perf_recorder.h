// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 nx2android-mali contributors
// Low-overhead rolling performance flight recorder (DM_VK_RECORDER=1).
#pragma once
#include <stdatomic.h>
#include <stdint.h>

extern _Atomic int g_vk_rec_on;

static inline int vk_rec_enabled(void) {
    return atomic_load_explicit(&g_vk_rec_on, memory_order_relaxed) != 0;
}

void vk_rec_init(void);
void vk_rec_frame_tick(uint64_t frame, uint64_t now_ns);
void vk_rec_on_acquire(uint64_t frame, uint64_t acq_ns, uint64_t pace_ns);
void vk_rec_on_syncwait(uint64_t frame, uint64_t dt_ns, int already);
void vk_rec_on_pools_sync(uint64_t frame, uint64_t ns);
void vk_rec_on_submit_cpu(uint64_t frame, uint64_t t0, uint64_t t1, uint64_t replay_ns, uint64_t desc_ns,
                          uint64_t pipe_ns, uint64_t qsub_ns, uint32_t splits, uint32_t draws, uint32_t passes,
                          uint32_t pipes_built, uint64_t tex_up_ns, uint64_t tex_up_bytes);
void vk_rec_on_gpu_complete(uint64_t frame, int nparts, uint64_t busy_ns, uint64_t span_ns, uint64_t bubble_ns,
                            uint64_t part0_ns, uint64_t mono_t0, uint64_t mono_t1);
void vk_rec_on_present_win(uint64_t frame, uint64_t acq_ns, uint64_t sub_ns);
void vk_rec_on_present_gpu(uint64_t frame, uint64_t pres_gpu_ns);
void vk_rec_on_display_timing(uint64_t frame, uint64_t actual_ns, int64_t margin_ns, uint64_t refresh_ns);
void vk_rec_note_early_kick(int first_pass);

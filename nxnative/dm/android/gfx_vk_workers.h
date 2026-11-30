// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 nx2android-mali contributors
// Persistent work-stealing thread pool for parallel CPU loading work (BC texture decode, memory pool copy/copy-back).
#pragma once
#include <stdint.h>

typedef void (*vk_pfor_fn)(uint32_t lo, uint32_t hi, void *ctx);

// Execute fn(lo, hi, ctx) covering [0, count) in chunks of size grain across worker threads + the calling thread.
// Re-entrant callers or tiny ranges (count <= grain) execute inline on the calling thread with zero lock/wakeup cost.
void vk_parallel_for(uint32_t count, uint32_t grain, vk_pfor_fn fn, void *ctx);
int vk_workers_count(void);
void vk_workers_stats(uint64_t *runs_out, uint64_t *total_ns_out, uint32_t *active_out);

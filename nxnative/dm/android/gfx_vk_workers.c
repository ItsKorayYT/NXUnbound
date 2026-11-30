// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 nx2android-mali contributors
// Persistent work-stealing thread pool for parallel CPU loading work (BC texture decode, memory pool copy/copy-back).
#define _GNU_SOURCE
#include "gfx_vk_workers.h"
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdint.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

enum { VK_MAX_WORKERS = 4, VK_SPIN_NS = 120000 };   // 120 us spin-before-sleep keeps back-to-back loading bursts futex-free, 0% CPU when idle

static pthread_mutex_t g_w_mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t g_w_go = PTHREAD_COND_INITIALIZER;
static pthread_cond_t g_w_done = PTHREAD_COND_INITIALIZER;

static int g_w_inited;
static int g_w_n;
static _Atomic uint64_t g_w_gen;
static _Atomic int g_w_active;
static _Atomic int g_w_sleeping;

static vk_pfor_fn g_job_fn;
static void *g_job_ctx;
static uint32_t g_job_count, g_job_grain;
static _Atomic uint32_t g_job_next;
static _Atomic int g_job_busy;
static _Atomic uint64_t g_stat_runs;
static _Atomic uint64_t g_stat_ns;

static inline uint64_t worker_now_ns(void) {
#if defined(__aarch64__)
    static uint64_t q;
    if (!q) {
        uint64_t f;
        __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(f));
        q = f ? (1000000000ull << 32) / f : 1;
    }
    uint64_t c;
    __asm__ volatile("mrs %0, cntvct_el0" : "=r"(c));
    return (uint64_t)(((unsigned __int128)c * q) >> 32);
#else
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000ull + (uint64_t)t.tv_nsec;
#endif
}

static inline void cpu_relax(void) {
#if defined(__aarch64__)
    __asm__ volatile("yield" ::: "memory");
#elif defined(__x86_64__) || defined(__i386__)
    __asm__ volatile("pause" ::: "memory");
#endif
}

static void run_chunks(vk_pfor_fn fn, void *ctx, uint32_t count, uint32_t grain) {
    for (;;) {
        uint32_t lo = atomic_fetch_add_explicit(&g_job_next, grain, memory_order_relaxed);
        if (lo >= count) break;
        uint32_t hi = lo + grain;
        if (hi > count) hi = count;
        fn(lo, hi, ctx);
    }
}

static void *worker_main(void *arg) {
    (void)arg;
    pthread_setname_np(pthread_self(), "vk worker");
#if defined(__linux__)
    // Clear any single-core affinity inherited from the prime-pinned replay thread and avoid the prime core
    // (highest CPU index on heterogeneous ARM SoCs) so workers never fight the spinning caller on the same core.
    long nc = sysconf(_SC_NPROCESSORS_ONLN);
    if (nc >= 2) {
        cpu_set_t set;
        CPU_ZERO(&set);
        long lim = nc >= 6 ? nc - 1 : nc;
        if (lim > CPU_SETSIZE) lim = CPU_SETSIZE;
        for (long c = 0; c < lim; c++) CPU_SET((int)c, &set);
        sched_setaffinity(0, sizeof set, &set);
    }
#endif
    uint64_t seen = 0;
    for (;;) {
        // Brief bounded spin-wait catches back-to-back loading textures/pools in ~1 us without kernel futex wakeups.
        uint64_t gen = atomic_load_explicit(&g_w_gen, memory_order_acquire);
        if (gen == seen) {
            uint64_t deadline = worker_now_ns() + VK_SPIN_NS;
            do {
                for (int k = 0; k < 32; k++) cpu_relax();
                gen = atomic_load_explicit(&g_w_gen, memory_order_acquire);
                if (gen != seen) break;
            } while (worker_now_ns() < deadline);
        }
        if (gen == seen) {
            pthread_mutex_lock(&g_w_mu);
            atomic_fetch_add_explicit(&g_w_sleeping, 1, memory_order_seq_cst);
            while ((gen = atomic_load_explicit(&g_w_gen, memory_order_seq_cst)) == seen) {
                pthread_cond_wait(&g_w_go, &g_w_mu);
            }
            atomic_fetch_sub_explicit(&g_w_sleeping, 1, memory_order_seq_cst);
            pthread_mutex_unlock(&g_w_mu);
        }
        seen = gen;
        vk_pfor_fn fn = g_job_fn;
        void *ctx = g_job_ctx;
        uint32_t count = g_job_count, grain = g_job_grain;

        run_chunks(fn, ctx, count, grain);

        if (atomic_fetch_sub_explicit(&g_w_active, 1, memory_order_acq_rel) == 1) {
            pthread_mutex_lock(&g_w_mu);
            pthread_cond_signal(&g_w_done);
            pthread_mutex_unlock(&g_w_mu);
        }
    }
    return NULL;
}

static void workers_ensure(void) {
    if (__atomic_load_n(&g_w_inited, __ATOMIC_ACQUIRE)) return;
    pthread_mutex_lock(&g_w_mu);
    if (!g_w_inited) {
        long nc = sysconf(_SC_NPROCESSORS_ONLN);
        int nw = nc >= 8 ? 4 : nc >= 6 ? 4 : nc >= 4 ? 3 : nc >= 2 ? 1 : 0;
        if (nw > VK_MAX_WORKERS) nw = VK_MAX_WORKERS;
        int started = 0;
        for (int i = 0; i < nw; i++) {
            pthread_t t;
            pthread_attr_t a;
            pthread_attr_init(&a);
            pthread_attr_setdetachstate(&a, PTHREAD_CREATE_DETACHED);
            pthread_attr_setstacksize(&a, 512 << 10);
            if (!pthread_create(&t, &a, worker_main, NULL)) started++;
            pthread_attr_destroy(&a);
        }
        g_w_n = started;
        __atomic_store_n(&g_w_inited, 1, __ATOMIC_RELEASE);
    }
    pthread_mutex_unlock(&g_w_mu);
}

int vk_workers_count(void) {
    workers_ensure();
    return g_w_n;
}

void vk_workers_stats(uint64_t *runs_out, uint64_t *total_ns_out, uint32_t *active_out) {
    if (runs_out) *runs_out = atomic_load_explicit(&g_stat_runs, memory_order_relaxed);
    if (total_ns_out) *total_ns_out = atomic_load_explicit(&g_stat_ns, memory_order_relaxed);
    if (active_out) {
        int a = atomic_load_explicit(&g_w_active, memory_order_relaxed);
        *active_out = a > 0 ? (uint32_t)a : 0;
    }
}

void vk_parallel_for(uint32_t count, uint32_t grain, vk_pfor_fn fn, void *ctx) {
    if (!count || !fn) return;
    if (!grain) grain = 1;
    if (count <= grain) {
        fn(0, count, ctx);
        return;
    }
    workers_ensure();
    if (g_w_n <= 0) {
        fn(0, count, ctx);
        return;
    }
    // Re-entrant or concurrent caller falls back to inline execution so we never deadlock or contend on the barrier.
    int expected = 0;
    if (!atomic_compare_exchange_strong_explicit(&g_job_busy, &expected, 1, memory_order_acquire, memory_order_relaxed)) {
        fn(0, count, ctx);
        return;
    }

    uint64_t t0 = worker_now_ns();
    g_job_fn = fn;
    g_job_ctx = ctx;
    g_job_count = count;
    g_job_grain = grain;
    atomic_store_explicit(&g_job_next, 0, memory_order_relaxed);
    atomic_store_explicit(&g_w_active, g_w_n, memory_order_relaxed);
    atomic_fetch_add_explicit(&g_w_gen, 1, memory_order_seq_cst);

    if (atomic_load_explicit(&g_w_sleeping, memory_order_seq_cst) > 0) {
        pthread_mutex_lock(&g_w_mu);
        pthread_cond_broadcast(&g_w_go);
        pthread_mutex_unlock(&g_w_mu);
    }

    // Calling thread participates in dynamic work stealing too.
    run_chunks(fn, ctx, count, grain);

    // Brief spin for workers finishing their final chunk before falling back to cond_wait.
    if (atomic_load_explicit(&g_w_active, memory_order_acquire) > 0) {
        uint64_t deadline = worker_now_ns() + 80000ull;
        while (atomic_load_explicit(&g_w_active, memory_order_acquire) > 0 && worker_now_ns() < deadline) {
            cpu_relax();
        }
        if (atomic_load_explicit(&g_w_active, memory_order_acquire) > 0) {
            pthread_mutex_lock(&g_w_mu);
            while (atomic_load_explicit(&g_w_active, memory_order_acquire) > 0) {
                pthread_cond_wait(&g_w_done, &g_w_mu);
            }
            pthread_mutex_unlock(&g_w_mu);
        }
    }

    atomic_fetch_add_explicit(&g_stat_runs, 1, memory_order_relaxed);
    atomic_fetch_add_explicit(&g_stat_ns, worker_now_ns() - t0, memory_order_relaxed);
    atomic_store_explicit(&g_job_busy, 0, memory_order_release);
}

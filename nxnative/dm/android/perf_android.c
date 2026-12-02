// Android port: display rate and CPU performance hints for the presents (gfx_vk_present.c calls dm_perf_frame before each present).
// - Display rate: Android's FIFO swapchain follows the display, which on many devices runs at 90, 120 or 144 Hz; the NVN layer paces
//   presents to the game's period (hle_nvn.c acquire), and the window asks the display for a rate that period divides (dm_perf_window).
// - ADPF (APerformanceHint, Android 13): the presenting thread reports how long each frame's work took against the frame period, so the
//   CPU governor raises clocks before a frame runs late instead of after (the hint is ignored where the API is missing).
#include <android/native_window.h>
#include "dm_pacing.h"   // the frame-pacing policy
#include <dlfcn.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <dirent.h>
#include <sys/syscall.h>
#include <sys/resource.h>
#include <sched.h>
#include <errno.h>
#include <fcntl.h>
#include <sys/ioctl.h>
#include "dm.h"

typedef struct APerformanceHintManager APerformanceHintManager;
typedef struct APerformanceHintSession APerformanceHintSession;
typedef struct AWorkDuration AWorkDuration;
static struct {
    APerformanceHintManager *(*get)(void);
    APerformanceHintSession *(*create)(APerformanceHintManager *, const int32_t *, size_t, int64_t);
    int (*update)(APerformanceHintSession *, int64_t);
    int (*report)(APerformanceHintSession *, int64_t);
    int (*set_threads)(APerformanceHintSession *, const int32_t *, size_t);
    // Android 15: the frame's GPU time beside its CPU time (the GPU's clock follows it too)
    int (*report2)(APerformanceHintSession *, AWorkDuration *);
    AWorkDuration *(*wd_create)(void);
    void (*wd_start)(AWorkDuration *, int64_t); void (*wd_total)(AWorkDuration *, int64_t); void (*wd_cpu)(AWorkDuration *, int64_t); void (*wd_gpu)(AWorkDuration *, int64_t);
    // Android 16: a load that rises now, for the clocks to follow at once rather than over the next frames
    int (*increase)(APerformanceHintSession *, bool cpu, bool gpu, const char *name);
} H;
static APerformanceHintSession *g_hint; static int64_t g_hint_target; static int32_t g_hint_tids[12]; static int g_hint_n;
static pthread_mutex_t g_pin_mu = PTHREAD_MUTEX_INITIALIZER;
static int32_t g_pin_tids[4]; static int g_pin_n;
void dm_perf_pin_tid(int32_t tid) {
    if (tid <= 0) return;
    pthread_mutex_lock(&g_pin_mu);
    int dup = 0; for (int i = 0; i < g_pin_n; i++) if (g_pin_tids[i] == tid) dup = 1;
    if (!dup && g_pin_n < 4) g_pin_tids[g_pin_n++] = tid;
    pthread_mutex_unlock(&g_pin_mu);
}
static AWorkDuration *g_wd;   // made once, its fields set for each frame's report

static _Atomic uint64_t g_perf_boosts;
uint64_t dm_perf_boost_count(void) { return atomic_load_explicit(&g_perf_boosts, memory_order_relaxed); }

static int64_t perf_now(void) { struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return (int64_t)ts.tv_sec * 1000000000 + ts.tv_nsec; }

// DM_GPU_TURBO=1 (live, read every 60 presents): Adreno's GPU at its highest clock (thermal limits still apply) through the KGSL property libadrenotools'
// adrenotools_set_turbo sets: power control off on /dev/kgsl-3d0; 0 gives it back. A frame held at 30 fps lets the GPU governor lower the clock until the work
// fills the frame, so its GPU time says little about what 60 would need. Any Vulkan driver on KGSL (Qualcomm's, Turnip)
// DM_GPU_TURBO=auto: on while frames miss the display, off again when the GPU has little to do. Measured on a Galaxy Z Fold7 (Adreno 830, Super Mario Bros.
// Wonder, no ADPF, rate held at 60): the governor gave 222-443 MHz, enough for the world map (11-16 of 300 frames dropped) but not for a course (31-115 of 300,
// GPU 12-19 ms a frame); at the highest clock the course dropped 3-5 of 300. On: 4 or more of the last 64 frames late on screen. Off: at least the hold since
// it went on, no frame late, and the GPU's mean frame time under AUTO_OFF_NS at the highest clock (a third of the period: room at a clock 3.5x lower). Turning
// on again within 30 s of turning off doubles the hold (20 s to 5 min), so a scene at the edge does not swing
#define AUTO_OFF_NS 3500000ll
static int64_t g_gpu_mean;   // the GPU's frame time, a running mean over ~16 frames (dm_perf_frame_cost)
static int shown_late(void);
static int turbo_auto(int on) {
    static int64_t since, off_at, hold = 20000000000ll; int64_t now = perf_now(); int late = shown_late();
    if (!on) {
        if (late < 4) return 0;
        if (off_at && now - off_at < 30000000000ll) hold = hold * 2 > 300000000000ll ? 300000000000ll : hold * 2;
        since = now; LOG("[perf] DM_GPU_TURBO=auto: on (%d of 64 frames late, GPU %.1f ms; held at least %.0f s)", late, g_gpu_mean / 1e6, hold / 1e9); return 1;
    }
    if (now - since < hold || late > 0 || g_gpu_mean <= 0 || g_gpu_mean >= AUTO_OFF_NS) return 1;
    off_at = now; LOG("[perf] DM_GPU_TURBO=auto: off (GPU %.1f ms at the highest clock)", g_gpu_mean / 1e6); return 0;
}
// DM_GPU_TURBO=need: on while the game is held below its target (the frame step holds frames longer than its cap, or the adaptive rate stepped down) or
// frames miss the display; off again at the target once the GPU's mean frame time at the highest clock is under NEED_OFF_NS (70% of a 60 fps frame: room for
// the governor's own clocks), after the same hold as auto. auto waits for late frames, and a game the frame step holds at 30 shows almost none: Breath of
// the Wild on a Galaxy S25 Ultra sat at 30 for a whole run with the GPU at about 21 ms a frame for 3,300 draws (12-13 ms with the turbo), the governor
// lowering the clock until the work filled the longer frame. The turbo held all the time (DM_GPU_TURBO=1) costs heat where it is not needed: on an AYN
// Odin 3 (Adreno 830, fan) the same game took 7-11 ms of GPU a frame at 1080p with it, and the GPU's package ran hot beside the CPU.
// A turbo that must come back within 30 s of going off also lowers the limit by a fifth (down to NEED_OFF_MIN_NS), besides doubling the hold: the governor
// of the same S25 Ultra dropped the clock as soon as it was let go at 11.3 and 9.6 ms, and the frames went back to 30 within 1.3 s both times
#define NEED_OFF_NS 11700000ll
#define NEED_OFF_MIN_NS 6000000ll
static int frame_held(void);   // (below dm_perf_frame: the adaptive rate's state)
static int turbo_need(int on) {
    static int64_t since, off_at, hold = 10000000000ll, lim = NEED_OFF_NS; int64_t now = perf_now(); int late = shown_late(), held = frame_held();
    if (!on) {
        if (!held && late < 4) return 0;
        if (off_at && now - off_at < 30000000000ll) { hold = hold * 2 > 300000000000ll ? 300000000000ll : hold * 2; lim = lim * 4 / 5 < NEED_OFF_MIN_NS ? NEED_OFF_MIN_NS : lim * 4 / 5; }
        since = now; LOG("[perf] DM_GPU_TURBO=need: on (%s, GPU %.1f ms; held at least %.0f s, off under %.1f ms)", held ? "frames held below the target" : "frames late on screen", g_gpu_mean / 1e6, hold / 1e9, lim / 1e6);
        return 1;
    }
    if (now - since < hold || held || late > 0 || g_gpu_mean <= 0 || g_gpu_mean >= lim) return 1;
    off_at = now; LOG("[perf] DM_GPU_TURBO=need: off (at the target, GPU %.1f ms at the highest clock)", g_gpu_mean / 1e6); return 0;
}
// The KGSL property is device-wide and outlives the app, so the power control goes back to the governor when the app pauses or ends (front_android.c
// on_pause, on_destroy, host_thread when the game ends itself); the next presents set it again. A device without KGSL (Mali, Xclipse) or one that refuses the ioctl is tried once and then left alone.
static pthread_mutex_t g_turbo_mu = PTHREAD_MUTEX_INITIALIZER;
static int g_turbo_on, g_turbo_dead;   // what was last set; the property could not be set
static int turbo_set(int want) {
    struct { unsigned type; void *value; size_t size; } prop; uint32_t enable = !want;   // (kgsl.h kgsl_device_getproperty; KGSL_PROP_PWRCTRL 0xE: 0 = power control off)
    prop.type = 0xE; prop.value = &enable; prop.size = sizeof enable;
    int fd = open("/dev/kgsl-3d0", O_RDWR); int r = fd < 0 ? -1 : ioctl(fd, _IOW(0x09, 0x32, prop), &prop);   // IOCTL_KGSL_SETPROPERTY
    int err = errno;
    if (fd >= 0) close(fd);
    errno = err; return r;
}
static void gpu_turbo(void) {
    pthread_mutex_lock(&g_turbo_mu);
    if (g_turbo_dead) { pthread_mutex_unlock(&g_turbo_mu); return; }
    const char *e = getenv("DM_GPU_TURBO"); int tm = dm_pacing_turbo(), want = tm == 2 ? turbo_auto(g_turbo_on) : tm == 3 ? turbo_need(g_turbo_on) : tm;   // dm_pacing.c; e names it in the log
    if (want != g_turbo_on) {
        if (turbo_set(want)) {
            g_turbo_dead = 1;
            LOG("[RED] [perf] DM_GPU_TURBO=%s: the GPU's power control could not be set (%s); not tried again", e ? e : "0", strerror(errno));
        } else {
            g_turbo_on = want; LOG("[perf] DM_GPU_TURBO=%d: %s", want, want ? "the GPU at its highest clock (power control off)" : "the GPU's own clock control again");
        }
    }
    pthread_mutex_unlock(&g_turbo_mu);
}
void dm_perf_gpu_release(void) {
    pthread_mutex_lock(&g_turbo_mu);
    if (g_turbo_on && !turbo_set(0)) { g_turbo_on = 0; LOG("[perf] DM_GPU_TURBO: the GPU's own clock control again (the app paused or ended)"); }
    pthread_mutex_unlock(&g_turbo_mu);
}

static void hint_init(int64_t target) {
    static int tried; if (tried) return; tried = 1;
    gpu_turbo();
    if (getenv("DM_NO_ADPF")) return;
    void *lib = dlopen("libandroid.so", RTLD_NOW); if (!lib) return;
    H.get = dlsym(lib, "APerformanceHint_getManager"); H.create = dlsym(lib, "APerformanceHint_createSession");
    H.update = dlsym(lib, "APerformanceHint_updateTargetWorkDuration"); H.report = dlsym(lib, "APerformanceHint_reportActualWorkDuration");
    H.set_threads = dlsym(lib, "APerformanceHint_setThreads");   // Android 14
    H.report2 = dlsym(lib, "APerformanceHint_reportActualWorkDuration2");   // Android 15
    H.wd_create = dlsym(lib, "AWorkDuration_create");
    H.wd_start = dlsym(lib, "AWorkDuration_setWorkPeriodStartTimestampNanos"); H.wd_total = dlsym(lib, "AWorkDuration_setActualTotalDurationNanos");
    H.wd_cpu = dlsym(lib, "AWorkDuration_setActualCpuDurationNanos"); H.wd_gpu = dlsym(lib, "AWorkDuration_setActualGpuDurationNanos");
    if (!H.wd_create || !H.wd_start || !H.wd_total || !H.wd_cpu || !H.wd_gpu || !(H.report2 && (g_wd = H.wd_create()))) H.report2 = NULL;
    H.increase = dlsym(lib, "APerformanceHint_notifyWorkloadIncrease");   // Android 16
    if (!H.get || !H.create || !H.report) { LOG("[perf] no APerformanceHint on this Android: CPU hints off"); return; }
    APerformanceHintManager *m = H.get(); if (!m) return;
    g_hint_tids[0] = (int32_t)gettid(); g_hint_n = 1;
    APerformanceHintSession *hs = H.create(m, g_hint_tids, (size_t)g_hint_n, target);
    g_hint_target = target;
    __atomic_store_n(&g_hint, hs, __ATOMIC_RELEASE);
    LOG("[perf] ADPF session %s (target %.2f ms, thread %d; GPU time %s, load increases %s)", hs ? "open" : "refused", target / 1e6, g_hint_tids[0],
        H.report2 ? "reported" : "not reported", H.increase ? "signalled" : "not signalled");
}
// The other threads that do frame work: the presenting thread is the game's render thread, and its main thread (the simulation) and job workers set
// the pace as much. Every 300 frames the threads that used at least 15% of a core since the last look join the session (up to 5 besides the
// presenting one), the ones that went idle leave it. Without them NEO's main thread ran on mid cores at 1.9 of 3.5 GHz and its bursts made
// 45 to 80 ms frames. Needs APerformanceHint_setThreads (Android 14)
static uint64_t task_ticks(int tid) {
    char p[64], b[512]; snprintf(p, sizeof p, "/proc/self/task/%d/stat", tid);
    FILE *f = fopen(p, "r"); if (!f) return 0;
    size_t n = fread(b, 1, sizeof b - 1, f); fclose(f); b[n] = 0;
    char *c = strrchr(b, ')'); if (!c) return 0;
    unsigned long long ut = 0, st = 0; int field = 2;
    for (char *t = c + 1; *t && field < 15; t++) if (*t == ' ') { field++; if (field == 14) ut = strtoull(t + 1, NULL, 10); else if (field == 15) st = strtoull(t + 1, NULL, 10); }
    return ut + st;
}
static int task_is_bg_helper(int tid) {
    char p[64], nm[64]; snprintf(p, sizeof p, "/proc/self/task/%d/comm", tid);
    FILE *f = fopen(p, "r"); if (!f) return 0;
    size_t n = fread(nm, 1, sizeof nm - 1, f); fclose(f); nm[n] = 0;
    nm[strcspn(nm, "\r\n")] = 0;
    return !strcmp(nm, "vk prewarm") || !strcmp(nm, "vk compute warm") ||
           !strcmp(nm, "vk pipe record") || !strcmp(nm, "vk async pipe") ||
           !strcmp(nm, "vk shader warm") ||
           !strcmp(nm, "dm-vk-sys") || !strcmp(nm, "dm-vk-rec") ||
           !strcmp(nm, "dm-perf-scan");
}
static void hint_threads_scan(int32_t self) {
    static struct { int tid; uint64_t ticks; } prev[512]; static int np; static int64_t last;
    int64_t now = perf_now(); double secs = last ? (now - last) / 1e9 : 0; last = now;
    DIR *d = opendir("/proc/self/task"); if (!d) return;
    struct { int tid; uint64_t used; } cur[512]; int nc = 0; struct dirent *e;
    while ((e = readdir(d)) && nc < 512) { int tid = atoi(e->d_name); if (tid <= 0) continue; cur[nc].tid = tid; cur[nc].used = task_ticks(tid); nc++; }
    closedir(d);
    int32_t pick[12]; int npick = 0; pick[npick++] = self;
    pthread_mutex_lock(&g_pin_mu);
    for (int i = 0; i < g_pin_n && npick < 12; i++) {
        int32_t pt = g_pin_tids[i];
        int alive = 0; for (int j = 0; j < nc; j++) if (cur[j].tid == pt) { alive = 1; break; }
        int dup = 0; for (int j = 0; j < npick; j++) if (pick[j] == pt) dup = 1;
        if (alive && !dup) pick[npick++] = pt;
    }
    pthread_mutex_unlock(&g_pin_mu);
    if (secs > 0) {
        long hz = sysconf(_SC_CLK_TCK); double need = 0.12 * secs * (double)(hz > 0 ? hz : 100);
        int busy_cap = npick + 5; if (busy_cap > 12) busy_cap = 12;
        for (int k = 0; k < 5 && npick < busy_cap; k++) {   // the busiest first
            int best = -1; uint64_t bu = 0;
            for (int i = 0; i < nc; i++) {
                if (cur[i].tid == self) continue;
                int taken = 0; for (int j = 0; j < npick; j++) taken |= pick[j] == cur[i].tid; if (taken) continue;
                uint64_t was = 0; for (int j = 0; j < np; j++) if (prev[j].tid == cur[i].tid) { was = prev[j].ticks; break; }
                uint64_t u = cur[i].used > was ? cur[i].used - was : 0;
                if (was && u >= need && u > bu && !task_is_bg_helper(cur[i].tid)) { bu = u; best = i; }
            }
            if (best < 0) break;
            pick[npick++] = cur[best].tid;
        }
        // Keep previously active threads for 6 consecutive idle scans before dropping them so PowerHAL
        // does not reset GPU/DVFSRC PID history on transient dips in worker thread activity.
        static struct { int32_t tid; int miss; } grace[12];
        static int ngrace;
        for (int i = 0; i < g_hint_n && npick < 12; i++) {
            int32_t old_t = g_hint_tids[i];
            int in_pick = 0; for (int j = 0; j < npick; j++) if (pick[j] == old_t) { in_pick = 1; break; }
            if (in_pick) continue;
            int alive = 0; for (int j = 0; j < nc; j++) if (cur[j].tid == old_t) { alive = 1; break; }
            if (!alive || task_is_bg_helper(old_t)) continue;
            int gi = -1; for (int j = 0; j < ngrace; j++) if (grace[j].tid == old_t) { gi = j; break; }
            if (gi < 0 && ngrace < 12) { gi = ngrace++; grace[gi].tid = old_t; grace[gi].miss = 0; }
            if (gi >= 0 && ++grace[gi].miss <= 6) pick[npick++] = old_t;
        }
        int nw = 0;
        for (int j = 0; j < ngrace; j++) {
            int in_pick = 0; for (int k = 0; k < npick; k++) if (pick[k] == grace[j].tid) { in_pick = 1; break; }
            int is_busy = 0;
            for (int i = 0; i < nc; i++) if (cur[i].tid == grace[j].tid) {
                uint64_t was = 0; for (int p = 0; p < np; p++) if (prev[p].tid == cur[i].tid) { was = prev[p].ticks; break; }
                if (was && cur[i].used > was && (double)(cur[i].used - was) >= need) is_busy = 1;
                break;
            }
            if (in_pick && !is_busy) grace[nw++] = grace[j];
        }
        ngrace = nw;
    }
    np = 0; for (int i = 0; i < nc; i++) { prev[np].tid = cur[i].tid; prev[np].ticks = cur[i].used; np++; }
    if (!g_hint || !H.set_threads) return;
    int same = npick == g_hint_n; for (int i = 0; same && i < npick; i++) { int in = 0; for (int j = 0; j < g_hint_n; j++) in |= g_hint_tids[j] == pick[i]; same = in; }
    if (same) return;
    if (H.set_threads(g_hint, pick, (size_t)npick)) { LOG("[perf] ADPF: the session refused threads"); return; }
    memcpy(g_hint_tids, pick, sizeof(int32_t) * (size_t)npick); g_hint_n = npick;
    char l[220]; size_t o = 0; for (int i = 0; i < npick; i++) o += snprintf(l + o, sizeof l - o, " %d", pick[i]);
    LOG("[perf] ADPF session threads:%s", l);
}

// DM_PIN_REPLAY (start-up): the replay thread (DM_NVN_ASYNC, hle_nvn.c replay_main) kept to the fastest cores. prime: the cores of the highest maximum clock
// (a Snapdragon 8+ Gen 1's Cortex-X2), big: every core above the lowest maximum clock. Left to the scheduler, Unicorn Overlord's battle map replay took
// 13 to 20 ms a frame from run to run with the same ~3,500 draws.
// The replay thread calls this at its start and again before each present. A Galaxy S25 Ultra (Snapdragon 8 Elite, prime cores 6 and 7) refused it at the
// start of 3 of about 30 runs of Breath of the Wild, and those runs stayed slower; all eight cores were online and allowed to the app when read during a run,
// so the refusal seems to come while the app is still being moved into its foreground core group (a guess, not seen directly). So a refusal is tried again,
// every 120 presents for up to 60 tries, and the log says which try held
// The cores of the highest maximum clock (which 1), every core above the lowest maximum clock (2), or every core (0) for the calling thread: 0, or -1 with
// errno from sched_setaffinity, or -2 when the cores' clocks are unknown or all alike. l: the cores, for logs; *hi: the highest maximum clock in MHz
static int pin_set(int which, char *l, size_t ln, long *hi) {
    long n = sysconf(_SC_NPROCESSORS_CONF); if (n > 32) n = 32;
    long mhz[32] = {0}, top = 0, lo = 0;
    for (long c = 0; c < n; c++) { char p[96]; snprintf(p, sizeof p, "/sys/devices/system/cpu/cpu%ld/cpufreq/cpuinfo_max_freq", c); FILE *f = fopen(p, "r");
        if (f) { if (fscanf(f, "%ld", &mhz[c]) != 1) mhz[c] = 0; fclose(f); } mhz[c] /= 1000; if (mhz[c] > top) top = mhz[c]; if (mhz[c] && (!lo || mhz[c] < lo)) lo = mhz[c]; }
    *hi = top; l[0] = 0;
    if (which && (!top || top == lo)) return -2;
    // which == 3: big cores excluding prime cores (avoids preempting a prime-pinned replay thread on 3-tier SoCs);
    // falls back to which == 2 when no distinct middle-big tier exists.
    int eff = which;
    if (eff == 3) {
        int has_mid_big = 0; long mid_hi = 0;
        for (long c = 0; c < n; c++) if (mhz[c] > lo && mhz[c] < top) { has_mid_big = 1; if (mhz[c] > mid_hi) mid_hi = mhz[c]; }
        if (has_mid_big) *hi = mid_hi; else eff = 2;
    }
    cpu_set_t set; CPU_ZERO(&set); size_t o = 0;
    for (long c = 0; c < n; c++) {
        int pick = !eff || (eff == 1 ? mhz[c] == top : eff == 3 ? (mhz[c] > lo && mhz[c] < top) : mhz[c] > lo);
        if (pick) { CPU_SET(c, &set); if (o < ln) o += (size_t)snprintf(l + o, ln - o, " %ld", c); }
    }
    return sched_setaffinity(0, sizeof set, &set) ? -1 : 0;
}
// DM_PIN_REPLAY=need: the replay thread starts on every core and goes to the prime cores only while its mean time a frame (dm_perf_frame_cost) is over
// PIN_ON_NS, and back to every core once it has stayed under PIN_OFF_NS for 20 s. Pinned for good (prime), a fast device pays for cores it does not need: an
// AYN Odin 3 (Snapdragon 8 Elite) replayed Breath of the Wild's 4,000-5,000 draws in 4-6 ms a frame on them, and its two prime cores ran at 90 C with the
// fan at 70% while the GPU idled. A Galaxy S25 Ultra took 9-12 ms for the same draws and needs them. Looked at every 60 presents (the replay thread)
#define PIN_ON_NS 9000000ll
#define PIN_OFF_NS 6000000ll
static int64_t g_replay_mean;   // the replay's time a frame, a running mean over ~16 frames (dm_perf_frame_cost; read here on the replay thread)
static void replay_need(void) {
    static unsigned calls; static int pinned, dead; static int64_t changed;
    if (dead || ++calls % 60) return;
    int64_t r = __atomic_load_n(&g_replay_mean, __ATOMIC_RELAXED), now = perf_now(); char l[160]; long hi;
    if (r <= 0) return;
    if (!pinned && r > PIN_ON_NS) {
        int e = pin_set(1, l, sizeof l, &hi);
        if (e == -2) { dead = 1; LOG("[perf] DM_PIN_REPLAY=need: the cores' clocks are unknown or all alike, not pinned"); return; }
        if (e) { static int said; if (!said++) LOG("[perf] DM_PIN_REPLAY=need: sched_setaffinity refused CPUs%s (%s): tried again every 60 presents", l, strerror(errno)); return; }
        pinned = 1; changed = now; LOG("[perf] DM_PIN_REPLAY=need: replay %.1f ms a frame, the replay thread on CPUs%s (prime, up to %ld MHz)", r / 1e6, l, hi);
    } else if (pinned && r < PIN_OFF_NS && now - changed > 20000000000ll) {
        if (pin_set(0, l, sizeof l, &hi)) return;
        pinned = 0; changed = now; LOG("[perf] DM_PIN_REPLAY=need: replay %.1f ms a frame, the replay thread on every core again", r / 1e6);
    }
}
static int g_mali_perf;
static void replay_thread_pin(int default_mode) {
    static _Thread_local int state, tries, calls, need = -1;   // state: 0 not asked yet, 1 settled (pinned, not wanted or given up), 2 refused so far
    if (need < 0) { const char *e = getenv("DM_PIN_REPLAY"); need = e && !strcmp(e, "need"); }
    if (need) { replay_need(); return; }
    if (state == 1 || (state == 2 && ++calls % 120)) return;
    const char *e = getenv("DM_PIN_REPLAY");
    if (e && (!*e || !strcmp(e, "0"))) { state = 1; return; }
    if (!e && !default_mode) { state = 1; return; }
    int prime = e ? !strcmp(e, "prime") : (default_mode == 1); char l[160]; long hi;
    int r = pin_set(prime ? 1 : 2, l, sizeof l, &hi);
    if (r == -2) { LOG("[perf] DM_PIN_REPLAY: the cores' clocks are unknown or all alike, not pinned"); state = 1; return; }
    if (r) {
        int err = errno; tries++;
        if (state == 0) { char on[64] = "?"; FILE *f = fopen("/sys/devices/system/cpu/online", "r"); if (f) { if (fgets(on, sizeof on, f)) on[strcspn(on, "\n")] = 0; fclose(f); }
            LOG("[perf] DM_PIN_REPLAY: sched_setaffinity refused CPUs%s (%s; cores online %s): tried again every 120 presents", l, strerror(err), on); }
        state = 2;
        if (tries == 60) { LOG("[perf] DM_PIN_REPLAY: refused %d times (%s), the replay thread is left to the scheduler", tries, strerror(err)); state = 1; }
        return;
    }
    if (tries) LOG("[perf] replay thread on CPUs%s (%s, up to %ld MHz), after %d refusals", l, prime ? "prime" : "big", hi, tries);
    else LOG("[perf] replay thread on CPUs%s (%s, up to %ld MHz)", l, prime ? "prime" : "big", hi);
    state = 1;
}
void dm_perf_replay_thread(void) { replay_thread_pin(0); }
void dm_perf_replay_thread_mali(int is_mali) {
    if (is_mali) {
        g_mali_perf = 1;
        static _Thread_local int prio_set;
        if (!prio_set) {
            prio_set = 1;
            if (!setpriority(PRIO_PROCESS, 0, -8)) LOG("[perf] replay thread priority set to nice -8");
        }
    }
    replay_thread_pin(is_mali ? 1 : 0);
}
void dm_perf_pin_big_thread(const char *who) {
    const char *e = getenv("DM_PIN_REPLAY");
    if (e && !strcmp(e, "0")) return;
    char l[160]; long hi;
    if (!pin_set(3, l, sizeof l, &hi)) LOG("[perf] %s pinned to CPUs%s (big, up to %ld MHz)", who, l, hi);
}

static int64_t g_work_start;
// ---- adaptive frame rate: when the frames do not fit the period the game asks for, presentation steps to a longer one the display divides evenly
// (60 → 40 → 30 fps; 40 asks the display for 120 Hz), and back when they fit the shorter one with room; a steady rate instead of alternating
// one-vsync and two-vsync frames. DM_ADAPTIVE_FPS=0 keeps the game's own period.
static const int64_t STEPS[] = {16666667, 25000000, 33333333};   // 60, 40, 30 fps
static int g_step = 0; static _Atomic int g_adapt = 1; static int64_t g_work_hist[64]; static int g_nwork;
static int64_t g_last_change, g_last_up, g_up_hold = 2000000000; static int g_ok_frames; static uint64_t g_game_period;   // the period the game asks for, before the adaptive step
static int g_nshown;
static _Atomic int g_android_game_mode, g_game_mode_performance;
static _Atomic int g_fps_pin = -1;
void dm_perf_game_mode(int mode) { atomic_store(&g_android_game_mode, mode); }   // main-thread onResume; policy changes stay on the presenting thread
static int adaptive_enabled(void) {
    return atomic_load(&g_adapt) && !atomic_load(&g_game_mode_performance);
}
static void game_mode_sync(void) {   // presenting thread only: publish cached policy to guest acquire without environment reads there
    static unsigned frames; static int explicit_override;
    if (frames++ % 30 == 0) {
        atomic_store(&g_adapt, dm_pacing_adaptive(&explicit_override));   // dm_pacing.c
        int v = dm_pacing_pin();
        int pin = v == 60 ? 0 : v == 40 ? 1 : v == 30 ? 2 : -1;
        if (pin != g_fps_pin) { g_fps_pin = pin; LOG("[perf] adaptive frame rate %s", pin < 0 ? "free again" : "pinned"); }
    }
    int want = atomic_load(&g_android_game_mode) == 2 && !explicit_override && g_fps_pin < 0;
    if (want != atomic_load(&g_game_mode_performance)) {
        g_step = 0; g_nwork = g_nshown = g_ok_frames = 0;
        g_last_change = g_last_up = 0; g_up_hold = 2000000000;
        atomic_store(&g_game_mode_performance, want);
        LOG("[perf] Android Game Mode: %s", want ? "performance (game's own period)" : "default pacing policy");
    }
}
static int64_t work_pct(int q) {   // the q-th percentile of the last 64 frames' work
    int n = g_nwork < 64 ? g_nwork : 64; if (n < 16) return 0;
    int64_t v[64]; memcpy(v, g_work_hist, sizeof(int64_t) * (size_t)n);
    for (int i = 1; i < n; i++) { int64_t x = v[i]; int j = i - 1; while (j >= 0 && v[j] > x) { v[j + 1] = v[j]; j--; } v[j + 1] = x; }
    return v[(n * q) / 100];
}
static int64_t work_p95(void) { return work_pct(95); }
// The ceiling of the steps (gfx_vk_present.c dm_fps_ceiling: the profile's fps_ceiling, 30 or 0 for none) holds presentation at 30 fps whatever interval the game asks for.
// Cardfight!! Vanguard Dear Days 2 presents at interval 1 (60 fps on the Switch) and steps by the time that really passed: its boot screens changed every 3.0 s at 60 and at
// 30 fps alike (screen recordings on the Odin 2), so a 30 cap halves the work without slowing the game
__attribute__((weak)) int dm_fps_ceiling(void) { return 0; }
static int fps_pin(void);
static int fps_cap_step(void) {
    static int s = -1;
    if (s < 0) { s = dm_fps_ceiling() == 30 ? 2 : 0; if (s) LOG("[perf] frame rate capped at 30 fps (the profile's fps_ceiling; porter's --fps60 lifts it)"); }
    return s;
}
static int64_t g_period_now;   // the period dm_present_period_adapt last returned (the game's, or the adaptive step's when longer), ns
double dm_perf_period_ms(void) { int64_t p = __atomic_load_n(&g_period_now, __ATOMIC_RELAXED); return p > 0 ? (double)p / 1e6 : 0; }   // the frame-time graph's target (gfx_vk_present.c); 0: not known yet
static uint64_t period_adapt(uint64_t period);
uint64_t dm_present_period_adapt(uint64_t period) { uint64_t r = period_adapt(period); if (r) __atomic_store_n(&g_period_now, (int64_t)r, __ATOMIC_RELAXED); return r; }
static uint64_t period_adapt(uint64_t period) {
    g_game_period = period;
    if (!period) return period;
    if (!adaptive_enabled()) {
        g_step = fps_cap_step();   // the ceiling's present-thread wait is pacing, not work for ADPF load hints
        return g_step && (uint64_t)STEPS[g_step] > period ? (uint64_t)STEPS[g_step] : period;
    }
    if (g_step < fps_cap_step() && fps_pin() < 0) g_step = fps_cap_step();
    int64_t want = STEPS[g_step];
    return (uint64_t)want > period ? (uint64_t)want : period;   // never faster than the game asks
}
static int fps_pin(void) { return g_fps_pin; }   // the presenting thread refreshes DM_FPS_PIN every 30 frames in game_mode_sync
// The frame's replay and GPU time (gfx_vk_present.c, before dm_perf_frame): the rate is judged on the largest of them and the presenting thread's work. With the
// replay on a thread of its own (DM_NVN_ASYNC) Xenoblade Chronicles 3's presenting thread worked ~8 ms a frame, the rate stepped up to 40 fps for frames
// of ~24 ms GPU time, and the display's switch to 120 Hz and the missed frames made 80-550 ms frames
static int64_t g_frame_cost, g_frame_gpu;
static int64_t g_gpu_mean;   // (also above, for turbo_auto; tests/test_perf_adaptive.py compiles only this part)
static int64_t g_replay_mean;   // (also above, for DM_PIN_REPLAY=need)
void dm_perf_frame_cost(int64_t replay_ns, int64_t gpu_ns) { g_frame_cost = replay_ns > gpu_ns ? replay_ns : gpu_ns; g_frame_gpu = gpu_ns;
    if (gpu_ns > 0 && gpu_ns < 250000000ll) g_gpu_mean = g_gpu_mean ? g_gpu_mean + (gpu_ns - g_gpu_mean) / 16 : gpu_ns;
    if (replay_ns > 0 && replay_ns < 1000000000ll) { int64_t m = __atomic_load_n(&g_replay_mean, __ATOMIC_RELAXED); __atomic_store_n(&g_replay_mean, m ? m + (replay_ns - m) / 16 : replay_ns, __ATOMIC_RELAXED); } }
// The frame's work to the CPU hint: with the GPU's time where Android 15 takes it, and a load increase signalled (Android 16) when 3 frames in a row run over
// the period, at most every 0.5 s: the clocks then follow the whole frame and not only its CPU half. (Super Mario Odyssey on the Red Magic Astra fell from 60
// to 30-45 fps with the GPU at 222-443 MHz in the same scene; that device's GPU clock moved only with its FULL performance mode or its game menu, hints or not)
// pq: the wait for the present thread, left out of the CPU time where the GPU's time goes beside it (blocked, not CPU work); pace: the part of it that is a
// longer step's pacing, left out of the work judged over the period (counted, every frame at 40 or 30 fps was over the game's period and signalled)
static _Atomic int g_thermal_status;
static void thermal_poll_async(void) {
    typedef struct AThermalManager AThermalManager;
    static int init;
    static AThermalManager *mgr;
    static int (*get_status)(AThermalManager *);
    if (!init) {
        init = 1;
        void *lib = dlopen("libandroid.so", RTLD_NOW);
        if (lib) {
            AThermalManager *(*acq)(void) = dlsym(lib, "AThermal_acquireManager");
            get_status = dlsym(lib, "AThermal_getCurrentThermalStatus");
            if (acq && get_status) mgr = acq();
        }
    }
    if (mgr && get_status) {
        int st = get_status(mgr);
        if (st >= 0) atomic_store_explicit(&g_thermal_status, st, memory_order_relaxed);
    }
}
static int adpf_target_pct(int64_t now) {
    static unsigned chk; static int mode = -2;   // -1 = auto, 50..100 = fixed pct
    static int active, heavy; static int64_t changed, heavy_changed;
    if (mode == -2 || ++chk % 60 == 0) {
        const char *e = getenv("DM_ADPF_TARGET_PCT");
        if (e && *e) {
            if (!strcmp(e, "auto")) mode = -1;
            else { int v = atoi(e); if (v < 50) v = 50; if (v > 100) v = 100; mode = v; }
        } else {
            mode = g_mali_perf ? -1 : 100;
        }
    }
    if (mode > 0) return mode;
    int th = atomic_load_explicit(&g_thermal_status, memory_order_relaxed);
    if (th >= 2) { active = 0; heavy = 0; return 100; }
    int64_t rmean = __atomic_load_n(&g_replay_mean, __ATOMIC_RELAXED);
    int late = shown_late();
    if (!active) {
        if (g_gpu_mean > 6500000ll || rmean > 3500000ll || late > 0) {
            active = 1; changed = now;
        }
    } else if (now - changed > 20000000000ll && g_gpu_mean > 0 && g_gpu_mean < 4000000ll && rmean < 2000000ll && late <= 0) {
        active = 0; heavy = 0; changed = now;
    }
    if (!active) return 100;
    if (th == 1) { heavy = 0; return 85; }
    // Thermally-guarded heavy-load tier (thermal == 0): when GPU work approaches the 60 fps budget
    // or frames are missing VSync, a 72% target (~12 ms) lets MediaTek PowerHAL/GED settle at a
    // mid-range OPP with 500 MHz big cores; tightening to 52% (~8.7 ms) sustains locked 60 fps.
    if (!heavy) {
        if (g_gpu_mean > 9500000ll || late >= 2) {
            heavy = 1; heavy_changed = now;
        }
    } else if (now - heavy_changed > 10000000000ll && g_gpu_mean > 0 && g_gpu_mean < 7500000ll && late <= 0) {
        heavy = 0; heavy_changed = now;
    }
    return heavy ? 52 : 72;
}
static void hint_report(int64_t w, int64_t pq, int64_t pace, int64_t now, int64_t real_period, int64_t target) {
    static int gpu_pct = -1, gpu_scale = -1, adpf_boost = -1;
    if (gpu_pct < 0) { const char *e = getenv("DM_ADPF_GPU_PCT"); gpu_pct = (e && *e) ? atoi(e) : 40; if (gpu_pct < 1) gpu_pct = 1; if (gpu_pct > 100) gpu_pct = 100; }
    if (gpu_scale < 0) { const char *e = getenv("DM_ADPF_GPU_SCALE"); gpu_scale = (e && *e) ? atoi(e) : (g_mali_perf ? 2 : 0); }
    if (adpf_boost < 0) { const char *e = getenv("DM_ADPF_BOOST"); adpf_boost = (e && *e) ? (atoi(e) != 0) : g_mali_perf; }
    int64_t rep_gpu = g_frame_gpu > 0 ? g_frame_gpu : 0;
    int64_t crit = w > pace ? w - pace : 0;
    if (gpu_scale == 1 && crit > target && rep_gpu > target * gpu_pct / 100 && crit > rep_gpu) rep_gpu = crit;
    else if (gpu_scale >= 2 && rep_gpu > target * gpu_pct / 100 && crit > rep_gpu) rep_gpu = crit;
    if (H.report2) {
        AWorkDuration *d = g_wd;
        H.wd_start(d, now - w); H.wd_total(d, w); H.wd_cpu(d, w > pq ? w - pq : 0); H.wd_gpu(d, rep_gpu); if (H.report2(g_hint, d)) H.report(g_hint, w);
    } else H.report(g_hint, w);
    static int over; static int64_t last;
    int64_t worst = w - pace > g_frame_gpu ? w - pace : g_frame_gpu;
    int lim_pct = adpf_boost ? 92 : 105;
    over = worst > real_period * lim_pct / 100 ? over + 1 : 0;
    int late_gpu = adpf_boost && shown_late() > 0 && g_frame_gpu > real_period * 50 / 100;
    // Thermally-guarded GPU headroom boost on Mali: MediaTek GED otherwise lowers Mali GPU OPP
    // until frames approach 16.67 ms and miss VSync on dynamic spikes. Only active at thermal == 0.
    static int hr_pct = -1; static unsigned hr_chk;
    if (hr_pct < 0 || ++hr_chk % 60 == 0) {
        const char *e = getenv("DM_ADPF_GPU_HEADROOM_PCT");
        hr_pct = (e && *e) ? atoi(e) : (g_mali_perf ? 50 : 0);
        if (hr_pct < 0) hr_pct = 0; if (hr_pct > 100) hr_pct = 100;
    }
    int gpu_headroom = adpf_boost && hr_pct > 0 &&
                       atomic_load_explicit(&g_thermal_status, memory_order_relaxed) <= 0 &&
                       g_frame_gpu > real_period * hr_pct / 100;
    if (H.increase && (over >= (adpf_boost ? 1 : 3) || late_gpu || gpu_headroom) && now - last > 400000000ll) {
        last = now;
        bool need_cpu = (over >= (adpf_boost ? 1 : 3)) || late_gpu;
        bool gpu_up = gpu_headroom || g_frame_gpu > real_period * gpu_pct / 100;
        int r = H.increase(g_hint, need_cpu, gpu_up, need_cpu ? "frame over its period" : "gpu headroom");
        if (!r) atomic_fetch_add_explicit(&g_perf_boosts, 1, memory_order_relaxed);
        static int n; if (n++ < 8) LOG("[perf] ADPF load increase signalled (work %.1f ms, GPU %.1f ms, target %.1f ms, cpu=%d gpu=%d)%s", w / 1e6, g_frame_gpu / 1e6, target / 1e6, (int)need_cpu, (int)gpu_up, r ? " refused" : "");
    }
}
// The frames' time on screen (hle_nvn.c, 8 presents late; ms, -1 = discarded by the system, 0 = no reading): a frame shown longer than 1.5 periods of the step,
// or discarded, missed the display. Work over the period alone does not mean that: the swapchain holds a frame or two, so a frame a little over the period
// still reaches its vsync. Viractal at 60 fps (FPSLocker's unlock) stepped down to 40 on p90 work of 17.5-17.7 ms while it dropped 0-10 of 300 frames on
// screen at 60 with the rate held (DM_ADAPTIVE_FPS=0; work p50 6 ms, GPU 5-11 ms), and the player saw the counter fall into the 30s whenever the pieces moved
static uint8_t g_late[64]; static unsigned g_held_back;
// With display times (vk_refresh_ms) the intervals are whole vsyncs, and 1.5 periods sat on a vsync boundary at 60 fps on 120 Hz (25.0 ms against 25.0): the limit
// moves a quarter refresh past it, so the same frames count as with the hand-over times before. A stricter period + half a refresh counted every one-vsync miss:
// Unicorn Overlord's opening then showed 70-157 of 300 frames at 25 ms and stepped to 40 fps, where it had held 60 (about 50-54 fps on screen)
__attribute__((weak)) double vk_refresh_ms(void) { return 0; }
// A frame the game itself asked to hold longer (its present interval) is judged against that hold. Super Mario Bros. Wonder sets interval 2 for the frame after one
// that ran long (its own controller, main+0xcfd24) and 1 again: 133 times in 50 s of its first level, and those 33.3 ms frames counted as late (29-36 of 64) stepped
// the rate down to 40 fps, where the paced frames ran longer still in the game's own measure and it asked for interval 2 more often
__attribute__((weak)) double dm_nvn_present_hold_ms(void) { return 0; }
void dm_perf_present(double iv_ms) {
    if (iv_ms == 0) return;
    double r = vk_refresh_ms(), hold = dm_nvn_present_hold_ms(), per = STEPS[g_step] / 1e6, lim = (hold > per ? hold : per) * 1.5 + r / 4;
    g_late[g_nshown++ % 64] = iv_ms < 0 || iv_ms > lim;
}
static int shown_late(void) {   // of the last 64 frames on screen, how many missed the display; -1 without readings (a device that gives no present times)
    int n = g_nshown < 64 ? g_nshown : 64, m = 0; if (n < 32) return -1;
    for (int i = 0; i < n; i++) m += g_late[i];
    return m * 64 / n;
}
static void adapt_frame(int64_t work, int64_t now) {
    if (!adaptive_enabled()) return;
    // A long frame in which the replay and the GPU did next to nothing is a load (a loading screen, the game reading files on its main thread), not a frame the
    // rate could fit: it is not judged. Hades II's room changes gave ~10 frames of 28-680 ms with 0.3-0.4 ms of GPU work, the rate stepped down to 40 fps,
    // and each fight began at 40 until it climbed back 4 s later
    if (g_frame_cost > 0 && g_frame_cost < 1500000 && work > STEPS[g_step]) return;
    if (g_frame_cost > work) work = g_frame_cost;
    g_work_hist[g_nwork++ % 64] = work;
    { static unsigned k; if (++k % 600 == 0) LOG("[perf] adaptive frame rate: %.0f fps, frame work p50 %.1f / p90 %.1f / p95 %.1f ms (last %.1f ms); late on screen %d of 64, step-downs held back %u", 1e9 / STEPS[g_step], work_pct(50) / 1e6, work_pct(90) / 1e6, work_p95() / 1e6, work / 1e6, shown_late(), g_held_back); }
    int pin = fps_pin(); if (pin >= 0) { if (g_step != pin) { g_step = pin; g_last_change = now; g_nshown = 0; } return; }
    // Judged on the 90th percentile of the last 64 frames' work, from 4 s after a change: the GPU and CPU clocks take a few seconds to rise for a shorter
    // period, and with the 95th percentile against 95% of the period NEO's crowd fell back from 40 to 30 fps within 2 s every time, though pinned at
    // 40 it held 24.4 ms frames (p90 work 24.9 ms, p95 frame time 34-36 ms: no worse than its 30 fps p95 of 35-37 ms)
    if (now - g_last_change < 4000000000ll) return;
    int64_t p90 = work_pct(90); if (!p90) return;
    int nsteps = (int)(sizeof STEPS / sizeof *STEPS);
    if (g_step + 1 < nsteps && p90 > STEPS[g_step] * 105 / 100) {
        // only when the frames miss the display too: at least 1 in 10 of the last 64 on screen (as the 90th percentile), or no readings to tell
        int late = shown_late(); if (late >= 0 && late < 7) g_held_back++;   // veto only the downshift: the chosen upshift percentile may still fit
        else {
            // back down soon after a step up: the next try waits twice as long (up to a minute), so the rate does not swing between two steps
            if (g_last_up && now - g_last_up < 10000000000ll) { g_up_hold = g_up_hold * 2 > 60000000000ll ? 60000000000ll : g_up_hold * 2; }
            g_step++; g_last_change = now; g_nwork = 0; g_nshown = 0; g_ok_frames = 0; LOG("[perf] adaptive frame rate: %.0f fps (frames p90 %.1f ms, late on screen %d of 64)", 1e9 / STEPS[g_step], p90 / 1e6, late); return; }
    }
    // Back up when the frames would fit the shorter period even at the clocks they get now: those clocks drop with the slack of the longer one (Viractal's board
    // took 14-16 ms a frame at 40 fps, p90 15.6, and 10-11 ms with 0 frames late at 60). A step up that does not fit shows on screen and steps back down (above)
    // DM_ADAPT_UP_PCT (start-up, default 90): the percentile of frame work judged for a step up. At the longer period the clocks drop and the work grows:
    // Unicorn Overlord's opening held 60 fps with 1-2 of 64 frames late, but once a load stepped it down to 40 its p90 stayed at 21-25 ms and it never went back
    // up (p50 14-15 ms). With 50 it tries the shorter period again; a try that does not fit misses the display and steps back down, and the next waits twice as long
    static int up_pct = -1; if (up_pct < 0) { up_pct = dm_pacing_up_pct(); }   // dm_pacing.c
    if (g_step > fps_cap_step() && (up_pct == 90 ? p90 : work_pct(up_pct)) < STEPS[g_step - 1]) { if (++g_ok_frames > 120 && now - g_last_change >= g_up_hold) { g_step--; g_last_change = g_last_up = now; g_nwork = 0; g_nshown = 0; g_ok_frames = 0; LOG("[perf] adaptive frame rate: %.0f fps (frames p90 %.1f ms)", 1e9 / STEPS[g_step], p90 / 1e6); } }
    else g_ok_frames = 0;
}
// hle_nvn.c, the first acquire after a present, right after its pacing wait. A frame's work is the time between two presents less that wait: what the
// render thread waited for besides the pacing (the game's main thread, its own syncs) is the frame's work too, or the hint would never ask for
// the clock a slow main thread needs
// pq_ns: the wait for the present thread (hle_nvn.c), left out of the work the adaptive rate judges (at 40 or 30 fps it is the longer period's pace, and counted
// it held the rate down for good) but kept in the work the CPU hint gets (with the replay on its own thread it is the replay's and the GPU's time as well:
// left out, Super Mario Odyssey's hint saw light frames and the clocks stayed at 1-2 GHz). At 60 fps it is not a pace but the display or the swapchain
// holding the frames back, and it stays in the work, or the rate could not step down for it
static int64_t g_prev_present, g_pace, g_pq;
void dm_perf_frame_start(uint64_t pace_ns, uint64_t pq_ns) { g_work_start = perf_now(); g_pace = (int64_t)pace_ns; g_pq = (int64_t)pq_ns; }
static pthread_mutex_t g_scan_mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t g_scan_cv = PTHREAD_COND_INITIALIZER;
static int g_scan_started, g_scan_pending;
static int32_t g_scan_self;
static void *hint_scan_thread(void *arg) {
    (void)arg;
    pthread_setname_np(pthread_self(), "dm-perf-scan");
    for (;;) {
        pthread_mutex_lock(&g_scan_mu);
        while (!g_scan_pending) pthread_cond_wait(&g_scan_cv, &g_scan_mu);
        g_scan_pending = 0;
        int32_t self = g_scan_self;
        pthread_mutex_unlock(&g_scan_mu);
        extern int dm_load_prof_enabled(void) __attribute__((weak));
        extern void dm_load_prof_add(int, uint64_t, uint64_t, uint64_t) __attribute__((weak));
        int lp = dm_load_prof_enabled && dm_load_prof_enabled();
        int64_t s0 = lp ? perf_now() : 0;
        hint_threads_scan(self);
        thermal_poll_async();
        if (lp && dm_load_prof_add) dm_load_prof_add(27, 1, 0, (uint64_t)(perf_now() - s0));
    }
    return NULL;
}
static void hint_threads_scan_async(int32_t self) {
    pthread_mutex_lock(&g_scan_mu);
    if (!g_scan_started) {
        g_scan_started = 1;
        pthread_t th; pthread_attr_t at; pthread_attr_init(&at); pthread_attr_setdetachstate(&at, PTHREAD_CREATE_DETACHED);
        pthread_attr_setstacksize(&at, 256 << 10);
        if (pthread_create(&th, &at, hint_scan_thread, NULL)) g_scan_started = 0;
        pthread_attr_destroy(&at);
    }
    g_scan_self = self;
    g_scan_pending = 1;
    pthread_cond_signal(&g_scan_cv);
    pthread_mutex_unlock(&g_scan_mu);
}

// Called on the presenting thread right before a present; period in seconds (1/60, 1/30, ...).
void dm_perf_frame(double period) {
    game_mode_sync();   // reset the step before deciding which part of the previous wait was adaptive pacing
    int64_t p = period > 0 && period < 1 ? (int64_t)(period * 1e9) : 16666667, t = perf_now();
    // the CPU hint's target is the game's own period, not the adaptive one: with the longer target the CPU clocks drop until the work fills it,
    // and the work then never shows the room to step back up (NEO stayed at 30 fps with frames of 31 to 48 ms)
    if (g_game_period && (int64_t)g_game_period < p) p = (int64_t)g_game_period;
    int64_t want_target = p * adpf_target_pct(t) / 100;
    hint_init(want_target);
    { static unsigned n; if (++n % 60 == 0) gpu_turbo(); }
    if (g_work_start) {   // (a longer span: the game was held, by the pause menu or the background)
        int64_t w = g_prev_present ? t - g_prev_present - g_pace : t - g_work_start;
        int64_t pq = g_prev_present ? g_pq : 0, pace = g_step > 0 ? pq : 0;   // (t - g_work_start starts after the wait already)
        if (w > 0 && w < 250000000) { adapt_frame(w - pace > 0 ? w - pace : 0, t); if (g_hint) hint_report(w, pq, pace, t, p, g_hint_target); }
        g_work_start = 0;
    }
    g_prev_present = t;
    static unsigned frames;
    if (frames < 600 ? (frames % 300 == 0) : (frames % 600 == 0)) hint_threads_scan_async((int32_t)gettid());
    frames++;
    if (!g_hint) return;
    int64_t diff_t = want_target > g_hint_target ? want_target - g_hint_target : g_hint_target - want_target;
    if (diff_t > 250000ll && H.update) {
        if (!H.update(g_hint, want_target)) {
            static int nlog;
            if (nlog++ < 16) LOG("[perf] ADPF target updated: %.2f -> %.2f ms (period %.2f ms)", g_hint_target / 1e6, want_target / 1e6, p / 1e6);
            g_hint_target = want_target;
        }
    }
}

// Whether the game is held below its target: the frame step holds frames longer than its cap (hle_nvn.c), or the adaptive rate stepped down (DM_GPU_TURBO=need)
__attribute__((weak)) int dm_nvn_frame_held(void) { return 0; }
static int frame_held(void) { return dm_nvn_frame_held() || (adaptive_enabled() && g_step > fps_cap_step()); }

void dm_perf_boost_cpu_now(void) {
    if (!g_mali_perf) return;
    APerformanceHintSession *hs = __atomic_load_n(&g_hint, __ATOMIC_ACQUIRE);
    if (!hs || !H.increase) return;
    static _Atomic int64_t last_ns;
    int64_t now = perf_now();
    int64_t prev = atomic_load_explicit(&last_ns, memory_order_relaxed);
    if (now - prev < 400000000ll) return;
    if (!atomic_compare_exchange_strong(&last_ns, &prev, now)) return;
    if (!H.increase(hs, true, false, "sync pipeline compile"))
        atomic_fetch_add_explicit(&g_perf_boosts, 1, memory_order_relaxed);
}

// The window's frame rate: the game's rate, so the display can pick a mode it divides (60 / 120 Hz rather than 144 Hz for a 60 fps game).
void dm_perf_window(ANativeWindow *w, double fps) {
    if (!w || fps <= 0) return;
    int r = ANativeWindow_setFrameRate(w, (float)fps, ANATIVEWINDOW_FRAME_RATE_COMPATIBILITY_FIXED_SOURCE);
    LOG("[perf] window frame rate %.0f fps%s", fps, r ? " refused" : "");
}


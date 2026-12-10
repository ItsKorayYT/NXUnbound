// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 nx2android-mali contributors
// Clamp fragment shader 32-bit float outputs targeting 16-bit SFLOAT colour attachments to
// [-65504, 65504], matching Maxwell's saturating FP16 ROP conversion on Vulkan GPUs whose
// implementation-defined FP32->FP16 render-target overflow produces +/-Inf (which breaks
// downstream math such as UE4 Bokeh TAA's fma(0.0, +Inf, +Inf) -> NaN -> 0.0).
// Uses ordered float comparisons (OpFOrdGreaterThan / OpFOrdLessThan + OpSelect) so NaN
// passes through unchanged while finite out-of-range values and +/-Inf clamp to +/-65504.
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

enum {
    FP16_ENTRY_POINT = 15,
    FP16_TYPE_BOOL = 20,
    FP16_TYPE_FLOAT = 22,
    FP16_TYPE_VECTOR = 23,
    FP16_TYPE_POINTER = 32,
    FP16_CONSTANT = 43,
    FP16_CONSTANT_COMPOSITE = 44,
    FP16_FUNCTION = 54,
    FP16_VARIABLE = 59,
    FP16_STORE = 62,
    FP16_ACCESS_CHAIN = 65,
    FP16_IN_BOUNDS_ACCESS_CHAIN = 66,
    FP16_DECORATE = 71,
    FP16_COPY_OBJECT = 83,
    FP16_SELECT = 169,
    FP16_FORD_LESS_THAN = 184,
    FP16_FORD_GREATER_THAN = 186,
    FP16_EXEC_FRAGMENT = 4,
    FP16_SC_OUTPUT = 3,
    FP16_DEC_LOCATION = 30,
    FP16_POS_MAX_BITS = 0x477fe000u, // +65504.0f
    FP16_NEG_MAX_BITS = 0xc77fe000u, // -65504.0f
};

// Return the float32 component count (1..4) of an Output OpTypePointer, or 0 otherwise.
// When non-zero, *out_val_type receives the pointee type ID and *out_f32 receives the scalar float32 type ID.
static uint8_t fp16_ptr_width(const uint32_t *w, const uint32_t *defs, uint32_t bound,
                              uint32_t ptr_type, uint32_t *out_val_type, uint32_t *out_f32) {
    if (ptr_type >= bound || !defs[ptr_type]) return 0;
    uint32_t pi = defs[ptr_type];
    if (w[pi] != (4u << 16 | FP16_TYPE_POINTER) || w[pi + 2] != FP16_SC_OUTPUT) return 0;
    uint32_t t = w[pi + 3];
    if (t >= bound || !defs[t]) return 0;
    uint32_t ti = defs[t];
    if (w[ti] == (3u << 16 | FP16_TYPE_FLOAT) && w[ti + 2] == 32) {
        if (out_val_type) *out_val_type = t;
        if (out_f32) *out_f32 = t;
        return 1;
    }
    if (w[ti] == (4u << 16 | FP16_TYPE_VECTOR)) {
        uint32_t elem = w[ti + 2], cnt = w[ti + 3];
        if (cnt >= 2 && cnt <= 4 && elem < bound && defs[elem]) {
            uint32_t ei = defs[elem];
            if (w[ei] == (3u << 16 | FP16_TYPE_FLOAT) && w[ei + 2] == 32) {
                if (out_val_type) *out_val_type = t;
                if (out_f32) *out_f32 = elem;
                return (uint8_t)cnt;
            }
        }
    }
    return 0;
}

uint32_t *spv_fp16_clamp(const uint32_t *w, uint32_t nw, uint32_t loc_mask, uint32_t *out_words) {
    *out_words = 0;
    if (!w || nw < 5 || w[0] != 0x07230203u || !loc_mask) return NULL;
    uint32_t bound = w[3], fn = 0;
    int is_frag = 0;
    if (bound < 2 || bound > nw * 4u) return NULL;

    uint32_t *defs = calloc(bound, sizeof *defs);
    uint8_t *loc_hit = calloc(bound, 1);
    uint8_t *ptag = calloc(bound, 1);
    uint32_t *result = NULL;
    if (!defs || !loc_hit || !ptag) goto done;

    // Pass 1: validate framing, check Fragment entry point, collect type definitions and Location decorations.
    for (uint32_t i = 5; i < nw;) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        if (!n || n > nw - i) goto done;
        if (op == FP16_FUNCTION) {
            fn = i;
            break;
        }
        if (op == FP16_ENTRY_POINT && n >= 4 && w[i + 1] == FP16_EXEC_FRAGMENT) is_frag = 1;
        if ((op == FP16_TYPE_BOOL || op == FP16_TYPE_FLOAT || op == FP16_TYPE_VECTOR || op == FP16_TYPE_POINTER) &&
            n >= 2 && w[i + 1] < bound) {
            defs[w[i + 1]] = i;
        }
        if (op == FP16_DECORATE && n == 4 && w[i + 2] == FP16_DEC_LOCATION && w[i + 1] < bound) {
            uint32_t loc = w[i + 3];
            if (loc < 32 && ((loc_mask >> loc) & 1u)) loc_hit[w[i + 1]] = 1;
        }
        i += n;
    }
    if (!is_frag || !fn) goto done;

    // Pass 2: tag matching Output variables and record their float32 scalar / vector type IDs.
    uint32_t f32 = 0, val_ty[5] = {0};
    int any_var = 0;
    for (uint32_t i = 5; i < fn; i += w[i] >> 16) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        if (op != FP16_VARIABLE || n < 4 || w[i + 3] != FP16_SC_OUTPUT) continue;
        uint32_t var = w[i + 2];
        if (var >= bound || !loc_hit[var]) continue;
        uint32_t vt = 0, st = 0;
        uint8_t width = fp16_ptr_width(w, defs, bound, w[i + 1], &vt, &st);
        if (!width) continue;
        if (f32 && st != f32) continue; // inconsistent float32 type ID (should not occur in valid SPIR-V)
        f32 = st;
        val_ty[1] = st;
        val_ty[width] = vt;
        ptag[var] = width;
        any_var = 1;
    }
    if (!any_var || !f32) goto done;

    // Pass 3: walk function bodies to trace pointer derivations and count OpStores to clamp.
    uint32_t sites = 0;
    uint8_t used_w[5] = {0};
    for (uint32_t i = fn; i < nw;) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        if (!n || n > nw - i) goto done;
        if ((op == FP16_ACCESS_CHAIN || op == FP16_IN_BOUNDS_ACCESS_CHAIN) && n >= 4) {
            uint32_t rty = w[i + 1], rid = w[i + 2], base = w[i + 3];
            if (base < bound && ptag[base] && rid < bound) {
                uint32_t vt = 0, st = 0;
                uint8_t width = fp16_ptr_width(w, defs, bound, rty, &vt, &st);
                if (width && st == f32) {
                    val_ty[width] = vt;
                    ptag[rid] = width;
                }
            }
        } else if (op == FP16_COPY_OBJECT && n >= 4) {
            uint32_t rid = w[i + 2], src = w[i + 3];
            if (src < bound && ptag[src] && rid < bound) ptag[rid] = ptag[src];
        } else if (op == FP16_STORE && n >= 3) {
            uint32_t ptr = w[i + 1];
            if (ptr < bound && ptag[ptr]) {
                uint8_t width = ptag[ptr];
                if (val_ty[width]) {
                    used_w[width] = 1;
                    sites++;
                }
            }
        }
        i += n;
    }
    if (!sites) goto done;

    // Pass 4: reuse existing bool types / +/-65504 constants where present, synthesize the rest at fn.
    uint32_t bool_ty[5] = {0}, c_pos[5] = {0}, c_neg[5] = {0};
    for (uint32_t i = 5; i < fn; i += w[i] >> 16) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        if (op == FP16_TYPE_BOOL && n == 2 && !bool_ty[1]) bool_ty[1] = w[i + 1];
        else if (op == FP16_CONSTANT && n == 4 && w[i + 1] == f32) {
            if (w[i + 3] == FP16_POS_MAX_BITS && !c_pos[1]) c_pos[1] = w[i + 2];
            else if (w[i + 3] == FP16_NEG_MAX_BITS && !c_neg[1]) c_neg[1] = w[i + 2];
        }
    }
    if (bool_ty[1]) {
        for (uint32_t i = 5; i < fn; i += w[i] >> 16) {
            uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
            if (op == FP16_TYPE_VECTOR && n == 4 && w[i + 2] == bool_ty[1] && w[i + 3] >= 2 && w[i + 3] <= 4 &&
                !bool_ty[w[i + 3]]) {
                bool_ty[w[i + 3]] = w[i + 1];
            }
        }
    }

    uint32_t extra[80], n_extra = 0, id = bound;
    if (!bool_ty[1]) {
        bool_ty[1] = id++;
        extra[n_extra++] = 2u << 16 | FP16_TYPE_BOOL;
        extra[n_extra++] = bool_ty[1];
    }
    if (!c_pos[1]) {
        c_pos[1] = id++;
        extra[n_extra++] = 4u << 16 | FP16_CONSTANT;
        extra[n_extra++] = f32;
        extra[n_extra++] = c_pos[1];
        extra[n_extra++] = FP16_POS_MAX_BITS;
    }
    if (!c_neg[1]) {
        c_neg[1] = id++;
        extra[n_extra++] = 4u << 16 | FP16_CONSTANT;
        extra[n_extra++] = f32;
        extra[n_extra++] = c_neg[1];
        extra[n_extra++] = FP16_NEG_MAX_BITS;
    }
    for (uint32_t k = 2; k <= 4; k++) {
        if (!used_w[k]) continue;
        if (!bool_ty[k]) {
            bool_ty[k] = id++;
            extra[n_extra++] = 4u << 16 | FP16_TYPE_VECTOR;
            extra[n_extra++] = bool_ty[k];
            extra[n_extra++] = bool_ty[1];
            extra[n_extra++] = k;
        }
        c_pos[k] = id++;
        extra[n_extra++] = (3u + k) << 16 | FP16_CONSTANT_COMPOSITE;
        extra[n_extra++] = val_ty[k];
        extra[n_extra++] = c_pos[k];
        for (uint32_t c = 0; c < k; c++) extra[n_extra++] = c_pos[1];

        c_neg[k] = id++;
        extra[n_extra++] = (3u + k) << 16 | FP16_CONSTANT_COMPOSITE;
        extra[n_extra++] = val_ty[k];
        extra[n_extra++] = c_neg[k];
        for (uint32_t c = 0; c < k; c++) extra[n_extra++] = c_neg[1];
    }

    // Each clamped store inserts 4 instructions = 5 + 6 + 5 + 6 = 22 words.
    uint64_t capacity = (uint64_t)nw + n_extra + (uint64_t)sites * 22u;
    if (capacity > UINT32_MAX / 4u) goto done;
    result = malloc((size_t)capacity * sizeof *result);
    if (!result) goto done;

    memcpy(result, w, (size_t)fn * sizeof *w);
    memcpy(result + fn, extra, (size_t)n_extra * sizeof *extra);
    uint32_t out = fn + n_extra;

    for (uint32_t i = fn; i < nw;) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        if (op == FP16_STORE && n >= 3 && w[i + 1] < bound && ptag[w[i + 1]] && val_ty[ptag[w[i + 1]]]) {
            uint8_t k = ptag[w[i + 1]];
            uint32_t val = w[i + 2];
            uint32_t gt = id++, hi = id++, lt = id++, clamped = id++;
            uint32_t code[22] = {
                5u << 16 | FP16_FORD_GREATER_THAN, bool_ty[k], gt, val, c_pos[k],
                6u << 16 | FP16_SELECT, val_ty[k], hi, gt, c_pos[k], val,
                5u << 16 | FP16_FORD_LESS_THAN, bool_ty[k], lt, hi, c_neg[k],
                6u << 16 | FP16_SELECT, val_ty[k], clamped, lt, c_neg[k], hi,
            };
            memcpy(result + out, code, sizeof code);
            out += 22;
            memcpy(result + out, w + i, (size_t)n * sizeof *w);
            result[out + 2] = clamped;
            out += n;
        } else {
            memcpy(result + out, w + i, (size_t)n * sizeof *w);
            out += n;
        }
        i += n;
    }

    result[3] = id;
    *out_words = out;
done:
    free(ptag);
    free(loc_hit);
    free(defs);
    return result;
}

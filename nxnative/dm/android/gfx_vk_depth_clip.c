// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 nx2android-mali contributors
// Convert the position handed to fixed-function clipping from [-w, w] to [0, w]. Do it at the final pre-rasterization
// stage's output so guest shader calculations, including a geometry stage reading vertex positions, keep their original coordinates.
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

enum {
    ENTRY_POINT = 15, TYPE_INT = 21, TYPE_FLOAT = 22, TYPE_VECTOR = 23, TYPE_STRUCT = 30, TYPE_POINTER = 32,
    CONSTANT = 43, FUNCTION = 54, FUNCTION_END = 56, VARIABLE = 59, LOAD = 61, STORE = 62, ACCESS_CHAIN = 65,
    DECORATE = 71, MEMBER_DECORATE = 72, COMPOSITE_EXTRACT = 81, COMPOSITE_INSERT = 82, FADD = 129, FMUL = 133,
    EMIT_VERTEX = 218, EMIT_STREAM_VERTEX = 220, RETURN = 253,
    OUTPUT = 3, BUILTIN = 11, POSITION = 0,
};

static int position_site(const uint32_t *inst, int stage, uint32_t function, uint32_t entry) {
    uint32_t op = inst[0] & 0xffff;
    return stage == 0 ? function == entry && op == RETURN : op == EMIT_VERTEX || op == EMIT_STREAM_VERTEX;
}

uint32_t *spv_depth_clip(const uint32_t *w, uint32_t nw, int stage, uint32_t *out_words) {
    *out_words = 0;
    if (nw < 5 || w[0] != 0x07230203 || (stage != 0 && stage != 2)) return NULL;
    uint32_t bound = w[3], entry = 0, fn = 0, sites = 0, current = 0, integer = 0;
    uint32_t position = 0, member = UINT32_MAX, vec = 0, scalar = 0, pointer = 0, index = 0;
    uint32_t *result = NULL;
    // IDs can be sparse, but a module with a bound far above its word count is outside the translator's output.
    if (bound < 2 || bound > nw) return NULL;
    uint32_t *defs = calloc(bound, sizeof *defs), *decor = calloc(bound, sizeof *decor);
    if (!defs || !decor) goto done;
    for (uint32_t i = 5; i < nw;) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        if (!n || n > nw - i) goto done;
        if (op == ENTRY_POINT) {
            if (entry || n < 4 || w[i + 1] != (stage == 0 ? 0u : 3u)) goto done;
            entry = w[i + 2];
        }
        if (op >= TYPE_INT && op <= TYPE_POINTER && n >= 2 && w[i + 1] < bound) defs[w[i + 1]] = i;
        if (op == TYPE_INT && n == 4 && w[i + 2] == 32) integer = w[i + 1];
        if (op == DECORATE && n == 4 && w[i + 2] == BUILTIN && w[i + 3] == POSITION && w[i + 1] < bound)
            decor[w[i + 1]] = i;
        if (op == MEMBER_DECORATE && n == 5 && w[i + 3] == BUILTIN && w[i + 4] == POSITION && w[i + 1] < bound)
            decor[w[i + 1]] = i;
        if (op == FUNCTION) {
            if (n < 3) goto done;
            if (!fn) fn = i;
            current = w[i + 2];
        }
        if (op == FUNCTION_END) current = 0;
        sites += position_site(w + i, stage, current, entry);
        i += n;
    }
    if (!entry || !fn || !sites) goto done;
    for (uint32_t i = 5; i < fn; i += w[i] >> 16) {
        if ((w[i] & 0xffff) != VARIABLE || w[i] >> 16 < 4 || w[i + 3] != OUTPUT) continue;
        uint32_t p = w[i + 1], var = w[i + 2];
        if (p >= bound || var >= bound || !defs[p] || w[defs[p]] != (4u << 16 | TYPE_POINTER)) continue;
        uint32_t t = w[defs[p] + 3];
        if (t >= bound || !defs[t]) continue;
        uint32_t d = decor[t];
        if (d && (w[d] & 0xffff) == MEMBER_DECORATE && (w[defs[t]] & 0xffff) == TYPE_STRUCT) {
            uint32_t m = w[d + 2];
            if (m >= (w[defs[t]] >> 16) - 2 || position) goto done;
            position = var;
            member = m;
            vec = w[defs[t] + 2 + m];
        } else if (decor[var] && (w[decor[var]] & 0xffff) == DECORATE) {
            if (position) goto done;
            position = var;
            vec = t;
        }
    }
    if (!position || !vec || vec >= bound || !defs[vec] || w[defs[vec]] != (4u << 16 | TYPE_VECTOR) || w[defs[vec] + 3] != 4) goto done;
    scalar = w[defs[vec] + 2];
    if (!scalar || scalar >= bound || !defs[scalar] || w[defs[scalar]] != (3u << 16 | TYPE_FLOAT) || w[defs[scalar] + 2] != 32) goto done;

    uint32_t id = bound, extra[16], n_extra = 0, half = id++;
    uint32_t decl[] = {4u << 16 | CONSTANT, scalar, half, 0x3f000000};
    memcpy(extra, decl, sizeof decl);
    n_extra += sizeof decl / sizeof *decl;
    if (member != UINT32_MAX) {
        if (!integer) {
            integer = id++;
            uint32_t type[] = {4u << 16 | TYPE_INT, integer, 32, 0};
            memcpy(extra + n_extra, type, sizeof type);
            n_extra += sizeof type / sizeof *type;
        }
        for (uint32_t i = 5; i < fn; i += w[i] >> 16) {
            if (w[i] == (4u << 16 | TYPE_POINTER) && w[i + 2] == OUTPUT && w[i + 3] == vec) { pointer = w[i + 1]; break; }
        }
        index = id++;
        uint32_t constant[] = {4u << 16 | CONSTANT, integer, index, member};
        memcpy(extra + n_extra, constant, sizeof constant);
        n_extra += sizeof constant / sizeof *constant;
        if (!pointer) {
            pointer = id++;
            uint32_t type[] = {4u << 16 | TYPE_POINTER, pointer, OUTPUT, vec};
            memcpy(extra + n_extra, type, sizeof type);
            n_extra += sizeof type / sizeof *type;
        }
    }
    uint64_t capacity = (uint64_t)nw + n_extra + (uint64_t)sites * (member == UINT32_MAX ? 38 : 43);
    if (capacity > UINT32_MAX / 4u) goto done;
    result = malloc((size_t)capacity * sizeof *result);
    if (!result) goto done;
    memcpy(result, w, (size_t)fn * sizeof *w);
    memcpy(result + fn, extra, (size_t)n_extra * sizeof *extra);
    uint32_t out = fn + n_extra;
    for (uint32_t i = fn; i < nw; i += w[i] >> 16) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        if (op == FUNCTION) current = w[i + 2];
        if (op == FUNCTION_END) current = 0;
        if (position_site(w + i, stage, current, entry)) {
            uint32_t dst = position;
            if (index) {
                dst = id++;
                uint32_t chain[] = {5u << 16 | ACCESS_CHAIN, pointer, dst, position, index};
                memcpy(result + out, chain, sizeof chain);
                out += sizeof chain / sizeof *chain;
            }
            uint32_t v = id++, z = id++, clip_w = id++, zh = id++, wh = id++, depth = id++, fixed = id++;
            uint32_t code[] = {
                4u << 16 | LOAD, vec, v, dst,
                5u << 16 | COMPOSITE_EXTRACT, scalar, z, v, 2,
                5u << 16 | COMPOSITE_EXTRACT, scalar, clip_w, v, 3,
                5u << 16 | FMUL, scalar, zh, z, half,
                5u << 16 | FMUL, scalar, wh, clip_w, half,
                5u << 16 | FADD, scalar, depth, zh, wh,
                6u << 16 | COMPOSITE_INSERT, vec, fixed, depth, v, 2,
                3u << 16 | STORE, dst, fixed,
            };
            memcpy(result + out, code, sizeof code);
            out += sizeof code / sizeof *code;
        }
        memcpy(result + out, w + i, (size_t)n * sizeof *w);
        out += n;
    }
    result[3] = id;
    *out_words = out;
done:
    free(decor);
    free(defs);
    return result;
}

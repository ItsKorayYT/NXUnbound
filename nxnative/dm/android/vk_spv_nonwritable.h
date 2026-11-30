// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 nx2android-mali contributors
// Decorate read-only storage buffer and storage image variables with NonWritable when the
// device lacks vertexPipelineStoresAndAtomics (VUID-RuntimeSpirv-NonWritable-06341 / 06340).
// Runs on vertex, geometry, and tessellation stages when the feature is unavailable.
#pragma once
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

static uint32_t *spv_nonwritable_ssbo(const uint32_t *w, uint32_t nw, uint32_t *onw) {
    if (!w || nw < 5 || w[0] != 0x07230203) return NULL;
    uint32_t bound = w[3], fn = nw, lastdec = 0, firsttype = 0;
    if (!bound || bound > nw * 4) return NULL;
    for (uint32_t i = 5; i < nw;) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        if (!n || i + n > nw) return NULL;
        if (op == 54) { fn = i; break; }
        if (op == 71 || op == 72 || op == 73 || op == 74 || op == 332 || op == 333) lastdec = i + n;
        if (!firsttype && ((op >= 19 && op <= 39) || (op >= 41 && op <= 52) || op == 59)) firsttype = i;
        i += n;
    }
    if (fn == nw) return NULL;
    uint32_t insert_at = lastdec ? lastdec : firsttype;
    if (!insert_at || insert_at > fn) return NULL;

    uint8_t *bufblock = calloc(bound, 1);
    uint8_t *img_stor = calloc(bound, 1);
    uint8_t *ssbo_ptr = calloc(bound, 1);
    uint8_t *has_nw = calloc(bound, 1);
    uint32_t *ptr_base = calloc(bound, sizeof(uint32_t));
    uint8_t *written = calloc(bound, 1);
    uint32_t *vars = calloc(bound, sizeof(uint32_t));
    if (!bufblock || !img_stor || !ssbo_ptr || !has_nw || !ptr_base || !written || !vars) goto fail;

    // Pass 1: find BufferBlock structs, storage OpTypeImage (Sampled == 2), and existing NonWritable decorations.
    for (uint32_t i = 5; i < fn;) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        if (op == 71 && n >= 3 && w[i + 1] < bound) {
            if (w[i + 2] == 3) bufblock[w[i + 1]] = 1;       // BufferBlock
            else if (w[i + 2] == 24) has_nw[w[i + 1]] = 1;   // NonWritable
        } else if (op == 25 && n >= 9 && w[i + 1] < bound && w[i + 7] == 2) {
            img_stor[w[i + 1]] = 1;                          // OpTypeImage Sampled=2 (storage image)
        }
        i += n;
    }
    // Pass 2: find OpTypePointer to StorageBuffer (12), Uniform BufferBlock (2), or UniformConstant storage image (0).
    for (uint32_t i = 5; i < fn;) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        if (op == 32 && n == 4 && w[i + 1] < bound && w[i + 3] < bound) {
            uint32_t sc = w[i + 2], pt = w[i + 3];
            if (sc == 12 || (sc == 2 && bufblock[pt]) || (sc == 0 && img_stor[pt]))
                ssbo_ptr[w[i + 1]] = 1;
        }
        i += n;
    }
    // Handle arrays of storage images: OpTypeArray / OpTypeRuntimeArray of storage image -> pointer.
    for (uint32_t i = 5; i < fn;) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        if ((op == 28 || op == 29) && n >= 3 && w[i + 1] < bound && w[i + 2] < bound && img_stor[w[i + 2]])
            img_stor[w[i + 1]] = 1;
        i += n;
    }
    for (uint32_t i = 5; i < fn;) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        if (op == 32 && n == 4 && w[i + 1] < bound && w[i + 3] < bound && w[i + 2] == 0 && img_stor[w[i + 3]])
            ssbo_ptr[w[i + 1]] = 1;
        i += n;
    }
    // Pass 3: collect global OpVariables using those pointer types.
    uint32_t nvars = 0;
    for (uint32_t i = 5; i < fn;) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        if (op == 59 && n >= 4 && w[i + 1] < bound && w[i + 2] < bound && ssbo_ptr[w[i + 1]]) {
            uint32_t v = w[i + 2];
            ptr_base[v] = v;
            if (!has_nw[v]) vars[nvars++] = v;
        }
        i += n;
    }
    if (!nvars) goto fail;

    // Pass 4: trace pointer derivations and detect any actual writes to each candidate variable.
    for (uint32_t i = fn; i < nw;) {
        uint32_t n = w[i] >> 16, op = w[i] & 0xffff;
        if (!n || i + n > nw) goto fail;
        if ((op == 65 || op == 66 || op == 67 || op == 61 || op == 83 || op == 60) && n >= 4 && w[i + 2] < bound && w[i + 3] < bound) {
            if (ptr_base[w[i + 3]]) ptr_base[w[i + 2]] = ptr_base[w[i + 3]];
        } else if ((op == 62 || op == 63) && n >= 3 && w[i + 1] < bound && ptr_base[w[i + 1]]) {
            written[ptr_base[w[i + 1]]] = 1; // OpStore / OpCopyMemory
        } else if (op == 99 && n >= 4 && w[i + 1] < bound && ptr_base[w[i + 1]]) {
            written[ptr_base[w[i + 1]]] = 1; // OpImageWrite
        } else if (((op >= 228 && op <= 242) || op == 5614 || op == 5615 || op == 6035) && n >= 4 && w[i + 3] < bound && ptr_base[w[i + 3]]) {
            written[ptr_base[w[i + 3]]] = 1; // atomics other than OpAtomicLoad (227)
        }
        i += n;
    }

    uint32_t add = 0;
    for (uint32_t k = 0; k < nvars; k++) if (!written[vars[k]]) vars[add++] = vars[k];
    if (!add) goto fail;

    uint32_t *o = malloc(((size_t)nw + (size_t)add * 3) * 4);
    if (!o) goto fail;
    uint32_t no = insert_at;
    memcpy(o, w, (size_t)insert_at * 4);
    for (uint32_t k = 0; k < add; k++) {
        o[no++] = 3u << 16 | 71;
        o[no++] = vars[k];
        o[no++] = 24; // NonWritable
    }
    memcpy(o + no, w + insert_at, (size_t)(nw - insert_at) * 4);
    no += nw - insert_at;
    *onw = no;
    free(bufblock); free(img_stor); free(ssbo_ptr); free(has_nw); free(ptr_base); free(written); free(vars);
    return o;
fail:
    free(bufblock); free(img_stor); free(ssbo_ptr); free(has_nw); free(ptr_base); free(written); free(vars);
    return NULL;
}

// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 nx2android-mali contributors
// General-purpose Vulkan compute BC1/BC2/BC3/BC4/BC5/BC7 texture decoder.
// Decodes deswizzled BC blocks directly from vk_scratch into a device-local staging buffer on vk_upload_cmd(),
// eliminating CPU BC decode stalls and cutting host-to-GPU staging bandwidth by 4x-8x on Mali.
#include "gfx_vk_bc_gpu.h"
#include "gfx_vk_prof.h"
#include "bc_dec_comp.spv.h"
#include <string.h>

void vk_dsl_register(VkDescriptorSetLayout l, const VkDescriptorSetLayoutBinding *b, uint32_t n);

enum {
    BC_GPU_DST_INIT = 16u << 20,   // 16 MB persistent device-local decode scratch buffer
    BC_GPU_DS_CACHE = 8,
};

typedef struct {
    uint32_t w, h, z, nx;
    uint32_t ny, src_u32_off, dst_u32_off, mode;
} bc_gpu_pc_t;

static struct {
    int state;   // 0 = uninit, 1 = ready, -1 = failed
    VkDescriptorSetLayout dsl;
    VkPipelineLayout pl;
    VkPipeline pipe;
    VkBuffer dst_buf;
    VkDeviceMemory dst_mem;
    VkDeviceSize dst_cap;
    VkDeviceSize dst_off;
    VkCommandBuffer last_cb;
    uint64_t last_gen;
    struct { VkBuffer src, dst; VkDescriptorSet set; } dsc[BC_GPU_DS_CACHE];
    int ndsc;
    uint64_t slices_decoded;
    uint64_t bytes_decoded;
} g_bc;

int vk_bc_gpu_enabled(void) {
    static int on = -1;
    if (on < 0) {
        const char *e = getenv("DM_VK_BC_GPU");
        if (e && *e) on = atoi(e) != 0;
        else on = (!V.has_bc && V.props.vendorID == 0x13b5) ? 1 : 0;
    }
    return on && g_bc.state >= 0;
}

int vk_bc_gpu_can_decode(uint8_t dec, uint32_t w, uint32_t h, uint32_t z, uint8_t dbpp) {
    if (!vk_bc_gpu_enabled()) return 0;
    if (!w || !h || !z || !dbpp) return 0;
    // Supported modes: 1=BC1_RGB, 2=BC1_RGBA, 3=BC2, 4=BC3, 5=BC4_U, 6=BC4_S, 7=BC5_U, 8=BC5_S, 11=BC7.
    // BC6H (9/10) stays on CPU fallback.
    if (!((dec >= 1 && dec <= 8) || dec == 11)) return 0;
    // Require 4-byte-aligned output rows so every compute thread writes aligned uint32s with zero contention.
    if (((size_t)w * dbpp) & 3u) return 0;
    // Small mips (< 256 pixels, e.g. 1x1..8x8) decode inline on CPU in <2 us without dispatch overhead.
    if ((uint64_t)w * h * z < 256ull) return 0;
    return 1;
}

static int bc_alloc_dst(VkDeviceSize want) {
    VkDeviceSize sz = want < BC_GPU_DST_INIT ? BC_GPU_DST_INIT : ((want + 0xfffffull) & ~0xfffffull);
    VkBuffer nb = VK_NULL_HANDLE;
    VkDeviceMemory nm = VK_NULL_HANDLE;
    VkBufferCreateInfo bi = {
        VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, NULL, 0, sz,
        VK_BUFFER_USAGE_STORAGE_BUFFER_BIT | VK_BUFFER_USAGE_TRANSFER_SRC_BIT,
        VK_SHARING_MODE_EXCLUSIVE, 0, NULL
    };
    if (vkCreateBuffer(V.dev, &bi, NULL, &nb)) return 0;
    VkMemoryRequirements req;
    vkGetBufferMemoryRequirements(V.dev, nb, &req);
    uint32_t mt = vk_mem_type(req.memoryTypeBits, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT, 0);
    if (mt == UINT32_MAX) mt = vk_mem_type(req.memoryTypeBits, 0, 0);
    if (mt == UINT32_MAX) { vkDestroyBuffer(V.dev, nb, NULL); return 0; }
    VkMemoryAllocateInfo ai = {VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, NULL, req.size, mt};
    if (vkAllocateMemory(V.dev, &ai, NULL, &nm) || vkBindBufferMemory(V.dev, nb, nm, 0)) {
        if (nm) vkFreeMemory(V.dev, nm, NULL);
        vkDestroyBuffer(V.dev, nb, NULL);
        return 0;
    }
    if (g_bc.dst_buf) vk_defer_free_buffer(g_bc.dst_buf, g_bc.dst_mem);
    g_bc.dst_buf = nb;
    g_bc.dst_mem = nm;
    g_bc.dst_cap = sz;
    g_bc.dst_off = 0;
    g_bc.ndsc = 0;
    return 1;
}

static int bc_init(void) {
    if (g_bc.state != 0) return g_bc.state > 0;
    VkDescriptorSetLayoutBinding bs[2] = {
        {0, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1, VK_SHADER_STAGE_COMPUTE_BIT, NULL},
        {1, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1, VK_SHADER_STAGE_COMPUTE_BIT, NULL},
    };
    VkDescriptorSetLayoutCreateInfo dli = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO, NULL, 0, 2, bs};
    if (vkCreateDescriptorSetLayout(V.dev, &dli, NULL, &g_bc.dsl)) goto fail;
    vk_dsl_register(g_bc.dsl, bs, 2);

    VkPushConstantRange pr = {VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(bc_gpu_pc_t)};
    VkPipelineLayoutCreateInfo pli = {VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO, NULL, 0, 1, &g_bc.dsl, 1, &pr};
    if (vkCreatePipelineLayout(V.dev, &pli, NULL, &g_bc.pl)) goto fail;

    VkShaderModule mod = VK_NULL_HANDLE;
    VkShaderModuleCreateInfo smi = {VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, NULL, 0, sizeof bc_dec_comp_spv, bc_dec_comp_spv};
    if (vkCreateShaderModule(V.dev, &smi, NULL, &mod)) goto fail;
    VkComputePipelineCreateInfo cpi = {
        VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO, NULL, 0,
        {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, NULL, 0, VK_SHADER_STAGE_COMPUTE_BIT, mod, "main", NULL},
        g_bc.pl, VK_NULL_HANDLE, -1
    };
    VkResult r = vkCreateComputePipelines(V.dev, V.pcache, 1, &cpi, NULL, &g_bc.pipe);
    vk_pipeline_cache_changed();
    vkDestroyShaderModule(V.dev, mod, NULL);
    if (r) goto fail;

    if (!bc_alloc_dst(BC_GPU_DST_INIT)) goto fail;
    g_bc.state = 1;
    VKLOG("BC GPU compute decoder active (%.0f MB device-local scratch, BC1/BC2/BC3/BC4/BC5/BC7)",
          (double)g_bc.dst_cap / (1024.0 * 1024.0));
    return 1;
fail:
    VKLOG("[RED] BC GPU compute decoder init failed: falling back to CPU BC decode");
    g_bc.state = -1;
    return 0;
}

static void bc_barrier_transfer_to_compute(VkCommandBuffer cb) {
    VkMemoryBarrier mb = {
        VK_STRUCTURE_TYPE_MEMORY_BARRIER, NULL,
        VK_ACCESS_TRANSFER_READ_BIT,
        VK_ACCESS_SHADER_WRITE_BIT
    };
    vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
                         0, 1, &mb, 0, NULL, 0, NULL);
}

static void bc_barrier_compute_to_transfer(VkCommandBuffer cb) {
    VkMemoryBarrier mb = {
        VK_STRUCTURE_TYPE_MEMORY_BARRIER, NULL,
        VK_ACCESS_SHADER_WRITE_BIT,
        VK_ACCESS_TRANSFER_READ_BIT
    };
    vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT,
                         0, 1, &mb, 0, NULL, 0, NULL);
}

static VkDescriptorSet bc_get_set(VkBuffer src_buf) {
    for (int i = 0; i < g_bc.ndsc; i++) {
        if (g_bc.dsc[i].src == src_buf && g_bc.dsc[i].dst == g_bc.dst_buf) return g_bc.dsc[i].set;
    }
    VkDescriptorSet set = vk_alloc_set(g_bc.dsl);
    VkDescriptorBufferInfo bi[2] = {
        {src_buf, 0, VK_WHOLE_SIZE},
        {g_bc.dst_buf, 0, VK_WHOLE_SIZE},
    };
    VkWriteDescriptorSet w[2] = {
        {VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, NULL, set, 0, 0, 1, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, NULL, &bi[0], NULL},
        {VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, NULL, set, 1, 0, 1, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, NULL, &bi[1], NULL},
    };
    vkUpdateDescriptorSets(V.dev, 2, w, 0, NULL);
    int slot = g_bc.ndsc < BC_GPU_DS_CACHE ? g_bc.ndsc++ : (BC_GPU_DS_CACHE - 1);
    g_bc.dsc[slot].src = src_buf;
    g_bc.dsc[slot].dst = g_bc.dst_buf;
    g_bc.dsc[slot].set = set;
    return set;
}

void vk_bc_batch_begin(vk_bc_batch_t *b, VkCommandBuffer cb, VkImage img, VkImageLayout layout) {
    b->n = 0;
    b->img = img;
    b->layout = layout;
    b->cb = cb;
}

void vk_bc_batch_flush(vk_bc_batch_t *b) {
    if (!b->n) return;
    bc_barrier_compute_to_transfer(b->cb);
    vkCmdCopyBufferToImage(b->cb, g_bc.dst_buf, b->img, b->layout, b->n, b->copies);
    b->n = 0;
}

int vk_bc_batch_add_at(vk_bc_batch_t *b, uint64_t cb_gen, VkBuffer src_buf, VkDeviceSize src_off,
                       uint8_t dec, uint32_t w, uint32_t h, uint32_t z, uint8_t dbpp,
                       VkImageAspectFlags aspect, uint32_t lv, uint32_t ly,
                       int32_t ox, int32_t oy, int32_t oz) {
    if ((src_off & 3u) != 0 || (src_off >> 2) > UINT32_MAX) return 0;
    if (!bc_init()) return 0;

    VkDeviceSize out_bytes = (VkDeviceSize)w * h * z * dbpp;
    VkDeviceSize aligned = (out_bytes + 15ull) & ~15ull;

    // On a new command buffer or generation, synchronize against prior CopyBufferToImage reads
    // before reusing dst_buf from offset 0, and drop the previous submission's descriptor set cache.
    if (b->cb != g_bc.last_cb || cb_gen != g_bc.last_gen) {
        if (g_bc.last_cb != VK_NULL_HANDLE) bc_barrier_transfer_to_compute(b->cb);
        g_bc.last_cb = b->cb;
        g_bc.last_gen = cb_gen;
        g_bc.dst_off = 0;
        g_bc.ndsc = 0;
    }

    if (b->n >= 128) vk_bc_batch_flush(b);

    if (aligned > g_bc.dst_cap) {
        vk_bc_batch_flush(b);
        if (!bc_alloc_dst(aligned)) return 0;
    } else if (g_bc.dst_off + aligned > g_bc.dst_cap) {
        vk_bc_batch_flush(b);
        bc_barrier_transfer_to_compute(b->cb);
        g_bc.dst_off = 0;
    }

    VkDeviceSize dst_off = g_bc.dst_off;
    g_bc.dst_off += aligned;

    uint32_t nx = (w + 3u) / 4u, ny = (h + 3u) / 4u;
    bc_gpu_pc_t pc = {
        w, h, z, nx,
        ny, (uint32_t)(src_off >> 2), (uint32_t)(dst_off >> 2), (uint32_t)dec
    };
    VkDescriptorSet set = bc_get_set(src_buf);
    vkCmdBindPipeline(b->cb, VK_PIPELINE_BIND_POINT_COMPUTE, g_bc.pipe);
    vkCmdBindDescriptorSets(b->cb, VK_PIPELINE_BIND_POINT_COMPUTE, g_bc.pl, 0, 1, &set, 0, NULL);
    vkCmdPushConstants(b->cb, g_bc.pl, VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof pc, &pc);
    vkCmdDispatch(b->cb, (nx + 7u) / 8u, (ny + 7u) / 8u, z);

    b->copies[b->n++] = (VkBufferImageCopy){
        dst_off, 0, 0,
        {aspect, lv, ly, 1},
        {ox, oy, oz},
        {w, h, z}
    };
    g_bc.slices_decoded++;
    g_bc.bytes_decoded += out_bytes;
    return 1;
}

int vk_bc_batch_add(vk_bc_batch_t *b, uint64_t up_gen, VkBuffer src_buf, VkDeviceSize src_off,
                    uint8_t dec, uint32_t w, uint32_t h, uint32_t z, uint8_t dbpp,
                    VkImageAspectFlags aspect, uint32_t lv, uint32_t ly) {
    return vk_bc_batch_add_at(b, up_gen, src_buf, src_off, dec, w, h, z, dbpp, aspect, lv, ly, 0, 0, 0);
}

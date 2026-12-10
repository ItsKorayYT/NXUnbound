// SPDX-License-Identifier: GPL-3.0-only
// Copyright (c) 2026 nx2android-mali contributors
// General-purpose Vulkan compute shader BC1/BC2/BC3/BC4/BC5/BC7 texture decoder for GPUs without native BC support.
#pragma once
#include "gfx_vk.h"

typedef struct {
    VkBufferImageCopy copies[128];
    uint32_t n;
    VkImage img;
    VkImageLayout layout;
    VkCommandBuffer cb;
} vk_bc_batch_t;

int vk_bc_gpu_enabled(void);
int vk_bc_gpu_can_decode(uint8_t dec, uint32_t w, uint32_t h, uint32_t z, uint8_t dbpp);
void vk_bc_batch_begin(vk_bc_batch_t *b, VkCommandBuffer cb, VkImage img, VkImageLayout layout);
int vk_bc_batch_add(vk_bc_batch_t *b, uint64_t up_gen, VkBuffer src_buf, VkDeviceSize src_off,
                    uint8_t dec, uint32_t w, uint32_t h, uint32_t z, uint8_t dbpp,
                    VkImageAspectFlags aspect, uint32_t lv, uint32_t ly);
int vk_bc_batch_add_at(vk_bc_batch_t *b, uint64_t cb_gen, VkBuffer src_buf, VkDeviceSize src_off,
                       uint8_t dec, uint32_t w, uint32_t h, uint32_t z, uint8_t dbpp,
                       VkImageAspectFlags aspect, uint32_t lv, uint32_t ly,
                       int32_t ox, int32_t oy, int32_t oz);
void vk_bc_batch_flush(vk_bc_batch_t *b);

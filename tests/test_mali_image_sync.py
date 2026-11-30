# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 nx2android-mali contributors
"""Check the Android image layout transitions and inter-pass graphics barrier scopes."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import csrc  # noqa: E402


class MaliImageSync(unittest.TestCase):
    def test_layout_transitions_and_graphics_barriers(self):
        compiler = shutil.which('cc') or shutil.which('clang')
        if not compiler:
            self.skipTest('a host C compiler is required')
        headers = Path(__file__).resolve().parents[1] / 'nxnative/dm/third_party/vulkan-headers/include'

        tex = csrc.read('nxnative/dm/android/gfx_vk_tex.c')
        core = csrc.read('nxnative/dm/android/gfx_vk_core.c')
        present = csrc.read('nxnative/dm/android/gfx_vk_present.c')
        descriptors = csrc.read('nxnative/dm/android/gfx_vk_exec_descriptors.inc')
        draws = csrc.read('nxnative/dm/android/gfx_vk_exec_draws.inc')
        functions = ''.join((
            csrc.function(tex, 'VkImageLayout vk_img_rest_layout('),
            csrc.function(descriptors, 'static VkImageLayout sampled_descriptor_layout('),
            csrc.function(draws, 'static unsigned feedback_layout_mask('),
            csrc.function(tex, 'void vk_img_transition('),
            csrc.function(core, 'void vk_img_barrier_all('),
            csrc.function(core, 'void vk_img_barrier_gfx('),
            csrc.function(present, 'static void acquire_target('),
        ))
        source = r'''
#define VK_NO_PROTOTYPES
#include <vulkan/vulkan_core.h>
#include <assert.h>
#include <stddef.h>

typedef struct { VkImage img; VkImageAspectFlags aspect; VkImageLayout layout; int opt_layout; } vkimg_t;
typedef struct { vkimg_t *im; } stimg_t;
static stimg_t P_att[9];
static struct { int has_gs; } V;
static VkImageMemoryBarrier image;
static VkMemoryBarrier memory;
static VkPipelineStageFlags before, after;
static unsigned image_count, memory_count;

static void vkCmdPipelineBarrier(VkCommandBuffer cb, VkPipelineStageFlags src, VkPipelineStageFlags dst,
        VkDependencyFlags flags, uint32_t nm, const VkMemoryBarrier *m, uint32_t nb,
        const VkBufferMemoryBarrier *b, uint32_t ni, const VkImageMemoryBarrier *i) {
    assert(cb && !flags && !nb && !b && nm + ni == 1);
    before = src;
    after = dst;
    if (ni) { image = *i; image_count++; }
    if (nm) { memory = *m; memory_count++; }
}

FUNCTIONS

int main(void) {
    VkCommandBuffer cb = (VkCommandBuffer)(uintptr_t)1;
    vkimg_t target = {(VkImage)(uintptr_t)2, VK_IMAGE_ASPECT_COLOR_BIT, VK_IMAGE_LAYOUT_UNDEFINED, 1};
    assert(vk_img_rest_layout(&target) == VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL);
    assert(vk_img_rest_layout(NULL) == VK_IMAGE_LAYOUT_GENERAL);
    vk_img_transition(cb, &target, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL);
    assert(image_count == 1 && !memory_count);
    assert(image.image == target.img && image.oldLayout == VK_IMAGE_LAYOUT_UNDEFINED);
    assert(image.newLayout == target.layout && image.srcAccessMask == 0 && image.dstAccessMask == VK_ACCESS_TRANSFER_WRITE_BIT);
    assert(before == VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT && after == VK_PIPELINE_STAGE_TRANSFER_BIT);
    assert(image.subresourceRange.aspectMask == VK_IMAGE_ASPECT_COLOR_BIT);
    assert(image.subresourceRange.levelCount == VK_REMAINING_MIP_LEVELS);
    assert(image.subresourceRange.layerCount == VK_REMAINING_ARRAY_LAYERS);
    assert(image.srcQueueFamilyIndex == VK_QUEUE_FAMILY_IGNORED && image.dstQueueFamilyIndex == VK_QUEUE_FAMILY_IGNORED);

    V.has_gs = 1;
    vk_img_transition(cb, &target, vk_img_rest_layout(&target));
    assert(image.srcAccessMask == VK_ACCESS_TRANSFER_WRITE_BIT && image.dstAccessMask == VK_ACCESS_SHADER_READ_BIT);
    assert(after & VK_PIPELINE_STAGE_VERTEX_SHADER_BIT);
    assert(after & VK_PIPELINE_STAGE_GEOMETRY_SHADER_BIT);
    assert(after & VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT);
    assert(after & VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT);
    vk_img_transition(cb, &target, vk_img_rest_layout(&target));
    assert(image_count == 2);

    vk_img_transition(cb, &target, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL);
    assert(before & VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT);
    assert(after == VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT);
    assert(image.dstAccessMask == (VK_ACCESS_COLOR_ATTACHMENT_READ_BIT | VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT));
    vk_img_transition(cb, &target, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL);
    assert(image.srcAccessMask == VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT && image.dstAccessMask == VK_ACCESS_TRANSFER_READ_BIT);
    vk_img_transition(cb, &target, vk_img_rest_layout(&target));
    assert(before == VK_PIPELINE_STAGE_TRANSFER_BIT && target.layout == VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL);

    vkimg_t depth = {(VkImage)(uintptr_t)3, VK_IMAGE_ASPECT_DEPTH_BIT | VK_IMAGE_ASPECT_STENCIL_BIT,
                    VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL, 1};
    P_att[0].im = &target;
    P_att[8].im = &depth;
    const stimg_t sampled[] = {{&depth}};
    assert(sampled_descriptor_layout(&depth) == VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL);
    assert(feedback_layout_mask(0, NULL) == 0);
    assert(feedback_layout_mask(1, sampled) == (1u << 8));
    assert(feedback_layout_mask(33, NULL) == (1u | (1u << 8)));
    vk_img_transition(cb, &depth, vk_img_rest_layout(&depth));
    assert(image.subresourceRange.aspectMask == depth.aspect);
    assert(before == (VK_PIPELINE_STAGE_EARLY_FRAGMENT_TESTS_BIT | VK_PIPELINE_STAGE_LATE_FRAGMENT_TESTS_BIT));
    assert(image.srcAccessMask == VK_ACCESS_DEPTH_STENCIL_ATTACHMENT_WRITE_BIT);
    target.opt_layout = 0;
    vk_img_transition(cb, &target, vk_img_rest_layout(&target));
    assert(sampled_descriptor_layout(&target) == VK_IMAGE_LAYOUT_GENERAL);
    assert(feedback_layout_mask(33, NULL) == (1u << 8));

    vk_img_barrier_gfx(cb, 0);
    assert(memory_count == 1 && !(before & VK_PIPELINE_STAGE_VERTEX_SHADER_BIT));
    assert(after & VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT);
    assert(!(after & (VK_PIPELINE_STAGE_VERTEX_SHADER_BIT | VK_PIPELINE_STAGE_ALL_COMMANDS_BIT)));
    assert(memory.srcAccessMask == (VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT | VK_ACCESS_DEPTH_STENCIL_ATTACHMENT_WRITE_BIT));
    assert(memory.dstAccessMask & VK_ACCESS_SHADER_READ_BIT);
    assert(memory.dstAccessMask & VK_ACCESS_DEPTH_STENCIL_ATTACHMENT_READ_BIT);
    vk_img_barrier_gfx(cb, 1);
    assert(before & VK_PIPELINE_STAGE_VERTEX_SHADER_BIT);
    assert(before & VK_PIPELINE_STAGE_GEOMETRY_SHADER_BIT);
    V.has_gs = 0;
    vk_img_barrier_gfx(cb, 1);
    assert(!(before & VK_PIPELINE_STAGE_GEOMETRY_SHADER_BIT));
    vk_img_barrier_all(cb);
    assert(memory_count == 4 && before == VK_PIPELINE_STAGE_ALL_COMMANDS_BIT && after == before);
    assert(memory.srcAccessMask & VK_ACCESS_MEMORY_WRITE_BIT);
    assert(memory.dstAccessMask & VK_ACCESS_MEMORY_READ_BIT);

    acquire_target(cb, target.img, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL);
    assert(before == VK_PIPELINE_STAGE_TRANSFER_BIT && after == before);
    assert(image.oldLayout == VK_IMAGE_LAYOUT_UNDEFINED && image.srcAccessMask == 0);
    assert(image.dstAccessMask == VK_ACCESS_TRANSFER_WRITE_BIT && image.image == target.img);
    acquire_target(cb, target.img, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL);
    assert(before == VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT && after == before);
    assert(image.newLayout == VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL);
    assert(image.dstAccessMask == VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT);
}
'''.replace('FUNCTIONS', functions)
        with tempfile.TemporaryDirectory(prefix='nx2a-mali-image-sync-') as tmp:
            c, exe = Path(tmp) / 'check.c', Path(tmp) / 'check'
            c.write_text(source, encoding='utf-8')
            subprocess.run([compiler, '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-I', str(headers),
                            str(c), '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True, timeout=15)

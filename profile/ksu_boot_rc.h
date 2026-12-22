/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _LINUX_KSU_BOOT_RC_H
#define _LINUX_KSU_BOOT_RC_H

#include <linux/types.h>

#ifdef CONFIG_KSU
void ksu_boot_prepare_init_read(unsigned int fd);
void ksu_boot_adjust_init_stat(unsigned int fd, loff_t *size);
#else
static inline void ksu_boot_prepare_init_read(unsigned int fd) { }
static inline void ksu_boot_adjust_init_stat(unsigned int fd, loff_t *size) { }
#endif

#endif

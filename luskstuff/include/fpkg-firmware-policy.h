#ifndef KSTUFF_FPKG_FIRMWARE_POLICY_H
#define KSTUFF_FPKG_FIRMWARE_POLICY_H

#include <stdint.h>

/* This branch targets the PS5 14.xx firmware line (14.00 through 14.99).
 * Seven builds have exact profiles: 14.00, 14.10, 14.20, 14.22, 14.23,
 * 14.40 and 14.42. Any other 14.xx build uses the newest exact profile at
 * or below its version. All supported 14.xx profiles use the alias-L2/DMA
 * A53 bootstrap; the old WRITE_MEMORY and far-write apertures are no
 * longer needed. */
#define KSTUFF_FPKG_MAX_FIRMWARE 0x14FFU

/* Map a short firmware code (for example 0x1423) to the newest exact
 * 14.xx profile at or below it. Returns 0 outside the 14.xx line. */
static inline uint32_t kstuff_fw_14xx_profile(uint32_t firmware)
{
    if (firmware < 0x1400U || firmware > 0x14FFU)
        return 0;
    if (firmware >= 0x1442U)
        return 0x1442U;
    if (firmware >= 0x1440U)
        return 0x1440U;
    if (firmware >= 0x1423U)
        return 0x1423U;
    if (firmware >= 0x1422U)
        return 0x1422U;
    if (firmware >= 0x1420U)
        return 0x1420U;
    if (firmware >= 0x1410U)
        return 0x1410U;
    return 0x1400U;
}

#endif

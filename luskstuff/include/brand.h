#ifndef KSTUFF_BRAND_H
#define KSTUFF_BRAND_H

/*
 * Name and texts of this LU'skstuff build.
 *
 * Change the strings here, then build again.
 * The ELF file name is set with ELF in the Makefile.
 */

/* Name and version shown in the start notification. */
#define KSTUFF_FR_NAME "LU'skstuff"
#define KSTUFF_FR_VERSION "0.1.7"

/* Process name set by the payload (shown by the ELF loader and in logs). */
#define KSTUFF_FR_PROC_NAME KSTUFF_FR_NAME ".elf"

/* P3 log file written on the PS5 (same lines as the kernel log). */
#define KSTUFF_FR_P3_LOG "/data/" KSTUFF_FR_NAME "_p3.log"

/*
 * Start notification. It is a printf format: the three arguments are the
 * firmware major version (%x), the firmware minor version (%02x) and the
 * console type string (%s). Keep the notification under 1024 bytes.
 * Keep the text at or under 190 characters so the prebuilt dist ELF can
 * hold the same message (it has no room to grow the string).
 */
#define KSTUFF_FR_WELCOME \
    KSTUFF_FR_NAME " " KSTUFF_FR_VERSION " by Elkaister\n" \
    "PS5 FW %x.%02x (%s)\n" \
    "Inspired by Fenix ElKerninoStuff"

#endif

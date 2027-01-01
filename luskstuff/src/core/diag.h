#pragma once
#include <unistd.h>

/* KSTUFF_DIAG_SLOW=1 pauses after each load marker so klog can flush it
 * before a possible panic. Default is 0 so core_main() finishes promptly
 * instead of sleeping ~7 s mid-IDT/ShellCore setup while an autoloader
 * (e.g. Payload Manager !3000) starts subsequent payloads. */
#if KSTUFF_DIAG_SLOW
#define diag_settle(us) usleep(us)
#else
#define diag_settle(us) ((void)0)
#endif

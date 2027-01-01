#pragma once

/*
 * The PS5 stores an FPKG's fake license while installing it, which only works
 * with kstuff loaded.  An FPKG installed without kstuff can still start, but
 * its license is missing, so DLC stays locked and an updated game can fail.
 * This adds the missing licenses from the installed app.pkg, patch.pkg and
 * ac.pkg files on the internal drive and on external drives; existing
 * entries and packages that are not FPKGs are left alone. A missing or
 * broken fake license store or index is rebuilt from the package. When the
 * package has no readable fake licence but is known to use one, a debug
 * licence is built from the package content ID. Returns the number of
 * licenses added or repaired.
 */
unsigned fpkg_license_repair(void);

/*
 * Checks installed fake bases for update packages that are not fake FPKGs
 * (usually official Sony updates). Logs and notifies each title once; does
 * not delete or change an update. Returns the number of such titles.
 */
unsigned fpkg_update_audit(void);

/*
 * Starts a background thread that rechecks installed packages a few seconds
 * after package folders (internal and external) or app.db change. It reruns
 * fpkg_license_repair() and fpkg_update_audit() so a new fake update or DLC
 * on any drive gets a missing licence without loading kstuff again. Returns
 * 0 on success, -1 if the thread could not start.
 */
int fpkg_update_watch_start(void);

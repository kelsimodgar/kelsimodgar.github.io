#ifndef PS5TORRENT_LOG_H
#define PS5TORRENT_LOG_H

#include <stdarg.h>

void log_init(const char *path);
void log_close(void);
void log_printf(const char *fmt, ...);

#endif /* PS5TORRENT_LOG_H */

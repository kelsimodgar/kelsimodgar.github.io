#include "log.h"
#include "platform.h"
#include <pthread.h>
#include <time.h>

static pthread_mutex_t g_log_lock = PTHREAD_MUTEX_INITIALIZER;
static FILE *g_log_file = NULL;

void log_init(const char *path)
{
    pthread_mutex_lock(&g_log_lock);
    if (g_log_file) {
        fclose(g_log_file);
        g_log_file = NULL;
    }
    if (path && path[0]) {
        g_log_file = fopen(path, "a");
    }
    pthread_mutex_unlock(&g_log_lock);
}

void log_close(void)
{
    pthread_mutex_lock(&g_log_lock);
    if (g_log_file) {
        fflush(g_log_file);
        fclose(g_log_file);
        g_log_file = NULL;
    }
    pthread_mutex_unlock(&g_log_lock);
}

void log_printf(const char *fmt, ...)
{
    char msg[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof(msg), fmt, ap);
    va_end(ap);

    pthread_mutex_lock(&g_log_lock);
    if (g_log_file) {
        time_t now = time(NULL);
        struct tm tmv;
#ifdef _WIN32
        struct tm *lt = localtime(&now);
        if (lt) tmv = *lt;
        else memset(&tmv, 0, sizeof(tmv));
#else
        localtime_r(&now, &tmv);
#endif
        fprintf(g_log_file, "[%02d:%02d:%02d] %s\n",
                tmv.tm_hour, tmv.tm_min, tmv.tm_sec, msg);
        fflush(g_log_file);
    }
#ifndef PS5TORRENT_QUIET
    fprintf(stderr, "%s\n", msg);
    fflush(stderr);
#endif
    pthread_mutex_unlock(&g_log_lock);
}

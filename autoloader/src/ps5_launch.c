#include "ps5_launch.h"
#include "net_utils.h"
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#ifdef __PROSPERO__

#include <unistd.h>
#include <fcntl.h>

extern int sceUserServiceInitialize(void *);
extern void sceUserServiceTerminate(void);
extern int sceSystemServiceLaunchWebBrowser(const char *uri, void *reserved);
extern int sceKernelSendNotificationRequest(int, void *, size_t, int);

#define ETAHEN_COMMAND_PORT 9028
#define ETAHEN_COMMAND_MAGIC ((int32_t)0xDEADBEEF)
#define ETAHEN_JAILBREAK_COMMAND 5
#define ETAHEN_PENDING_RESULT (-1337)

typedef struct {
    int32_t magic;
    int32_t command;
    int32_t pid;
    int32_t result;
    char message1[0x500];
    char message2[0x500];
} etahen_command_t;

_Static_assert(sizeof(etahen_command_t) == 0xA10, "etaHEN command layout changed");

static void request_marker_file(const char *name, const char *body)
{
    char path[256], tmp[300];
    snprintf(path, sizeof(path), "/download0/%s", name);
    snprintf(tmp, sizeof(tmp), "/download0/%s.tmp.%d", name, (int)getpid());
    int fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd < 0) return;
    size_t len = strlen(body);
    ssize_t written = write(fd, body, len);
    close(fd);
    if (written != (ssize_t)len) {
        unlink(tmp);
        return;
    }
    if (rename(tmp, path) != 0) unlink(tmp);
}

static int request_etahen_tcp(void)
{
    uint32_t loop = 0;
    if (net_resolve("127.0.0.1", &loop) != 0) return -1;
    net_sock_t sock = net_tcp_connect_timeout(loop, ETAHEN_COMMAND_PORT, 700);
    if (sock < 0) return -1;
    net_set_timeout_ms(sock, 1200);
    etahen_command_t cmd;
    memset(&cmd, 0, sizeof(cmd));
    cmd.magic = ETAHEN_COMMAND_MAGIC;
    cmd.command = ETAHEN_JAILBREAK_COMMAND;
    cmd.pid = (int32_t)getpid();
    cmd.result = ETAHEN_PENDING_RESULT;
    int ok = -1;
    if (net_send_all(sock, &cmd, sizeof(cmd)) == 0) {
        etahen_command_t reply;
        memset(&reply, 0, sizeof(reply));
        size_t got = 0;
        uint64_t deadline = net_now_ms() + 1500;
        while (got < sizeof(reply) && net_now_ms() < deadline) {
            int n = net_recv_blocking(sock, (unsigned char *)&reply + got, sizeof(reply) - got);
            if (n <= 0) break;
            got += (size_t)n;
            if (got >= 16) {
                if (reply.result == 0 || reply.result == ETAHEN_PENDING_RESULT) break;
            }
        }
        if (got >= 16 && (reply.result == 0 || reply.result == ETAHEN_PENDING_RESULT)) ok = 0;
    }
    net_close(sock);
    return ok;
}

void wkal_user_service_init(void)
{
    int rc = sceUserServiceInitialize(0);
    if (rc != 0) fprintf(stderr, "[wkal] sceUserServiceInitialize: 0x%x\n", (unsigned)rc);
}

void wkal_user_service_term(void)
{
    sceUserServiceTerminate();
}

int wkal_open_browser(const char *url)
{
    int rc = sceSystemServiceLaunchWebBrowser(url, 0);
    if (rc != 0) fprintf(stderr, "[wkal] sceSystemServiceLaunchWebBrowser: 0x%x\n", (unsigned)rc);
    return rc;
}

void wkal_send_notification(const char *fmt, ...)
{
    char msg[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof(msg), fmt, ap);
    va_end(ap);
    typedef struct {
        char reserved[45];
        char message[3075];
    } notify_t;
    notify_t req;
    memset(&req, 0, sizeof(req));
    snprintf(req.message, sizeof(req.message), "%s", msg);
    (void)sceKernelSendNotificationRequest(0, &req, sizeof(req), 0);
}

void wkal_request_app_jailbreak(void)
{
    /* Best effort: ask the HEN for app jailbreak (same request files and
     * legacy command as PS5Torrent / etaHEN tools). The local web server and
     * the browser launch work without it; this keeps the app unrestricted when
     * the console grants it. */
    if (getuid() == 0) return;
    char body[64];
    snprintf(body, sizeof(body), "{\"PID\":\"%d\"}", (int)getpid());
    request_marker_file("etahen_jailbreak", body);
    request_marker_file("onionhen_jailbreak", body);
    (void)request_etahen_tcp();
    for (int i = 0; i < 20 && getuid() != 0; i++) net_sleep_ms(100);
    fprintf(stderr, "[wkal] app jailbreak: uid=%d\n", (int)getuid());
}

#else /* host build */

void wkal_user_service_init(void) {}
void wkal_user_service_term(void) {}

int wkal_open_browser(const char *url)
{
    fprintf(stderr, "[host] open browser: %s\n", url);
    return 0;
}

void wkal_send_notification(const char *fmt, ...)
{
    char msg[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof(msg), fmt, ap);
    va_end(ap);
    fprintf(stderr, "[host] notify: %s\n", msg);
}

void wkal_request_app_jailbreak(void) {}

#endif

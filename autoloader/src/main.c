/*
 * WebKit Auto Loader for PS5 firmware 14.00 - 14.42.
 *
 * Starts a small web server on the console at http://127.0.0.1:12580/ and
 * opens the PS5 web browser at that address. The server sends the ElNino
 * WebKit jailbreak page built with the WebKit chain overlay (fast timing,
 * wider heap range checks, observer-table walk retry). The page starts the
 * jailbreak chain by itself as soon as the browser loads it.
 *
 * The page files are packed into the ELF (site_blob.S + site_index.h, made by
 * scripts/pack_web.py). Nothing needs the internet.
 */
#include "platform.h"
#include "http_server.h"
#include "net_utils.h"
#include "log.h"
#include "ps5_launch.h"
#include "site_index.h"
#include <signal.h>

#define HTTP_PORT 12580
#define APP_NAME "WebKit Auto Loader"
#define APP_VERSION "1.0.0"

static const char *const PAGE_URL = "http://127.0.0.1:12580/";

static volatile sig_atomic_t g_stop = 0;

extern const unsigned char site_blob[];
extern const unsigned char site_blob_end[];

static void on_signal(int sig)
{
    (void)sig;
    g_stop = 1;
}

static const site_file_t *find_site_file(const char *rel)
{
    for (unsigned int i = 0; i < site_file_count; i++) {
        if (strcmp(rel, site_files[i].path) == 0) return &site_files[i];
    }
    return NULL;
}

static void static_handler(const http_request_t *req, http_response_t *res, void *userdata)
{
    (void)userdata;
    if (strcmp(req->method, "GET") != 0) {
        http_response_text(res, 405, "text/plain; charset=utf-8", "Method not allowed");
        return;
    }
    const char *path = req->path;
    if (strcmp(path, "/") == 0 || path[0] == '\0') path = "/index.html";
    const char *rel = path[0] == '/' ? path + 1 : path;
    if (rel[0] == '\0' || strstr(rel, "..") != NULL) {
        http_response_text(res, 404, "text/plain; charset=utf-8", "Not found");
        return;
    }
    const site_file_t *file = find_site_file(rel);
    if (!file) {
        http_response_text(res, 404, "text/plain; charset=utf-8", "Not found");
        return;
    }
    if ((size_t)file->size > (size_t)(site_blob_end - site_blob)) {
        http_response_text(res, 500, "text/plain; charset=utf-8", "Bad page file");
        return;
    }
    res->status = 200;
    res->content_type = file->mime;
    res->body = site_blob + file->offset;
    res->body_len = file->size;
    res->owns_body = 0;
}

/* Registers one route for each top-level name of the packed page: the page
 * root, each top-level file (styles.css, ...) and each top-level folder
 * (/src/, /payloads/). New files in the page need no C change. */
static int register_routes(void)
{
    char prefixes[HTTP_MAX_ROUTE_COUNT][128];
    int count = 0;
    for (unsigned int i = 0; i < site_file_count; i++) {
        const char *path = site_files[i].path;
        if (strcmp(path, "index.html") == 0) continue;
        char prefix[128];
        const char *slash = strchr(path, '/');
        if (slash) {
            snprintf(prefix, sizeof(prefix), "/%.*s/", (int)(slash - path), path);
        } else {
            snprintf(prefix, sizeof(prefix), "/%s", path);
        }
        int seen = 0;
        for (int j = 0; j < count; j++) {
            if (strcmp(prefixes[j], prefix) == 0) { seen = 1; break; }
        }
        if (seen) continue;
        if (count >= HTTP_MAX_ROUTE_COUNT) return -1;
        if (http_server_route(prefix, static_handler, NULL) != 0) return -1;
        snprintf(prefixes[count], sizeof(prefixes[count]), "%s", prefix);
        count++;
    }
    return 0;
}

int main(void)
{
#ifdef SIGPIPE
    signal(SIGPIPE, SIG_IGN);
#endif
    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);

    if (net_init() != 0) {
        fprintf(stderr, "%s: network init failed\n", APP_NAME);
        return 1;
    }
    wkal_request_app_jailbreak();
    log_init(NULL);
    log_printf("%s %s starting", APP_NAME, APP_VERSION);

    char err[256];
    if (http_server_init(HTTP_PORT, err, sizeof(err)) != 0) {
        log_printf("HTTP server failed: %s", err);
        wkal_send_notification("%s could not open port %u.", APP_NAME, (unsigned)HTTP_PORT);
        log_close();
        net_cleanup();
        return 1;
    }
    if (http_server_route("/", static_handler, NULL) != 0) {
        log_printf("Cannot route the page root");
        return 1;
    }
    if (register_routes() != 0) {
        log_printf("Cannot route the page files");
        wkal_send_notification("%s could not start the web server.", APP_NAME);
        return 1;
    }

    wkal_user_service_init();
    log_printf("Page server ready on %s (%u files, %u bytes)", PAGE_URL, site_file_count,
               (unsigned)(site_blob_end - site_blob));
    if (wkal_open_browser(PAGE_URL) != 0) {
        wkal_send_notification("%s: open %s in the browser by hand.", APP_NAME, PAGE_URL);
    } else {
        wkal_send_notification("%s is loading the jailbreak page.", APP_NAME);
    }

    while (!g_stop) {
        http_server_poll(100);
    }

    log_printf("Shutting down");
    http_server_stop();
    wkal_user_service_term();
    log_close();
    net_cleanup();
    return 0;
}

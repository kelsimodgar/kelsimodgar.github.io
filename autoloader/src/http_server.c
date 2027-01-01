#include "http_server.h"
#include "net_utils.h"
#include "log.h"
#include <stdarg.h>

#ifndef _WIN32
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#endif

#define HTTP_MAX_HEADER 32768
#define HTTP_MAX_ROUTES HTTP_MAX_ROUTE_COUNT
#define HTTP_MAX_CLIENTS_PER_POLL 4

typedef struct {
    char prefix[128];
    http_handler_fn fn;
    void *userdata;
} route_t;

static route_t g_routes[HTTP_MAX_ROUTES];
static int g_route_count = 0;
static net_sock_t g_listen_sock = NET_SOCK_INVALID;
static char g_local_ip[64] = "";

void http_response_init(http_response_t *res)
{
    memset(res, 0, sizeof(*res));
    res->status = 200;
    res->content_type = "text/plain; charset=utf-8";
}

void http_response_take(http_response_t *res, int status, const char *content_type, char *body, size_t len)
{
    if (res->owns_body) free((void *)res->body);
    res->status = status;
    res->content_type = content_type ? content_type : "application/octet-stream";
    res->body = (const unsigned char *)body;
    res->body_len = len;
    res->owns_body = 1;
}

void http_response_text(http_response_t *res, int status, const char *content_type, const char *fmt, ...)
{
    char stack_buf[1024];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(stack_buf, sizeof(stack_buf), fmt, ap);
    va_end(ap);
    if (n < 0) n = 0;
    size_t len = (size_t)n;
    char *out = (char *)malloc(len + 1);
    if (!out) {
        if (res->owns_body) free((void *)res->body);
        res->status = 500;
        res->content_type = "text/plain; charset=utf-8";
        res->body = (const unsigned char *)"Out of memory";
        res->body_len = strlen("Out of memory");
        res->owns_body = 0;
        return;
    }
    if (len < sizeof(stack_buf)) {
        memcpy(out, stack_buf, len + 1);
    } else {
        va_start(ap, fmt);
        vsnprintf(out, len + 1, fmt, ap);
        va_end(ap);
    }
    http_response_take(res, status, content_type, out, len);
}

void http_response_json(http_response_t *res, int status, const char *fmt, ...)
{
    char stack_buf[2048];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(stack_buf, sizeof(stack_buf), fmt, ap);
    va_end(ap);
    if (n < 0) n = 0;
    size_t len = (size_t)n;
    char *out = (char *)malloc(len + 1);
    if (!out) {
        http_response_text(res, 500, "application/json", "{\"ok\":false,\"error\":\"Out of memory\"}");
        return;
    }
    if (len < sizeof(stack_buf)) {
        memcpy(out, stack_buf, len + 1);
    } else {
        va_start(ap, fmt);
        vsnprintf(out, len + 1, fmt, ap);
        va_end(ap);
    }
    http_response_take(res, status, "application/json", out, len);
}

const char *http_server_local_ip(void)
{
    return g_local_ip;
}

int http_server_route(const char *prefix, http_handler_fn fn, void *userdata)
{
    if (!prefix || !fn || g_route_count >= HTTP_MAX_ROUTES) return -1;
    if (strlen(prefix) >= sizeof(g_routes[0].prefix)) return -1;
    route_t *r = &g_routes[g_route_count++];
    snprintf(r->prefix, sizeof(r->prefix), "%s", prefix);
    r->fn = fn;
    r->userdata = userdata;
    return 0;
}

int http_server_init(uint16_t port, char *err, size_t err_len)
{
    if (err && err_len) err[0] = '\0';
    g_listen_sock = net_tcp_listen(port, 16);
    if (g_listen_sock < 0) {
        if (err && err_len) snprintf(err, err_len, "Cannot listen on port %u (already in use?)", (unsigned)port);
        return -1;
    }
    return 0;
}

void http_server_stop(void)
{
    if (g_listen_sock >= 0) {
        net_close(g_listen_sock);
        g_listen_sock = NET_SOCK_INVALID;
    }
}

static int ci_find(const char *hay, const char *needle)
{
    size_t nlen = strlen(needle);
    if (nlen == 0) return 0;
    for (const char *p = hay; *p; p++) {
        size_t i = 0;
        while (i < nlen && p[i] &&
               tolower((unsigned char)p[i]) == tolower((unsigned char)needle[i])) i++;
        if (i == nlen) return (int)(p - hay);
    }
    return -1;
}

static const unsigned char *find_bytes(const unsigned char *hay, size_t hay_len,
                                       const unsigned char *needle, size_t needle_len,
                                       size_t start, size_t *pos_out)
{
    if (needle_len == 0 || hay_len < needle_len) return NULL;
    size_t limit = hay_len - needle_len;
    for (size_t i = start; i <= limit; i++) {
        if (hay[i] == needle[0] && memcmp(hay + i, needle, needle_len) == 0) {
            if (pos_out) *pos_out = i;
            return hay + i;
        }
    }
    return NULL;
}

static int url_decode(const char *in, char *out, size_t out_len, int plus_as_space)
{
    size_t o = 0;
    for (size_t i = 0; in[i]; i++) {
        char c = in[i];
        if (c == '%') {
            if (!isxdigit((unsigned char)in[i + 1]) || !isxdigit((unsigned char)in[i + 2])) return -1;
            char hex[3] = {in[i + 1], in[i + 2], '\0'};
            unsigned v = (unsigned)strtoul(hex, NULL, 16);
            if (v == 0) return -1;
            c = (char)v;
            i += 2;
        } else if (c == '+' && plus_as_space) {
            c = ' ';
        }
        if (o + 1 >= out_len) return -1;
        out[o++] = c;
    }
    out[o] = '\0';
    return 0;
}

static const char *status_text(int status)
{
    switch (status) {
    case 200: return "OK";
    case 204: return "No Content";
    case 400: return "Bad Request";
    case 403: return "Forbidden";
    case 404: return "Not Found";
    case 405: return "Method Not Allowed";
    case 409: return "Conflict";
    case 413: return "Payload Too Large";
    case 431: return "Request Header Fields Too Large";
    case 500: return "Internal Server Error";
    case 503: return "Service Unavailable";
    default: return "OK";
    }
}

static void send_simple_error(net_sock_t client, int status, const char *msg)
{
    char body[512];
    snprintf(body, sizeof(body), "{\"ok\":false,\"error\":\"%s\"}", msg ? msg : "Error");
    char hdr[1024];
    int n = snprintf(hdr, sizeof(hdr),
        "HTTP/1.1 %d %s\r\nContent-Type: application/json\r\nContent-Length: %zu\r\n"
        "Cache-Control: no-store\r\nConnection: close\r\n\r\n",
        status, status_text(status), strlen(body));
    if (n > 0) {
        net_send_all(client, hdr, (size_t)n);
        net_send_all(client, body, strlen(body));
    }
}

static void record_local_ip(net_sock_t client)
{
    struct sockaddr_in sin;
#ifdef _WIN32
    int slen = sizeof(sin);
#else
    socklen_t slen = sizeof(sin);
#endif
    memset(&sin, 0, sizeof(sin));
    if (getsockname(PLAT_SOCKET(client), (struct sockaddr *)&sin, &slen) == 0) {
        char ip[64];
        if (inet_ntop(AF_INET, &sin.sin_addr, ip, sizeof(ip))) {
            snprintf(g_local_ip, sizeof(g_local_ip), "%s", ip);
        }
    }
}

static void handle_client(net_sock_t client)
{
    net_set_timeout_ms(client, 10000);
    record_local_ip(client);

    unsigned char raw[HTTP_MAX_HEADER];
    size_t raw_len = 0;
    size_t header_end = 0;
    int have_header = 0;
    while (raw_len < sizeof(raw) - 1) {
        int n = net_recv_blocking(client, raw + raw_len, sizeof(raw) - 1 - raw_len);
        if (n <= 0) break;
        raw_len += (size_t)n;
        raw[raw_len] = '\0';
        for (size_t i = 0; i + 3 < raw_len; i++) {
            if (raw[i] == '\r' && raw[i + 1] == '\n' && raw[i + 2] == '\r' && raw[i + 3] == '\n') {
                header_end = i + 4;
                have_header = 1;
                break;
            }
        }
        if (have_header) break;
    }
    if (!have_header) {
        send_simple_error(client, raw_len >= sizeof(raw) - 1 ? 431 : 400, "Bad HTTP request");
        return;
    }

    char *hdr = (char *)malloc(header_end + 1);
    if (!hdr) {
        send_simple_error(client, 500, "Out of memory");
        return;
    }
    memcpy(hdr, raw, header_end);
    hdr[header_end] = '\0';

    http_request_t req;
    memset(&req, 0, sizeof(req));
    char target[1024] = "";
    char version[16] = "";
    char *save = NULL;
    char *line = strtok_r(hdr, "\r\n", &save);
    int bad = 0;
    if (!line || sscanf(line, "%7s %1023s %15s", req.method, target, version) < 2) {
        bad = 1;
    }
    int content_length = 0;
    size_t body_len = 0;
    int chunked = 0;
    if (!bad) {
        if (strcmp(req.method, "GET") != 0 && strcmp(req.method, "POST") != 0) {
            send_simple_error(client, 405, "Method not allowed");
            free(hdr);
            return;
        }
        if (target[0] != '/') {
            send_simple_error(client, 400, "Bad request target");
            free(hdr);
            return;
        }
        char *q = strchr(target, '?');
        char query_raw[1024] = "";
        if (q) {
            *q = '\0';
            snprintf(query_raw, sizeof(query_raw), "%s", q + 1);
        }
        if (url_decode(target, req.path, sizeof(req.path), 0) != 0 ||
            url_decode(query_raw, req.query, sizeof(req.query), 1) != 0) {
            send_simple_error(client, 400, "Bad URL encoding");
            free(hdr);
            return;
        }
        while ((line = strtok_r(NULL, "\r\n", &save)) != NULL) {
            char *colon = strchr(line, ':');
            if (!colon) continue;
            *colon = '\0';
            char *name = line;
            char *value = colon + 1;
            while (*value == ' ' || *value == '\t') value++;
            size_t vl = strlen(value);
            while (vl > 0 && (value[vl - 1] == ' ' || value[vl - 1] == '\t')) value[--vl] = '\0';
            if (strcasecmp(name, "Content-Length") == 0) {
                char *endp = NULL;
                long long v = strtoll(value, &endp, 10);
                if (!endp || *endp != '\0' || v < 0 || v > HTTP_MAX_BODY) {
                    send_simple_error(client, v > HTTP_MAX_BODY ? 413 : 400, "Bad Content-Length");
                    free(hdr);
                    return;
                }
                content_length = (int)v;
            } else if (strcasecmp(name, "Content-Type") == 0) {
                snprintf(req.content_type, sizeof(req.content_type), "%s", value);
            } else if (strcasecmp(name, "Transfer-Encoding") == 0) {
                if (ci_find(value, "chunked") >= 0) chunked = 1;
            }
        }
        if (chunked) {
            send_simple_error(client, 400, "Chunked uploads are not supported");
            free(hdr);
            return;
        }
        body_len = (size_t)content_length;
        if (body_len > 0) {
            unsigned char *body = (unsigned char *)malloc(body_len);
            if (!body) {
                send_simple_error(client, 500, "Out of memory");
                free(hdr);
                return;
            }
            size_t have = raw_len - header_end;
            if (have > body_len) have = body_len;
            memcpy(body, raw + header_end, have);
            size_t got = have;
            while (got < body_len) {
                int n = net_recv_blocking(client, body + got, body_len - got);
                if (n <= 0) {
                    free(body);
                    free(hdr);
                    send_simple_error(client, 400, "Upload was cut short");
                    return;
                }
                got += (size_t)n;
            }
            req.body = body;
            req.body_len = body_len;
        }
    }
    free(hdr);
    if (bad) {
        send_simple_error(client, 400, "Bad HTTP request");
        return;
    }

    http_response_t res;
    http_response_init(&res);
    int matched = 0;
    for (int i = 0; i < g_route_count; i++) {
        const route_t *r = &g_routes[i];
        size_t plen = strlen(r->prefix);
        if (strcmp(r->prefix, "/") == 0) {
            if (strcmp(req.path, "/") == 0 || strcmp(req.path, "/index.html") == 0) {
                r->fn(&req, &res, r->userdata);
                matched = 1;
                break;
            }
            continue;
        }
        if (strncmp(req.path, r->prefix, plen) == 0 &&
            (req.path[plen] == '\0' || req.path[plen] == '/' || r->prefix[plen - 1] == '/')) {
            r->fn(&req, &res, r->userdata);
            matched = 1;
            break;
        }
    }
    if (!matched) {
        http_response_json(&res, 404, "{\"ok\":false,\"error\":\"Not found\"}");
    }
    if (res.status <= 0) res.status = 200;
    char header[1536];
    int hn = snprintf(header, sizeof(header),
        "HTTP/1.1 %d %s\r\nContent-Type: %s\r\nContent-Length: %zu\r\n"
        "Cache-Control: no-store\r\nConnection: close\r\nX-Content-Type-Options: nosniff\r\n%s\r\n",
        res.status, status_text(res.status),
        res.content_type ? res.content_type : "application/octet-stream",
        res.body_len, res.extra_headers);
    if (hn > 0) {
        int ok = net_send_all(client, header, (size_t)hn) == 0;
        if (ok && res.body_len > 0 && res.body) {
            net_send_all(client, res.body, res.body_len);
        }
    }
    if (res.owns_body) free((void *)res.body);
    free((void *)req.body);
}

int http_server_poll(int timeout_ms)
{
    if (g_listen_sock < 0) return 0;
    int ready = net_wait_readable(g_listen_sock, timeout_ms);
    if (ready <= 0) return 0;
    int handled = 0;
    for (int i = 0; i < HTTP_MAX_CLIENTS_PER_POLL; i++) {
        net_sock_t client = net_accept_nb(g_listen_sock);
        if (client == NET_WOULDBLOCK) break;
        if (client < 0) break;
        handle_client(client);
        net_close(client);
        handled++;
    }
    return handled;
}

/* ---- multipart/form-data ---- */

static int extract_disposition_param(const char *value, const char *param, char *out, size_t out_len)
{
    if (out_len) out[0] = '\0';
    const char *p = value;
    size_t plen = strlen(param);
    while ((p = strchr(p, ';')) != NULL) {
        p++;
        while (*p == ' ' || *p == '\t') p++;
        if (strncasecmp(p, param, plen) == 0 && (p[plen] == '=' || p[plen] == ' ')) {
            p += plen;
            while (*p == ' ' || *p == '\t') p++;
            if (*p != '=') continue;
            p++;
            while (*p == ' ' || *p == '\t') p++;
            size_t o = 0;
            if (*p == '"') {
                p++;
                while (*p && *p != '"') {
                    if (*p == '\\' && p[1]) p++;
                    if (o + 1 < out_len) out[o++] = *p;
                    p++;
                }
            } else {
                while (*p && *p != ';' && *p != '\r' && *p != '\n') {
                    if (o + 1 < out_len) out[o++] = *p;
                    p++;
                }
                while (o > 0 && (out[o - 1] == ' ' || out[o - 1] == '\t')) o--;
            }
            out[o] = '\0';
            return 0;
        }
    }
    return -1;
}

static int parse_multipart_boundary(const char *content_type, char *boundary, size_t boundary_len)
{
    if (!content_type || strncasecmp(content_type, "multipart/form-data", 19) != 0) return -1;
    const char *p = content_type;
    const char *found = NULL;
    while ((p = strchr(p, ';')) != NULL) {
        p++;
        while (*p == ' ' || *p == '\t') p++;
        if (strncasecmp(p, "boundary", 8) == 0) {
            const char *q = p + 8;
            while (*q == ' ' || *q == '\t') q++;
            if (*q == '=') {
                found = q + 1;
                break;
            }
        }
    }
    if (!found) return -1;
    while (*found == ' ' || *found == '\t') found++;
    size_t o = 0;
    if (*found == '"') {
        found++;
        while (*found && *found != '"') {
            if (o + 1 >= boundary_len) return -1;
            boundary[o++] = *found++;
        }
        if (*found != '"') return -1;
    } else {
        while (*found && *found != ';' && *found != ' ' && *found != '\t' && *found != '\r') {
            if (o + 1 >= boundary_len) return -1;
            boundary[o++] = *found++;
        }
    }
    boundary[o] = '\0';
    return o > 0 && o <= 70 ? 0 : -1;
}

int http_multipart_get(const char *content_type, const unsigned char *body, size_t body_len,
                       const char *field_name, const unsigned char **data, size_t *data_len,
                       char *filename, size_t filename_len)
{
    if (data) *data = NULL;
    if (data_len) *data_len = 0;
    if (filename && filename_len) filename[0] = '\0';
    if (!content_type || !body || !field_name) return -1;
    char boundary[80];
    if (parse_multipart_boundary(content_type, boundary, sizeof(boundary)) != 0) return -1;

    unsigned char delim[96];
    int dlen = snprintf((char *)delim, sizeof(delim), "--%s", boundary);
    if (dlen <= 2) return -1;
    unsigned char sep_needle[100];
    int slen = snprintf((char *)sep_needle, sizeof(sep_needle), "\r\n--%s", boundary);
    if (slen <= 4) return -1;

    size_t pos = 0;
    if (!find_bytes(body, body_len, delim, (size_t)dlen, 0, &pos)) return -1;
    pos += (size_t)dlen;

    for (int part = 0; part < 256; part++) {
        if (pos + 2 > body_len) return -1;
        if (body[pos] == '-' && body[pos + 1] == '-') return 0;
        if (body[pos] == '\r' && body[pos + 1] == '\n') pos += 2;
        else if (body[pos] == '\n') pos += 1;
        else return -1;

        size_t hdr_end = 0;
        if (!find_bytes(body, body_len, (const unsigned char *)"\r\n\r\n", 4, pos, &hdr_end)) return -1;
        size_t hdr_len = hdr_end - pos;
        if (hdr_len > 8192) return -1;
        char hdrs[8193];
        memcpy(hdrs, body + pos, hdr_len);
        hdrs[hdr_len] = '\0';

        char part_name[128] = "";
        char part_file[512] = "";
        int is_disposition = 0;
        char *hsave = NULL;
        for (char *hline = strtok_r(hdrs, "\r\n", &hsave); hline; hline = strtok_r(NULL, "\r\n", &hsave)) {
            if (strncasecmp(hline, "Content-Disposition:", 20) == 0) {
                is_disposition = 1;
                extract_disposition_param(hline + 20, "name", part_name, sizeof(part_name));
                extract_disposition_param(hline + 20, "filename", part_file, sizeof(part_file));
                break;
            }
        }
        if (!is_disposition) return -1;

        size_t content_start = hdr_end + 4;
        size_t sep_pos = 0;
        if (!find_bytes(body, body_len, sep_needle, (size_t)slen, content_start, &sep_pos)) return -1;
        size_t clen = sep_pos - content_start;

        if (strcmp(part_name, field_name) == 0) {
            if (data) *data = body + content_start;
            if (data_len) *data_len = clen;
            if (filename && filename_len) snprintf(filename, filename_len, "%s", part_file);
            return 1;
        }
        pos = sep_pos + 2 + (size_t)dlen;
    }
    return -1;
}

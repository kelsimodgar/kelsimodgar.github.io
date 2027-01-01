#ifndef PS5TORRENT_HTTP_SERVER_H
#define PS5TORRENT_HTTP_SERVER_H

#include "platform.h"

#define HTTP_MAX_BODY (16 * 1024 * 1024)
#define HTTP_MAX_ROUTE_COUNT 32

typedef struct {
    char method[8];
    char path[512];
    char query[1024];
    char content_type[256];
    const unsigned char *body;
    size_t body_len;
} http_request_t;

typedef struct {
    int status;
    const char *content_type;
    const unsigned char *body;
    size_t body_len;
    int owns_body;
    char extra_headers[256];
} http_response_t;

typedef void (*http_handler_fn)(const http_request_t *req, http_response_t *res, void *userdata);

int http_server_init(uint16_t port, char *err, size_t err_len);
int http_server_route(const char *prefix, http_handler_fn fn, void *userdata);
int http_server_poll(int timeout_ms);
void http_server_stop(void);
const char *http_server_local_ip(void);

void http_response_init(http_response_t *res);
void http_response_take(http_response_t *res, int status, const char *content_type, char *body, size_t len);
void http_response_text(http_response_t *res, int status, const char *content_type, const char *fmt, ...);
void http_response_json(http_response_t *res, int status, const char *fmt, ...);

/* Extracts a multipart/form-data part by field name.
 * Returns 1 if found, 0 if not found, -1 if the form is malformed. */
int http_multipart_get(const char *content_type, const unsigned char *body, size_t body_len,
                       const char *field_name, const unsigned char **data, size_t *data_len,
                       char *filename, size_t filename_len);

#endif /* PS5TORRENT_HTTP_SERVER_H */

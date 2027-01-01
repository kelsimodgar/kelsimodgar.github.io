#include "net_utils.h"
#include "log.h"
#include <time.h>

#ifdef __PROSPERO__
extern int sceNetInit(void);
#endif

static int g_net_init_done = 0;

int net_init(void)
{
    if (g_net_init_done) return 0;
#ifdef _WIN32
    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) return -1;
#elif defined(__PROSPERO__)
    int rc = sceNetInit();
    if (rc < 0) log_printf("net_init: sceNetInit returned 0x%x", rc);
#endif
    g_net_init_done = 1;
    return 0;
}

void net_cleanup(void)
{
#ifdef _WIN32
    if (g_net_init_done) WSACleanup();
#endif
    g_net_init_done = 0;
}

static int last_error_wouldblock(void)
{
#ifdef _WIN32
    int e = WSAGetLastError();
    return e == WSAEWOULDBLOCK || e == WSAEINPROGRESS || e == WSAEINVAL;
#else
    return errno == EAGAIN || errno == EWOULDBLOCK || errno == EINPROGRESS;
#endif
}

int net_resolve(const char *host, uint32_t *addr_out)
{
    if (!host || !addr_out) return -1;
    struct in_addr in;
    if (inet_pton(AF_INET, host, &in) == 1) {
        *addr_out = in.s_addr;
        return 0;
    }
    struct addrinfo hints;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    struct addrinfo *res = NULL;
    if (getaddrinfo(host, NULL, &hints, &res) != 0 || !res) return -1;
    struct sockaddr_in *sin = (struct sockaddr_in *)res->ai_addr;
    *addr_out = sin->sin_addr.s_addr;
    freeaddrinfo(res);
    return 0;
}

int net_set_nonblocking(net_sock_t sock, int enabled)
{
#ifdef _WIN32
    u_long value = enabled ? 1 : 0;
    return ioctlsocket(PLAT_SOCKET(sock), FIONBIO, &value) == 0 ? 0 : -1;
#else
    int flags = fcntl(sock, F_GETFL, 0);
    if (flags < 0) return -1;
    if (enabled) flags |= O_NONBLOCK;
    else flags &= ~O_NONBLOCK;
    return fcntl(sock, F_SETFL, flags);
#endif
}

int net_set_timeout_ms(net_sock_t sock, int timeout_ms)
{
#ifdef _WIN32
    DWORD tv = (DWORD)timeout_ms;
    if (setsockopt(PLAT_SOCKET(sock), SOL_SOCKET, SO_RCVTIMEO, (const char *)&tv, sizeof(tv)) != 0)
        return -1;
    if (setsockopt(PLAT_SOCKET(sock), SOL_SOCKET, SO_SNDTIMEO, (const char *)&tv, sizeof(tv)) != 0)
        return -1;
#else
    struct timeval tv;
    tv.tv_sec = timeout_ms / 1000;
    tv.tv_usec = (timeout_ms % 1000) * 1000;
    if (setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv)) != 0) return -1;
    if (setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv)) != 0) return -1;
#endif
    return 0;
}

net_sock_t net_tcp_connect_start(uint32_t addr, uint16_t port, int *connected_now)
{
    if (connected_now) *connected_now = 0;
#ifdef _WIN32
    SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (s == INVALID_SOCKET) return NET_SOCK_INVALID;
    net_sock_t sock = (net_sock_t)s;
#else
    net_sock_t sock = socket(AF_INET, SOCK_STREAM, 0);
    if (sock < 0) return NET_SOCK_INVALID;
#endif
    net_set_nonblocking(sock, 1);
    struct sockaddr_in sin;
    memset(&sin, 0, sizeof(sin));
    sin.sin_family = AF_INET;
    sin.sin_addr.s_addr = addr;
    sin.sin_port = htons(port);
    int rc = connect(sock, (struct sockaddr *)&sin, sizeof(sin));
    if (rc == 0) {
        if (connected_now) *connected_now = 1;
        return sock;
    }
    if (last_error_wouldblock()) return sock;
    net_close(sock);
    return NET_SOCK_INVALID;
}

int net_connect_poll(net_sock_t sock, int timeout_ms)
{
    fd_set wfds, efds;
    FD_ZERO(&wfds);
    FD_ZERO(&efds);
    FD_SET(PLAT_SOCKET(sock), &wfds);
    FD_SET(PLAT_SOCKET(sock), &efds);
    struct timeval tv;
    tv.tv_sec = timeout_ms / 1000;
    tv.tv_usec = (timeout_ms % 1000) * 1000;
    int rc = select((int)sock + 1, NULL, &wfds, &efds, &tv);
    if (rc < 0) return NET_ERR;
    if (rc == 0) return 0;
    int err = 0;
#ifdef _WIN32
    int elen = sizeof(err);
    if (getsockopt(PLAT_SOCKET(sock), SOL_SOCKET, SO_ERROR, (char *)&err, &elen) != 0) return NET_ERR;
#else
    socklen_t elen = sizeof(err);
    if (getsockopt(sock, SOL_SOCKET, SO_ERROR, &err, &elen) != 0) return NET_ERR;
#endif
    if (FD_ISSET(PLAT_SOCKET(sock), &efds) && err == 0) return NET_ERR;
    return err == 0 ? 1 : NET_ERR;
}

net_sock_t net_tcp_connect_timeout(uint32_t addr, uint16_t port, int timeout_ms)
{
    int now = 0;
    net_sock_t sock = net_tcp_connect_start(addr, port, &now);
    if (sock < 0) return NET_SOCK_INVALID;
    if (!now) {
        int rc = net_connect_poll(sock, timeout_ms);
        if (rc != 1) {
            net_close(sock);
            return NET_SOCK_INVALID;
        }
    }
    net_set_nonblocking(sock, 0);
    int one = 1;
    setsockopt(PLAT_SOCKET(sock), IPPROTO_TCP, TCP_NODELAY, (const char *)&one, sizeof(one));
    return sock;
}

net_sock_t net_tcp_listen(uint16_t port, int backlog)
{
#ifdef _WIN32
    SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (s == INVALID_SOCKET) return NET_SOCK_INVALID;
    net_sock_t sock = (net_sock_t)s;
#else
    net_sock_t sock = socket(AF_INET, SOCK_STREAM, 0);
    if (sock < 0) return NET_SOCK_INVALID;
#endif
    int one = 1;
    setsockopt(PLAT_SOCKET(sock), SOL_SOCKET, SO_REUSEADDR, (const char *)&one, sizeof(one));
    struct sockaddr_in sin;
    memset(&sin, 0, sizeof(sin));
    sin.sin_family = AF_INET;
    sin.sin_addr.s_addr = htonl(INADDR_ANY);
    sin.sin_port = htons(port);
    if (bind(PLAT_SOCKET(sock), (struct sockaddr *)&sin, sizeof(sin)) != 0) {
        net_close(sock);
        return NET_SOCK_INVALID;
    }
    if (listen(PLAT_SOCKET(sock), backlog) != 0) {
        net_close(sock);
        return NET_SOCK_INVALID;
    }
    net_set_nonblocking(sock, 1);
    return sock;
}

net_sock_t net_accept_nb(net_sock_t listen_sock)
{
    struct sockaddr_in sin;
#ifdef _WIN32
    int slen = sizeof(sin);
    SOCKET c = accept(PLAT_SOCKET(listen_sock), (struct sockaddr *)&sin, &slen);
    if (c == INVALID_SOCKET) {
        if (last_error_wouldblock()) return NET_WOULDBLOCK;
        return NET_ERR;
    }
    net_sock_t client = (net_sock_t)c;
#else
    socklen_t slen = sizeof(sin);
    net_sock_t client = accept(listen_sock, (struct sockaddr *)&sin, &slen);
    if (client < 0) {
        if (last_error_wouldblock()) return NET_WOULDBLOCK;
        return NET_ERR;
    }
#endif
    net_set_nonblocking(client, 0);
    int one = 1;
    setsockopt(PLAT_SOCKET(client), IPPROTO_TCP, TCP_NODELAY, (const char *)&one, sizeof(one));
    return client;
}

net_sock_t net_udp_socket(void)
{
#ifdef _WIN32
    SOCKET s = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    return s == INVALID_SOCKET ? NET_SOCK_INVALID : (net_sock_t)s;
#else
    int s = socket(AF_INET, SOCK_DGRAM, 0);
    return s < 0 ? NET_SOCK_INVALID : s;
#endif
}

int net_send_all(net_sock_t sock, const void *data, size_t len)
{
    const unsigned char *p = (const unsigned char *)data;
    while (len > 0) {
        int chunk = len > 65536 ? 65536 : (int)len;
        int rc = send(PLAT_SOCKET(sock), (const char *)p, chunk, 0);
        if (rc < 0) {
            if (last_error_wouldblock()) return -1;
#ifndef _WIN32
            if (errno == EINTR) continue;
#endif
            return -1;
        }
        if (rc == 0) return -1;
        p += rc;
        len -= (size_t)rc;
    }
    return 0;
}

int net_send_nb(net_sock_t sock, const void *data, size_t len)
{
    if (len == 0) return 0;
    int rc = send(PLAT_SOCKET(sock), (const char *)data, len > 65536 ? 65536 : (int)len, 0);
    if (rc >= 0) return rc;
#ifdef _WIN32
    int e = WSAGetLastError();
    if (e == WSAEWOULDBLOCK) return NET_WOULDBLOCK;
#else
    if (errno == EAGAIN || errno == EWOULDBLOCK) return NET_WOULDBLOCK;
    if (errno == EINTR) return NET_WOULDBLOCK;
#endif
    return NET_ERR;
}

int net_recv_nb(net_sock_t sock, void *buf, size_t len)
{
    if (len == 0) return 0;
    int rc = recv(PLAT_SOCKET(sock), (char *)buf, len > 65536 ? 65536 : (int)len, 0);
    if (rc > 0) return rc;
    if (rc == 0) return NET_CLOSED;
#ifdef _WIN32
    int e = WSAGetLastError();
    if (e == WSAEWOULDBLOCK) return NET_WOULDBLOCK;
#else
    if (errno == EAGAIN || errno == EWOULDBLOCK) return NET_WOULDBLOCK;
    if (errno == EINTR) return NET_WOULDBLOCK;
#endif
    return NET_ERR;
}

int net_recv_blocking(net_sock_t sock, void *buf, size_t len)
{
    for (;;) {
        int rc = recv(PLAT_SOCKET(sock), (char *)buf, len > 65536 ? 65536 : (int)len, 0);
        if (rc > 0) return rc;
        if (rc == 0) return NET_CLOSED;
#ifdef _WIN32
        int e = WSAGetLastError();
        if (e == WSAETIMEDOUT || e == WSAEWOULDBLOCK) return NET_ERR;
#else
        if (errno == EINTR) continue;
        if (errno == EAGAIN || errno == EWOULDBLOCK) return NET_ERR;
#endif
        return NET_ERR;
    }
}

int net_udp_send(net_sock_t sock, uint32_t addr, uint16_t port, const void *data, size_t len)
{
    struct sockaddr_in sin;
    memset(&sin, 0, sizeof(sin));
    sin.sin_family = AF_INET;
    sin.sin_addr.s_addr = addr;
    sin.sin_port = htons(port);
    int rc = sendto(PLAT_SOCKET(sock), (const char *)data, (int)len, 0, (struct sockaddr *)&sin, sizeof(sin));
    return rc == (int)len ? 0 : -1;
}

int net_udp_recv(net_sock_t sock, void *buf, size_t len, uint32_t *from_addr, uint16_t *from_port)
{
    struct sockaddr_in sin;
#ifdef _WIN32
    int slen = sizeof(sin);
#else
    socklen_t slen = sizeof(sin);
#endif
    int rc = recvfrom(PLAT_SOCKET(sock), (char *)buf, (int)len, 0, (struct sockaddr *)&sin, &slen);
    if (rc <= 0) return NET_ERR;
    if (from_addr) *from_addr = sin.sin_addr.s_addr;
    if (from_port) *from_port = ntohs(sin.sin_port);
    return rc;
}

int net_wait_readable(net_sock_t sock, int timeout_ms)
{
    fd_set rfds;
    FD_ZERO(&rfds);
    FD_SET(PLAT_SOCKET(sock), &rfds);
    struct timeval tv;
    tv.tv_sec = timeout_ms / 1000;
    tv.tv_usec = (timeout_ms % 1000) * 1000;
    int rc = select((int)sock + 1, &rfds, NULL, NULL, &tv);
    if (rc < 0) return NET_ERR;
    return rc > 0 ? 1 : 0;
}

void net_close(net_sock_t sock)
{
    if (sock < 0) return;
#ifdef _WIN32
    closesocket(PLAT_SOCKET(sock));
#else
    close(sock);
#endif
}

uint64_t net_now_ms(void)
{
#ifdef _WIN32
    return (uint64_t)GetTickCount64();
#else
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return 0;
    return (uint64_t)ts.tv_sec * 1000ULL + (uint64_t)(ts.tv_nsec / 1000000ULL);
#endif
}

void net_sleep_ms(int ms)
{
    if (ms <= 0) return;
#ifdef _WIN32
    Sleep((DWORD)ms);
#else
    usleep((useconds_t)ms * 1000);
#endif
}

void net_random_bytes(unsigned char *buf, size_t len)
{
    static int seeded = 0;
    FILE *f = NULL;
#ifndef _WIN32
    f = fopen("/dev/urandom", "rb");
#endif
    if (f) {
        size_t got = fread(buf, 1, len, f);
        fclose(f);
        if (got == len) return;
    }
    if (!seeded) {
        seeded = 1;
        srand((unsigned)(time(NULL) ^ (uintptr_t)buf ^ (unsigned)net_now_ms()));
    }
    for (size_t i = 0; i < len; i++) buf[i] = (unsigned char)(rand() & 0xff);
}

int net_url_encode(const unsigned char *in, size_t in_len, char *out, size_t out_len)
{
    static const char hex[] = "0123456789ABCDEF";
    size_t o = 0;
    if (!out || out_len == 0) return -1;
    for (size_t i = 0; i < in_len; i++) {
        unsigned char c = in[i];
        int plain = isalnum(c) || c == '-' || c == '_' || c == '.' || c == '~';
        if (plain) {
            if (o + 1 >= out_len) return -1;
            out[o++] = (char)c;
        } else {
            if (o + 3 >= out_len) return -1;
            out[o++] = '%';
            out[o++] = hex[c >> 4];
            out[o++] = hex[c & 0xf];
        }
    }
    out[o] = '\0';
    return (int)o;
}

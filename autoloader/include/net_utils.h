#ifndef PS5TORRENT_NET_UTILS_H
#define PS5TORRENT_NET_UTILS_H

#include "platform.h"

#ifdef _WIN32
typedef intptr_t net_sock_t;
#else
typedef int net_sock_t;
#endif
#define NET_SOCK_INVALID ((net_sock_t)-1)

#define NET_ERR        (-1)
#define NET_WOULDBLOCK (-2)
#define NET_CLOSED     (-3)

int net_init(void);
void net_cleanup(void);

/* IPv4 address in network byte order, port in host byte order. */
int net_resolve(const char *host, uint32_t *addr_out);
net_sock_t net_tcp_connect_start(uint32_t addr, uint16_t port, int *connected_now);
int net_connect_poll(net_sock_t sock, int timeout_ms);
net_sock_t net_tcp_connect_timeout(uint32_t addr, uint16_t port, int timeout_ms);
net_sock_t net_tcp_listen(uint16_t port, int backlog);
net_sock_t net_accept_nb(net_sock_t listen_sock);
net_sock_t net_udp_socket(void);

int net_set_nonblocking(net_sock_t sock, int enabled);
int net_set_timeout_ms(net_sock_t sock, int timeout_ms);
int net_send_all(net_sock_t sock, const void *data, size_t len);
int net_send_nb(net_sock_t sock, const void *data, size_t len);
int net_recv_nb(net_sock_t sock, void *buf, size_t len);
int net_recv_blocking(net_sock_t sock, void *buf, size_t len);
int net_udp_send(net_sock_t sock, uint32_t addr, uint16_t port, const void *data, size_t len);
int net_udp_recv(net_sock_t sock, void *buf, size_t len, uint32_t *from_addr, uint16_t *from_port);
int net_wait_readable(net_sock_t sock, int timeout_ms);
void net_close(net_sock_t sock);

uint64_t net_now_ms(void);
void net_sleep_ms(int ms);
void net_random_bytes(unsigned char *buf, size_t len);
int net_url_encode(const unsigned char *in, size_t in_len, char *out, size_t out_len);

#endif /* PS5TORRENT_NET_UTILS_H */

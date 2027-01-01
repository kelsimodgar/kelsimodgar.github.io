#ifndef PS5TORRENT_PLATFORM_H
#define PS5TORRENT_PLATFORM_H

#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <errno.h>

#ifdef _WIN32
#define PLAT_SOCKET(s) ((SOCKET)(s))
#else
#define PLAT_SOCKET(s) ((int)(s))
#endif

#ifdef _WIN32
#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0601
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <io.h>
#include <direct.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <share.h>
#include <process.h>
#ifndef strcasecmp
#define strcasecmp _stricmp
#endif
#ifndef strncasecmp
#define strncasecmp _strnicmp
#endif
#ifndef S_ISDIR
#define S_ISDIR(m) (((m) & _S_IFMT) == _S_IFDIR)
#endif
#ifndef S_ISREG
#define S_ISREG(m) (((m) & _S_IFMT) == _S_IFREG)
#endif
#ifndef strtok_r
#define strtok_r strtok_s
#endif
#else
#include <sys/types.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>
#include <netdb.h>
#include <fcntl.h>
#include <unistd.h>
#include <strings.h>
#endif

#ifndef PATH_MAX
#define PATH_MAX 4096
#endif

/* Small ASCII ctype helpers. The PS5 ctype macros read a thread-local
 * locale table that is not exported to ELF homebrew. */
static inline int ps5t_isspace(int c) { return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v'; }
static inline int ps5t_isdigit(int c) { return c >= '0' && c <= '9'; }
static inline int ps5t_isxdigit(int c) { return ps5t_isdigit(c) || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F'); }
static inline int ps5t_isalpha(int c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'); }
static inline int ps5t_isalnum(int c) { return ps5t_isalpha(c) || ps5t_isdigit(c); }
static inline int ps5t_isupper(int c) { return c >= 'A' && c <= 'Z'; }
static inline int ps5t_islower(int c) { return c >= 'a' && c <= 'z'; }
static inline int ps5t_isprint(int c) { return c >= 0x20 && c < 0x7f; }
static inline int ps5t_iscntrl(int c) { return (c >= 0 && c < 0x20) || c == 0x7f; }
static inline int ps5t_ispunct(int c) { return ps5t_isprint(c) && !ps5t_isalnum(c) && c != ' '; }
static inline int ps5t_tolower(int c) { return ps5t_isupper(c) ? c + ('a' - 'A') : c; }
static inline int ps5t_toupper(int c) { return ps5t_islower(c) ? c - ('a' - 'A') : c; }
#undef isspace
#undef isdigit
#undef isxdigit
#undef isalpha
#undef isalnum
#undef isupper
#undef islower
#undef isprint
#undef iscntrl
#undef ispunct
#undef tolower
#undef toupper
#define isspace ps5t_isspace
#define isdigit ps5t_isdigit
#define isxdigit ps5t_isxdigit
#define isalpha ps5t_isalpha
#define isalnum ps5t_isalnum
#define isupper ps5t_isupper
#define islower ps5t_islower
#define isprint ps5t_isprint
#define iscntrl ps5t_iscntrl
#define ispunct ps5t_ispunct
#define tolower ps5t_tolower
#define toupper ps5t_toupper

#endif /* PS5TORRENT_PLATFORM_H */

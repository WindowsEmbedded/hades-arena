/* Wine 通用网络 hook：LD_PRELOAD 注入，记录进程内 send/recv 等套接字数据。
 *
 * 用法：由 tools/wine_capture.py 编译并启动，日志 JSONL：
 *   {"event":"start","pid":..,"time":..}
 *   {"t":..,"pid":..,"tid":..,"fd":N,"dir":"send|recv|...",
 *    "peer":"1.2.3.4:443","len":N,"truncated":true,
 *    "data_b64":"...","ascii":"可打印预览"}
 * 环境变量：
 *   HADES_HOOK_LOG     日志路径（默认 ./winehook.jsonl）
 *   HADES_HOOK_MAX     单条最多记录的字节数（默认 65536，超过截断但 len 保留全长）
 *   HADES_HOOK_PEERS   只记录 peer 含这些子串的条目（逗号分隔，默认全部）
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <pthread.h>
#include <stdint.h>
#include <sys/prctl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

static pthread_mutex_t g_mu = PTHREAD_MUTEX_INITIALIZER;
static int g_fd = -1;
static size_t g_max = 65536;
static int g_ready = 0;

static void hook_init(void) {
    const char *path = getenv("HADES_HOOK_LOG");
    const char *mc = getenv("HADES_HOOK_MAX");
    if (path && *path) {
        g_fd = open(path, O_WRONLY | O_CREAT | O_APPEND, 0644);
    }
    if (mc) {
        unsigned long v = strtoul(mc, NULL, 10);
        if (v > 0) g_max = (size_t)v;
    }
    g_ready = 1;
}

__attribute__((constructor))
static void hook_ctor(void) {
    /* Yama ptrace_scope=1 只允许父进程跟踪；游戏经本库预加载启动时主动
       声明允许任意 tracer（如后续 gdb 附加抓回放）。 */
    (void)prctl(PR_SET_PTRACER, PR_SET_PTRACER_ANY, 0, 0, 0);
    hook_init();
    if (g_fd < 0) return;
    char line[256];
    struct timespec ts;
    clock_gettime(CLOCK_REALTIME, &ts);
    int n = snprintf(line, sizeof(line),
                     "{\"event\":\"start\",\"pid\":%ld,\"t\":%ld.%09ld}\n",
                     (long)getpid(), (long)ts.tv_sec, ts.tv_nsec);
    pthread_mutex_lock(&g_mu);
    if (n > 0) (void)write(g_fd, line, (size_t)n);
    pthread_mutex_unlock(&g_mu);
}

static int fd_is_inet(int fd) {
    int domain = 0;
    socklen_t l = sizeof(domain);
    if (getsockopt(fd, SOL_SOCKET, SO_DOMAIN, &domain, &l) != 0) return 0;
    return domain == AF_INET || domain == AF_INET6;
}

static int peer_allowed(const char *peer) {
    const char *flt = getenv("HADES_HOOK_PEERS");
    if (!flt || !*flt) return 1;
    const char *p = flt;
    while (p && *p) {
        const char *comma = strchr(p, ',');
        size_t n = comma ? (size_t)(comma - p) : strlen(p);
        if (n && strncmp(peer, p, n) == 0) return 1;
        p = comma ? comma + 1 : NULL;
    }
    return 0;
}

static void fmt_peer(int fd, const struct sockaddr *sa, socklen_t slen,
                     char *out, size_t outsz) {
    (void)slen;
    out[0] = '\0';
    if (sa && (sa->sa_family == AF_INET || sa->sa_family == AF_INET6)) {
        char ip[INET6_ADDRSTRLEN] = "";
        unsigned port = 0;
        if (sa->sa_family == AF_INET) {
            const struct sockaddr_in *s4 = (const struct sockaddr_in *)sa;
            inet_ntop(AF_INET, &s4->sin_addr, ip, sizeof(ip));
            port = ntohs(s4->sin_port);
        } else {
            const struct sockaddr_in6 *s6 = (const struct sockaddr_in6 *)sa;
            inet_ntop(AF_INET6, &s6->sin6_addr, ip, sizeof(ip));
            port = ntohs(s6->sin6_port);
        }
        snprintf(out, outsz, "%s:%u", ip, port);
        return;
    }
    if (!sa) {
        struct sockaddr_storage ss;
        socklen_t l = sizeof(ss);
        if (getpeername(fd, (struct sockaddr *)&ss, &l) == 0) {
            fmt_peer(-1, (const struct sockaddr *)&ss, l, out, outsz);
            return;
        }
        snprintf(out, outsz, "fd:%d", fd);
    } else {
        snprintf(out, outsz, "family:%d", sa->sa_family);
    }
}

static void b64(const unsigned char *in, size_t n, char *out) {
    static const char tbl[] =
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    size_t i, o = 0;
    for (i = 0; i + 2 < n; i += 3) {
        uint32_t v = ((uint32_t)in[i] << 16) | ((uint32_t)in[i + 1] << 8) | in[i + 2];
        out[o++] = tbl[(v >> 18) & 63];
        out[o++] = tbl[(v >> 12) & 63];
        out[o++] = tbl[(v >> 6) & 63];
        out[o++] = tbl[v & 63];
    }
    if (i + 1 == n) {
        uint32_t v = ((uint32_t)in[i] << 16);
        out[o++] = tbl[(v >> 18) & 63];
        out[o++] = tbl[(v >> 12) & 63];
        out[o++] = '=';
        out[o++] = '=';
    } else if (i + 2 == n) {
        uint32_t v = ((uint32_t)in[i] << 16) | ((uint32_t)in[i + 1] << 8);
        out[o++] = tbl[(v >> 18) & 63];
        out[o++] = tbl[(v >> 12) & 63];
        out[o++] = tbl[(v >> 6) & 63];
        out[o++] = '=';
    }
    out[o] = '\0';
}

static void log_data(int fd, const char *dir, const unsigned char *data,
                     size_t len, const struct sockaddr *sa, socklen_t slen) {
    if (!g_ready) hook_init();
    if (g_fd < 0 || len == 0) return;
    char peer[128];
    fmt_peer(fd, sa, slen, peer, sizeof(peer));
    /* 默认只记录 IP 网络流量；Wine 的 AF_UNIX 内部 RPC 噪音太大。
       HADES_HOOK_ALL=1 时记录全部。 */
    const char *all = getenv("HADES_HOOK_ALL");
    if (!(all && *all && all[0] == '1') && !fd_is_inet(fd)) return;
    if (!peer_allowed(peer)) return;

    size_t chunk = len < g_max ? len : g_max;
    /* 额外多留 1 字节以便 ascii 预览以 \0 结尾 */
    char *ascii = malloc(chunk + 1);
    if (!ascii) return;
    for (size_t i = 0; i < chunk; i++) {
        unsigned char c = data[i];
        ascii[i] = (c >= 32 && c < 127) ? (char)c : '.';
    }
    ascii[chunk] = '\0';

    size_t b64sz = ((chunk + 2) / 3) * 4 + 1;
    char *b64buf = malloc(b64sz);
    if (!b64buf) { free(ascii); return; }
    b64(data, chunk, b64buf);

    /* 大小：时间/pid/tid/fd/peer/len/truncated 等文本 + b64 + ascii 摘要(400) */
    size_t need = 1024 + strlen(peer) + b64sz + (chunk < 400 ? chunk : 400);
    char *line = malloc(need + 1);
    if (!line) { free(ascii); free(b64buf); return; }

    struct timespec ts;
    clock_gettime(CLOCK_REALTIME, &ts);
    int n = snprintf(
        line, need,
        "{\"t\":%ld.%09ld,\"pid\":%ld,\"tid\":%ld,\"fd\":%d,\"dir\":\"%s\","
        "\"peer\":\"%s\",\"len\":%zu,\"truncated\":%s,\"data_b64\":\"%s\","
        "\"ascii\":\"",
        (long)ts.tv_sec, ts.tv_nsec, (long)getpid(), (long)gettid(), fd, dir,
        peer, len, len > chunk ? "true" : "false", b64buf);
    if (n < 0 || (size_t)n >= need) { free(ascii); free(b64buf); free(line); return; }
    char *cur = line + n;
    size_t left = need - (size_t)n;
    size_t show = chunk < 400 ? chunk : 400;
    /* 简单的 JSON 转义：ascii 预览里只保留字母数字与常见符号 */
    size_t w = 0;
    for (size_t i = 0; i < show && w + 1 < left; i++) {
        unsigned char c = (unsigned char)ascii[i];
        if (c == '"' || c == '\\') { cur[w++] = '\\'; if (w >= left) break; cur[w++] = (char)c; }
        else if (c >= 32 && c < 127) cur[w++] = (char)c;
    }
    cur[w++] = '"';
    cur[w++] = '}';
    cur[w++] = '\n';
    size_t total = (size_t)(cur + w - line);

    pthread_mutex_lock(&g_mu);
    (void)write(g_fd, line, total);
    pthread_mutex_unlock(&g_mu);
    free(ascii);
    free(b64buf);
    free(line);
}

static ssize_t real_send(int fd, const void *buf, size_t n, int fl) {
    static ssize_t (*fn)(int, const void *, size_t, int) = NULL;
    if (!fn) fn = (ssize_t(*)(int, const void *, size_t, int))dlsym(RTLD_NEXT, "send");
    return fn(fd, buf, n, fl);
}
ssize_t send(int fd, const void *buf, size_t n, int fl) {
    ssize_t r = real_send(fd, buf, n, fl);
    if (r > 0) log_data(fd, "send", buf, (size_t)r, NULL, 0);
    return r;
}

static ssize_t real_recv(int fd, void *buf, size_t n, int fl) {
    static ssize_t (*fn)(int, void *, size_t, int) = NULL;
    if (!fn) fn = (ssize_t(*)(int, void *, size_t, int))dlsym(RTLD_NEXT, "recv");
    return fn(fd, buf, n, fl);
}
ssize_t recv(int fd, void *buf, size_t n, int fl) {
    ssize_t r = real_recv(fd, buf, n, fl);
    if (r > 0) log_data(fd, "recv", buf, (size_t)r, NULL, 0);
    return r;
}

static ssize_t real_sendto(int fd, const void *buf, size_t n, int fl,
                           const struct sockaddr *sa, socklen_t sl) {
    static ssize_t (*fn)(int, const void *, size_t, int,
                         const struct sockaddr *, socklen_t) = NULL;
    if (!fn) fn = (ssize_t(*)(int, const void *, size_t, int,
                              const struct sockaddr *, socklen_t))
                  dlsym(RTLD_NEXT, "sendto");
    return fn(fd, buf, n, fl, sa, sl);
}
ssize_t sendto(int fd, const void *buf, size_t n, int fl,
               const struct sockaddr *sa, socklen_t sl) {
    ssize_t r = real_sendto(fd, buf, n, fl, sa, sl);
    if (r > 0) log_data(fd, "sendto", buf, (size_t)r, sa, sl);
    return r;
}

static ssize_t real_recvfrom(int fd, void *buf, size_t n, int fl,
                             struct sockaddr *sa, socklen_t *sl) {
    static ssize_t (*fn)(int, void *, size_t, int,
                         struct sockaddr *, socklen_t *) = NULL;
    if (!fn) fn = (ssize_t(*)(int, void *, size_t, int,
                              struct sockaddr *, socklen_t *))
                  dlsym(RTLD_NEXT, "recvfrom");
    return fn(fd, buf, n, fl, sa, sl);
}
ssize_t recvfrom(int fd, void *buf, size_t n, int fl,
                 struct sockaddr *sa, socklen_t *sl) {
    struct sockaddr_storage ss;
    socklen_t l = sizeof(ss);
    ssize_t r = real_recvfrom(fd, buf, n, fl,
                              sa ? sa : (struct sockaddr *)&ss,
                              sl ? sl : &l);
    if (r > 0) log_data(fd, "recvfrom", buf, (size_t)r, sa ? sa : (struct sockaddr *)&ss,
                        sa ? (sl ? *sl : 0) : l);
    return r;
}

/* sendmsg/recvmsg：把 iov 汇总为一条日志（保留总长度） */
static ssize_t real_sendmsg(int fd, const struct msghdr *msg, int fl) {
    static ssize_t (*fn)(int, const struct msghdr *, int) = NULL;
    if (!fn) fn = (ssize_t(*)(int, const struct msghdr *, int))dlsym(RTLD_NEXT, "sendmsg");
    return fn(fd, msg, fl);
}
ssize_t sendmsg(int fd, const struct msghdr *msg, int fl) {
    ssize_t r = real_sendmsg(fd, msg, fl);
    if (r <= 0) return r;
    size_t cap = (size_t)r < g_max ? (size_t)r : g_max;
    unsigned char *buf = malloc(cap ? cap : 1);
    if (!buf) return r;
    size_t got = 0;
    for (size_t i = 0; i < msg->msg_iovlen && got < cap; i++) {
        size_t take = msg->msg_iov[i].iov_len;
        if (take > cap - got) take = cap - got;
        memcpy(buf + got, msg->msg_iov[i].iov_base, take);
        got += take;
    }
    log_data(fd, "sendmsg", buf, (size_t)r, msg->msg_name, msg->msg_namelen);
    free(buf);
    return r;
}

static ssize_t real_recvmsg(int fd, struct msghdr *msg, int fl) {
    static ssize_t (*fn)(int, struct msghdr *, int) = NULL;
    if (!fn) fn = (ssize_t(*)(int, struct msghdr *, int))dlsym(RTLD_NEXT, "recvmsg");
    return fn(fd, msg, fl);
}
ssize_t recvmsg(int fd, struct msghdr *msg, int fl) {
    ssize_t r = real_recvmsg(fd, msg, fl);
    if (r <= 0) return r;
    size_t cap = (size_t)r < g_max ? (size_t)r : g_max;
    unsigned char *buf = malloc(cap ? cap : 1);
    if (!buf) return r;
    size_t got = 0;
    for (size_t i = 0; i < msg->msg_iovlen && got < cap; i++) {
        size_t take = msg->msg_iov[i].iov_len;
        if (take > cap - got) take = cap - got;
        memcpy(buf + got, msg->msg_iov[i].iov_base, take);
        got += take;
    }
    log_data(fd, "recvmsg", buf, (size_t)r, msg->msg_name, msg->msg_namelen);
    free(buf);
    return r;
}

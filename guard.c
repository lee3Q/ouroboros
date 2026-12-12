// Linux x86-64. Only for reviewed test fixtures, not hostile programs.
#define _GNU_SOURCE
#include <errno.h>
#include <limits.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/ptrace.h>
#include <sys/syscall.h>
#include <sys/user.h>
#include <sys/wait.h>
#include <unistd.h>

#define CHECK(x) do { if ((x) == -1) { perror(#x); exit(125); } } while (0)
#define RET(x) BPF_STMT(BPF_RET | BPF_K, x)
#define MATCH(n) BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, __NR_##n, 0, 1)
#define BLOCK(n) MATCH(n), RET(SECCOMP_RET_ERRNO | EPERM)

static void confine(void) {
    struct sock_filter code[] = {
        BPF_STMT(BPF_LD | BPF_W | BPF_ABS, 4), // seccomp_data.arch
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, AUDIT_ARCH_X86_64, 1, 0),
        RET(SECCOMP_RET_KILL_PROCESS),
        BPF_STMT(BPF_LD | BPF_W | BPF_ABS, 0),
        BPF_JUMP(BPF_JMP | BPF_JGE | BPF_K, 0x40000000, 0, 1),
        RET(SECCOMP_RET_KILL_PROCESS),
        MATCH(bind), RET(SECCOMP_RET_TRACE),
        MATCH(sendto), RET(SECCOMP_RET_TRACE),
        BLOCK(sendmsg), BLOCK(sendmmsg),
        MATCH(socket), RET(SECCOMP_RET_TRACE), MATCH(connect), RET(SECCOMP_RET_TRACE),
        BLOCK(io_uring_setup), BLOCK(execveat),
        BLOCK(ptrace), BLOCK(pidfd_getfd),
        MATCH(execve), RET(SECCOMP_RET_TRACE),
        RET(SECCOMP_RET_ALLOW)
    };
    struct sock_fprog filter = {sizeof(code) / sizeof(*code), code};
    CHECK(prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0));
    CHECK(prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &filter));
}

// Resolve absolute paths only. Check each resolved executable.
static int sockets, missing, binds, connects, denied_connect;
static int read_string(pid_t pid, unsigned long addr, char *path) {
    for (size_t i = 0; i < PATH_MAX; i += sizeof(long)) {
        errno = 0;
        long word = ptrace(PTRACE_PEEKDATA, pid, addr + i, 0);
        if (errno) return 0;
        memcpy(path + i, &word, sizeof(word));
        if (memchr(&word, 0, sizeof(word))) return 1;
    }
    return 0;
}

static int allowed(pid_t pid, unsigned long addr, unsigned long args, char **list) {
    char path[PATH_MAX], resolved[PATH_MAX];
    if (!read_string(pid, addr, path) || *path != '/') return 0;
    if (!realpath(path, resolved)) return errno == ENOENT ? -1 : 0;
    const char *tmp = getenv("TMPDIR");
    if (tmp && !strncmp(resolved, tmp, strlen(tmp)) && resolved[strlen(tmp)] == '/') {
        char body[64] = {0};
        FILE *f = fopen(resolved, "r");
        if (!f) return 0;
        size_t n = fread(body, 1, sizeof(body), f);
        fclose(f);
        static const char *bodies[] = {
            "echo PROJECT_VENV_TOOL", "echo codex test", "echo copilot test",
            "echo gemini test", "echo goose test", "echo grok test", "echo harness test",
            "exit 0", "echo changed\nexit 0", "echo codex 1.0", "echo codex 2.0",
            "# one\necho codex 1.0", "# two\necho codex 1.0", "echo gemini-a", "echo gemini-b", NULL
        };
        for (int i=0; bodies[i]; ++i) {
            char script[128];
            int len = snprintf(script, sizeof(script), "#!/bin/sh\n%s\n", bodies[i]);
            if (n == (size_t)len && !memcmp(body, script, n)) return 1;
        }
        return 0;
    }
    for (; *list; list++)
        if (!strcmp(resolved, *list)) return 1;
    return 0;
}

// Only IPv4 loopback TCP. Bind ephemeral ports only.
#include <netinet/in.h>
static int local(pid_t pid, struct user_regs_struct r) {
    if (r.orig_rax == __NR_sendto) return !r.r8 && !r.r9;
    if (getenv("CLOSED")) return 0;
    if (r.orig_rax == __NR_socket)
        return r.rdi == AF_INET && (r.rsi & 15) == SOCK_STREAM &&
            (!r.rdx || r.rdx == IPPROTO_TCP);
    if (r.rdx != sizeof(struct sockaddr_in)) return 0;
    errno = 0;
    long word = ptrace(PTRACE_PEEKDATA, pid, r.rsi, 0);
    struct sockaddr_in a = {0};
    memcpy(&a, &word, sizeof(word));
    return !errno && a.sin_family == AF_INET &&
        a.sin_addr.s_addr == htonl(INADDR_LOOPBACK) &&
        (r.orig_rax == __NR_bind ? !a.sin_port : ntohs(a.sin_port) >= 1024);
}

int main(int argc, char **argv) {
    if (argc < 3) return 125;
    pid_t root = fork();
    CHECK(root);
    if (!root) {
        CHECK(ptrace(PTRACE_TRACEME, 0, 0, 0));
        raise(SIGSTOP);
        confine();
        char *args[] = {argv[1], argv[2], NULL};
        execv(args[0], args);
        _exit(125);
    }
    int status, rc = 125, denied = 0, passed = 0;
    CHECK(waitpid(root, &status, 0));
    if (!WIFSTOPPED(status)) return 125;
    CHECK(ptrace(PTRACE_SETOPTIONS, root, 0, PTRACE_O_EXITKILL | PTRACE_O_TRACESECCOMP |
        PTRACE_O_TRACEFORK | PTRACE_O_TRACECLONE | PTRACE_O_TRACEVFORK | PTRACE_O_TRACEEXEC));
    CHECK(ptrace(PTRACE_CONT, root, 0, 0));
    for (;;) {
        pid_t pid = waitpid(-1, &status, __WALL);
        if (pid < 0 && errno == ECHILD) break;
        CHECK(pid);
        if (!WIFSTOPPED(status)) {
            if (pid == root && WIFEXITED(status)) rc = WEXITSTATUS(status);
            continue;
        }
        int event = status >> 16, sig = WSTOPSIG(status);
        if (event == PTRACE_EVENT_SECCOMP) {
            struct user_regs_struct regs;
            CHECK(ptrace(PTRACE_GETREGS, pid, 0, &regs));
            int ok = regs.orig_rax == __NR_execve ?
                allowed(pid, regs.rdi, regs.rsi, argv + 3) : local(pid, regs);
            if (regs.orig_rax == __NR_bind && ok) binds++;
            if (regs.orig_rax == __NR_connect) {
                if (ok) connects++;
                else denied_connect++;
            }
            if (ok != 1) {
                if (regs.orig_rax == __NR_execve) {
                    char name[PATH_MAX];
                    if (!ok && read_string(pid, regs.rdi, name))
                        fprintf(stderr, "deny exec %s\n", basename(name));
                } else sockets++;
                regs.orig_rax = -1;
                regs.rax = ok == -1 ? -ENOENT : -EPERM;
                CHECK(ptrace(PTRACE_SETREGS, pid, 0, &regs));
                if (ok == -1) missing++; else denied++;
            } else passed++;
        }
        if (ptrace(PTRACE_CONT, pid, 0, event || sig == SIGSTOP ? 0 : sig) < 0 &&
            errno != ESRCH) return 125;
    }
    fprintf(stderr, "guard allowed=%d denied=%d absent=%d other_socket_or_connect=%d\n", passed, denied, missing, sockets);
    fprintf(stderr, "local bind=%d connect=%d denied_connect=%d\n", binds, connects, denied_connect);
    return rc;
}

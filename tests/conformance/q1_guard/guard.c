// Linux x86-64. Only for the reviewed fixtures in run.py, not hostile programs.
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

// Resolve absolute paths only. PATH entries point into a private fixture directory.
static int optional, sockets;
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
    char path[PATH_MAX], resolved[PATH_MAX], arg[PATH_MAX];
    if (!read_string(pid, addr, path) || *path != '/') return 0;
    if (!realpath(path, resolved)) {
        if (errno == ENOENT && (!strcmp(basename(path), "ps") ||
                                !strcmp(basename(path), "git"))) {
            optional++;
            fprintf(stderr, "blocked missing %s\n", basename(path));
        }
        return 0;
    }
    if (!strcmp(resolved, "/usr/bin/bash")) {
        errno = 0;
        long flag = ptrace(PTRACE_PEEKDATA, pid, args + sizeof(long), 0);
        if (errno || !read_string(pid, flag, arg)) return 0;
        if (!strcmp(arg, "-l")) {
            optional++;
            fprintf(stderr, "blocked login shell\n");
            return 0;
        }
        if (strcmp(arg, "-c")) return 0;
        long cmd = ptrace(PTRACE_PEEKDATA, pid, args + 2*sizeof(long), 0);
        if (errno || !read_string(pid, cmd, arg)) return 0;
        if (strcmp(arg, "[[ -n \"${BASH_VERSION:-}\" ]] || exit 96; exit 37") &&
            strcmp(arg, "set -o pipefail; ouroboros mcp serve --runtime claude-cli "
                        "--llm-backend claude_code | tee wire")) return 0;
    }
    for (; *list; list++)
        if (!strcmp(resolved, *list)) return 1;
    return 0;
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
            // Drop the initial interpreter from the list after launch.
            char **list = argv + 3 + (passed != 0);
            if (regs.orig_rax != __NR_execve || !allowed(pid, regs.rdi, regs.rsi, list)) {
                if (regs.orig_rax == __NR_socket && regs.rdi == 1) {
                    optional++;
                    fprintf(stderr, "blocked AF_UNIX\n");
                } else if (regs.orig_rax != __NR_execve) {
                    sockets++;
                }
                regs.orig_rax = -1;
                regs.rax = -EPERM;
                CHECK(ptrace(PTRACE_SETREGS, pid, 0, &regs));
                denied++;
            } else passed++;
        }
        if (ptrace(PTRACE_CONT, pid, 0, event || sig == SIGSTOP ? 0 : sig) < 0 &&
            errno != ESRCH) return 125;
    }
    fprintf(stderr, "guard allowed=%d denied=%d optional=%d other_socket_or_connect=%d\n", passed, denied, optional, sockets);
    return denied != optional ? 126 : rc;
}

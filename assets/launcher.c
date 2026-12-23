// Starts Resources/launch.sh as a child. With a bash script as the app's main program, macOS blames
// /bin/bash for file access and blocks Desktop and Documents without asking the user.
// Build from the project folder:
//   clang -Os -arch arm64 -arch x86_64 -mmacosx-version-min=12.0 assets/launcher.c -o NRVL_NotesMaker.app/Contents/MacOS/launch
//   codesign --force --sign - NRVL_NotesMaker.app
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <spawn.h>
#include <stdio.h>
#include <sys/wait.h>

extern char **environ;

int main(void) {
    char self[PATH_MAX], script[PATH_MAX];
    uint32_t size = sizeof self;
    if (_NSGetExecutablePath(self, &size)) return 1;
    if (snprintf(script, sizeof script, "%s/../Resources/launch.sh", dirname(self)) >= (int)sizeof script) return 1;
    char *args[] = {"/bin/bash", script, NULL};
    pid_t pid;
    int status;
    if (posix_spawn(&pid, args[0], NULL, NULL, args, environ)) return 1;
    if (waitpid(pid, &status, 0) < 0) return 1;
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}

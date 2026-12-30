// Commands available from an unprivileged terminal on the primary X display.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/utsname.h>
#include <unistd.h>
int main(int argc, char **argv) {
  char *name = strrchr(argv[0], '/');
  name = name ? name + 1 : argv[0];
  if (!strcmp(name, "version")) {
    struct utsname u;
    if (uname(&u))
      return 1;
    printf("%s %s %s\n", u.sysname, u.release, u.machine);
    return 0;
  }
  if (!strcmp(name, "startx") || !strcmp(name, "x11")) {
    if (argc == 1)
      execl("/bin/xclock", "xclock", NULL);
    else
      execvp(argv[1], argv + 1);
  } else if (!strcmp(name, "qt") || !strcmp(name, "pip")) {
    char **args = calloc(argc + 4, sizeof(char *));
    if (!args)
      return 1;
    args[0] = "python3";
    int i = 1;
    if (!strcmp(name, "pip") || argc == 1) {
      args[i++] = "-m";
      args[i++] = !strcmp(name, "pip") ? "pip" : "pulse";
    }
    for (int j = 1; j < argc; j++)
      args[i++] = argv[j];
    execv("/bin/python3", args);
  } else if (argc <= 2 && syscall(610, name, argv[1]) >= 0)
    return 0;
  perror(name);
  return 1;
}

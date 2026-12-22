/* Make udev 257's race certain: udevadm sends its message 5 ms after it
 * connected, udevd asks for the sender's credentials 20 ms after it accepted. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

int connect(int fd, const struct sockaddr *address, socklen_t size) {
    int (*real)(int, const struct sockaddr *, socklen_t) = dlsym(RTLD_NEXT, "connect");
    int result = real(fd, address, size);
    if (address->sa_family == AF_UNIX && !strcmp(((const struct sockaddr_un *)address)->sun_path, "/run/udev/control"))
        usleep(5000);
    return result;
}

int setsockopt(int fd, int level, int name, const void *value, socklen_t size) {
    int (*real)(int, int, int, const void *, socklen_t) = dlsym(RTLD_NEXT, "setsockopt");
    struct sockaddr_storage address;
    socklen_t length = sizeof(address);
    if (level == SOL_SOCKET && name == SO_PASSCRED && !getsockname(fd, (struct sockaddr *)&address, &length)
        && !strcmp(((struct sockaddr_un *)&address)->sun_path, "/run/udev/control"))
        usleep(20000);
    return real(fd, level, name, value, size);
}

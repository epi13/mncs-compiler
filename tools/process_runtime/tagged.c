// Distinct bounded payloads expose accidental sharing across live grants.
#include <string.h>
#include <unistd.h>
int main(void) {
    unsigned char data[4096];
    memset(data, TAG, sizeof data);
    if (write(1, data, sizeof data) != sizeof data) return 1;
    if (write(2, data, sizeof data) != sizeof data) return 2;
    return 0;
}

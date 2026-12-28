#include <stddef.h>
#include <stdint.h>

// Providers in dependency order followed by the target source.
int compile_project(char **paths, int count, char *target, uint8_t image[4096], size_t *len);

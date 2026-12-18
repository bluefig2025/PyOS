#pragma once
#include <stdint.h>
#include <stdio.h>
uint32_t net_rand(void);
#define LWIP_RAND() net_rand()
#define LWIP_PLATFORM_DIAG(x) do {printf x;} while (0)

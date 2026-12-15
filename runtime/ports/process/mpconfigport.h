// Same language core as the supervisor. No filesystem or kernel bindings.
#include "../pyos/mpconfigport.h"
#undef MICROPY_ENABLE_EXTERNAL_IMPORT
#define MICROPY_ENABLE_EXTERNAL_IMPORT (0)

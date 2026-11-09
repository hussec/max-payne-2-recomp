/* Max Payne 2 does not use DirectShow: its intro movies are Bink (.bik) through binkw32.dll, which is
 * lifted with the game.  Keep the HLE table empty so the loader has a provider for any stray DSHOW import
 * and the host still links without the MP1 movie player. */
#include "host.h"

int g_intro_skip = 1;

void host_movie_sleep(uint32_t ms)
{
    (void)ms;
}

HleDef hle_dshow[] = {
    {NULL, NULL, 0, 0, NULL},
};

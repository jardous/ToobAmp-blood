#include <lv2/core/lv2.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include "ports.h"

extern int32_t toob_process(uint32_t, double, float*, size_t, double*, size_t,
                            const double*, size_t);
extern uint32_t blood_last_trap_code(void);

typedef struct {
    double fs, state[27];
    float *ports[15];
    uint32_t kind;
} Effect;

/** Allocate all persistent storage before the host starts streaming. */
static LV2_Handle create(const LV2_Descriptor *d, double fs, const char *path,
                         const LV2_Feature *const *features) {
    (void)path;
    (void)features;
    if (!isfinite(fs) || fs < 8000 || fs > 768000) return NULL;
    Effect *e = calloc(1, sizeof *e);
    if (e) {
        e->fs = fs;
        e->kind = !strcmp(d->URI, URI0) ? 0 : !strcmp(d->URI, URI1) ? 1 : 2;
    }
    return e;
}

/** Retain host-owned audio and control buffers until reconnected. */
static void connect_port(LV2_Handle handle, uint32_t port, void *data) {
    Effect *e = handle;
    if (port < 15) e->ports[port] = data;
}

/** Clear history when transport restarts. */
static void activate(LV2_Handle handle) {
    Effect *e = handle;
    memset(e->state, 0, sizeof e->state);
}

/** Use one mutable audio slice so hosts can safely alias input and output. */
static void run(LV2_Handle handle, uint32_t n) {
    Effect *e = handle;
    float *out = e->ports[1];
    if (!n) return;
    double p[13] = {0};
    const unsigned count[] = {4, 6, 13};
    for (unsigned i = 0; i < count[e->kind]; ++i) {
        const double *range = limits[e->kind][i];
        const float *port = e->ports[i + 2];
        p[i] = port && isfinite(*port) ? fmin(range[1], fmax(range[0], *port)) : range[2];
    }
    if (out != e->ports[0]) memmove(out, e->ports[0], n * sizeof(float));
    int ok = toob_process(e->kind, e->fs, out, n, e->state, 27, p, 13);
    if (blood_last_trap_code() || !ok) {
        memset(out, 0, n * sizeof(float));
        activate(handle);
    }
}

/** Publish stable, independent identities to avoid replacing upstream presets. */
LV2_SYMBOL_EXPORT const LV2_Descriptor *lv2_descriptor(uint32_t index) {
    static const LV2_Descriptor plugins[] = {
        {URI0, create, connect_port, activate, run, NULL, free, NULL},
        {URI1, create, connect_port, activate, run, NULL, free, NULL},
        {URI2, create, connect_port, activate, run, NULL, free, NULL},
    };
    return index < 3 ? &plugins[index] : NULL;
}

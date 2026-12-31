#include <lv2/core/lv2.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include "ports.h"

extern int32_t toob_process(uint32_t, double, float*, size_t, double*, size_t,
                            const double*, size_t);
extern uint32_t blood_last_trap_code(void);
extern int32_t toob_space(uint32_t, double, float*, size_t, float*, size_t, double*, size_t,
                          const double*, size_t);
extern int32_t toob_mix(double, float*, size_t, float*, size_t, double*, size_t,
                        const double*, size_t);
extern int32_t toob_tonestack(double, float*, size_t, double*, size_t,
                              const double*, size_t);
extern int32_t toob_powerstage(double, float*, size_t, double*, size_t,
                               const double*, size_t);

typedef struct {
    double fs;
    size_t length;
    float *ports[64];
    uint32_t kind;
    double state[];
} Effect;

/** Allocate all persistent storage before the host starts streaming. */
static LV2_Handle create(const LV2_Descriptor *d, double fs, const char *path,
                         const LV2_Feature *const *features) {
    (void)path;
    (void)features;
    if (!isfinite(fs) || fs < 8000 || fs > 768000) return NULL;
    unsigned id = 0;
    while (id < PLUGINS && lv2_descriptor(id) != d) ++id;
    if (id == PLUGINS) return NULL;
    size_t length = id == 4 ? (size_t)(fs * 3) + 2 : 27;
    if (id >= 11 && id <= 13) length = 1058 + (size_t)(fs * 0.05);
    if (id == 14) length = 44 + 24 * (24 + (size_t)(fs * 1617 / 44100));
    if (id == 17 || id == 18) length = 32;
    if (id == 19) length = 30 + (size_t)(fs / 2000);
    if (id == 20) length = 29;
    if (id == 21) length = 300;
    Effect *e = calloc(1, sizeof *e + sizeof(double) * (length + 27));
    if (e) {
        e->fs = fs;
        e->kind = id;
        e->length = length;
    }
    return e;
}

/** Retain host-owned audio and control buffers until reconnected. */
static void connect_port(LV2_Handle handle, uint32_t port, void *data) {
    Effect *e = handle;
    if (port < 64) e->ports[port] = data;
}

/** Clear history when transport restarts. */
static void activate(LV2_Handle handle) {
    Effect *e = handle;
    memset(e->state, 0, (e->length + 27) * sizeof(double));
}

/** Use one mutable audio slice so hosts can safely alias input and output. */
static void run(LV2_Handle handle, uint32_t n) {
    Effect *e = handle;
    float *out = e->ports[1];
    if (!n) return;
    double p[MAX_CONTROLS] = {0};
    const unsigned kernel[PLUGINS] = {0, 1, 2, 4, 5, 6, 7, 0, 0, 2, 7, 0, 0, 0, 0, 8, 8, 9, 10, 11, 0, 0};
    const int stereo = audio[e->kind] == 4;
    float *right = audio[e->kind] > 2 ? e->ports[audio[e->kind] - 1] : NULL;
    for (unsigned i = 0; i < count[e->kind]; ++i) {
        const double *range = limits[e->kind][i];
        const float *port = e->ports[i + audio[e->kind]];
        p[i] = port && isfinite(*port) ? fmin(range[1], fmax(range[0], *port)) : range[2];
    }
    if (stereo) {
        for (size_t i = 0; i < n; ++i) {
            float l = e->ports[0][i], r = e->ports[2][i];
            out[i] = l;
            right[i] = r;
        }
    } else if (out != e->ports[0]) memmove(out, e->ports[0], n * sizeof(float));
    int ok;
    if (e->kind >= 11 && e->kind <= 14)
        ok = toob_space(e->kind, e->fs, out, n, right, right ? n : 0, e->state, e->length, p, MAX_CONTROLS);
    else if (e->kind == 7)
        ok = toob_mix(e->fs, out, n, right, n, e->state, 27, p, MAX_CONTROLS);
    else if (e->kind == 20)
        ok = toob_tonestack(e->fs, out, n, e->state, e->length, p, MAX_CONTROLS);
    else if (e->kind == 21)
        ok = toob_powerstage(e->fs, out, n, e->state, e->length, p, MAX_CONTROLS);
    else
        ok = toob_process(kernel[e->kind], e->fs, out, n, e->state, e->length, p, MAX_CONTROLS);
    ok = !blood_last_trap_code() && ok;
    if (ok && stereo && e->kind != 7 && e->kind != 14) {
        unsigned id = kernel[e->kind];
        ok = toob_process(id == 0 ? 3 : id, e->fs, right, n, e->state + e->length, 27, p, MAX_CONTROLS);
        ok = !blood_last_trap_code() && ok;
    }
    if (!ok) {
        memset(out, 0, n * sizeof(float));
        if (right) memset(right, 0, n * sizeof(float));
        activate(handle);
    }
}

/** Publish stable, independent identities to avoid replacing upstream presets. */
LV2_SYMBOL_EXPORT const LV2_Descriptor *lv2_descriptor(uint32_t index) {
    static const LV2_Descriptor plugins[] = {
#define ENTRY(uri) {uri, create, connect_port, activate, run, NULL, free, NULL}
        ENTRIES
    };
    return index < PLUGINS ? &plugins[index] : NULL;
}

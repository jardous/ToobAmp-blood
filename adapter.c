#include <lv2/core/lv2.h>
#include <lv2/atom/atom.h>
#include <lv2/atom/forge.h>
#include <lv2/atom/util.h>
#include <lv2/patch/patch.h>
#include <lv2/state/state.h>
#include <lv2/units/units.h>
#include <lv2/urid/urid.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ports.h"

extern int32_t toob_process(uint32_t, double, float*, size_t, double*, size_t,
                            const double*, size_t);
extern int32_t toob_space(uint32_t, double, float*, size_t, float*, size_t, double*, size_t,
                          const double*, size_t);
extern int32_t toob_mix(double, float*, size_t, float*, size_t, double*, size_t,
                        const double*, size_t);
extern int32_t toob_tonestack(double, float*, size_t, double*, size_t,
                              const double*, size_t);
extern int32_t toob_powerstage(double, float*, size_t, double*, size_t,
                               const double*, size_t);
extern int32_t toob_spectrum(double, float*, size_t, double*, size_t, const double*, size_t);
extern int32_t toob_tuner(double, float*, size_t, double*, size_t, const double*, size_t);
extern uint32_t blood_last_trap_code(void);

extern void *toob_pitch_create(int);
extern void toob_pitch_destroy(void *);
extern double toob_pitch_detect(void *, const float *, float);
extern void *toob_spectrum_create(int, double);
extern void toob_spectrum_destroy(void *);
extern int toob_spectrum_calculate(void *, const double *, size_t, size_t,
                                   float, float, float, int,
                                   char *, size_t, char *, size_t);

#define MAX_PORTS 64
#define SPECTRUM_BLOCK 16384
#define SPECTRUM_SVG 32768
#define TUNER_RING 32768
#define TUNER_FFT 4096

enum {
    K_SPECTRUM = 22, K_TUNER, K_CONV, K_CONV_STEREO, K_CABIR, K_NAM, K_ML,
    K_PLAYER, K_RECORD_MONO, K_RECORD_STEREO, K_LOOPER_ONE, K_LOOPER_FOUR
};

enum {
    NOTIFY_FILE1 = 1, NOTIFY_FILE2 = 2, NOTIFY_FILE3 = 4,
    NOTIFY_MODEL = 8, NOTIFY_FREQ = 16, NOTIFY_AUDIO = 32,
    NOTIFY_SEEK = 64
};

typedef struct {
    LV2_URID atom_Sequence, atom_Object, atom_URID, atom_Path, atom_String;
    LV2_URID atom_Tuple, atom_Bool, atom_Float, atom_Int, atom_Double;
    LV2_URID patch_Set, patch_Get, patch_property, patch_value, patch_accept;
    LV2_URID units_Frame;
    LV2_URID spectrumResponse, spectrumEnable;
    LV2_URID impulseFile, cabFile1, cabFile2, cabFile3;
    LV2_URID mlModelFile, namModelFile, audioFile, seek;
    LV2_URID frequencyResponseVector;
    LV2_URID state_StateChanged;
} Urids;

typedef struct {
    double fs;
    size_t length;
    float *ports[MAX_PORTS];
    uint32_t kind;
    void *native;
    char *scratch;
    LV2_URID_Map *map;
    Urids urids;
    LV2_Atom_Forge forge;
    int forge_active;
    LV2_Atom_Forge_Frame out_frame;
    unsigned notify;
    int state_changed;
    int load_pending;
    float pending_seek;
    char file1[1024];
    char file2[1024];
    char file3[1024];
    double state[];
} Effect;

/** Map all atom, patch, state and file property URIDs once at instantiation. */
static void map_urids(Effect *e, LV2_URID_Map *map) {
    e->map = map;
    if (!map) return;
    LV2_URID (*m)(LV2_URID_Map_Handle, const char *) = map->map;
    LV2_URID_Map_Handle h = map->handle;
    e->urids.atom_Sequence = m(h, LV2_ATOM__Sequence);
    e->urids.atom_Object = m(h, LV2_ATOM__Object);
    e->urids.atom_URID = m(h, LV2_ATOM__URID);
    e->urids.atom_Path = m(h, LV2_ATOM__Path);
    e->urids.atom_String = m(h, LV2_ATOM__String);
    e->urids.atom_Tuple = m(h, LV2_ATOM__Tuple);
    e->urids.atom_Bool = m(h, LV2_ATOM__Bool);
    e->urids.atom_Float = m(h, LV2_ATOM__Float);
    e->urids.atom_Int = m(h, LV2_ATOM__Int);
    e->urids.atom_Double = m(h, LV2_ATOM__Double);
    e->urids.patch_Set = m(h, LV2_PATCH__Set);
    e->urids.patch_Get = m(h, LV2_PATCH__Get);
    e->urids.patch_property = m(h, LV2_PATCH__property);
    e->urids.patch_value = m(h, LV2_PATCH__value);
    e->urids.patch_accept = m(h, LV2_PATCH__accept);
    e->urids.units_Frame = m(h, LV2_UNITS__frame);
    e->urids.spectrumResponse = m(h, "http://two-play.com/plugins/toob#spectrumResponse");
    e->urids.spectrumEnable = m(h, "http://two-play.com/plugins/toob#spectrumEnable");
    e->urids.impulseFile = m(h, "http://two-play.com/plugins/toob-impulse#impulseFile");
    e->urids.cabFile1 = m(h, "http://two-play.com/plugins/toob-cab-ir#impulseFile");
    e->urids.cabFile2 = m(h, "http://two-play.com/plugins/toob-cab-ir#impulseFile2");
    e->urids.cabFile3 = m(h, "http://two-play.com/plugins/toob-cab-ir#impulseFile3");
    e->urids.mlModelFile = m(h, "http://two-play.com/plugins/toob-ml#modelFile");
    e->urids.namModelFile = m(h, "http://two-play.com/plugins/toob-nam#modelFile");
    e->urids.audioFile = m(h, "http://two-play.com/plugins/toob-player#audioFile");
    e->urids.seek = m(h, "http://two-play.com/plugins/toob-player#seek");
    e->urids.frequencyResponseVector = m(h, "http://two-play.com/plugins/toob#frequencyResponseVector");
    e->urids.state_StateChanged = m(h, LV2_STATE__StateChanged);
    lv2_atom_forge_init(&e->forge, map);
}

/** Compute persistent Blood state length for each plugin kind. */
static size_t state_size(unsigned kind, double fs) {
    switch (kind) {
    case 4: return (size_t)(fs * 3) + 2;
    case 11: case 12: case 13: return 1058 + (size_t)(fs * 0.05);
    case 14: return 44 + 24 * (24 + (size_t)(fs * 1617 / 44100));
    case 17: case 18: return 32;
    case 19: return 30 + (size_t)(fs / 2000);
    case 20: return 29;
    case 21: return 300;
    case K_SPECTRUM: return 16 + SPECTRUM_BLOCK + (size_t)(fs * 0.5);
    case K_TUNER: return 32896;
    case K_CONV: case K_CONV_STEREO: case K_CABIR: return 256;
    case K_NAM: case K_ML: case K_PLAYER: return 256;
    case K_RECORD_MONO: case K_RECORD_STEREO: return 256;
    case K_LOOPER_ONE: case K_LOOPER_FOUR: return 256;
    default: return 27;
    }
}

/** Allocate all persistent storage and native analysis services before streaming. */
static LV2_Handle create(const LV2_Descriptor *d, double fs, const char *path,
                         const LV2_Feature *const *features) {
    (void)path;
    if (!isfinite(fs) || fs < 8000 || fs > 768000) return NULL;
    unsigned id = 0;
    while (id < PLUGINS && lv2_descriptor(id) != d) ++id;
    if (id == PLUGINS) return NULL;
    size_t length = state_size(id, fs);
    Effect *e = calloc(1, sizeof *e + sizeof(double) * (length + 27));
    if (!e) return NULL;
    e->fs = fs;
    e->kind = id;
    e->length = length;
    const LV2_URID_Map *map = NULL;
    for (size_t i = 0; features && features[i]; ++i)
        if (!strcmp(features[i]->URI, LV2_URID__map))
            map = (const LV2_URID_Map *)features[i]->data;
    map_urids(e, (LV2_URID_Map *)map);
    if (id == K_SPECTRUM) {
        e->native = toob_spectrum_create(SPECTRUM_BLOCK, fs);
        e->scratch = malloc(2 * SPECTRUM_SVG);
    } else if (id == K_TUNER) {
        double sub = fs;
        while (sub > 24000.0) sub /= 2.0;
        e->native = toob_pitch_create((int)sub);
        e->scratch = malloc(TUNER_FFT * sizeof(float));
    }
    if ((id == K_SPECTRUM || id == K_TUNER) && (!e->native || !e->scratch)) {
        if (e->native) {
            if (id == K_SPECTRUM) toob_spectrum_destroy(e->native);
            else toob_pitch_destroy(e->native);
        }
        free(e->scratch);
        free(e);
        return NULL;
    }
    return e;
}

/** Retain host-owned audio and control buffers until reconnected. */
static void connect_port(LV2_Handle handle, uint32_t port, void *data) {
    Effect *e = handle;
    if (port < MAX_PORTS) e->ports[port] = data;
}

/** Clear history when transport restarts and restore default output values. */
static void activate(LV2_Handle handle) {
    Effect *e = handle;
    memset(e->state, 0, (e->length + 27) * sizeof(double));
    e->notify = 0;
    e->state_changed = 0;
    if (e->kind == K_TUNER) e->state[87] = -1.0;
    for (unsigned i = 0; i < output_count[e->kind]; ++i) {
        float *p = e->ports[output_ports[e->kind][i]];
        if (p) *p = (float)output_defaults[e->kind][i];
    }
}

/** Forge an empty sequence header for the notification port. */
static void begin_atom_output(Effect *e) {
    e->forge_active = 0;
    int out = atom_out[e->kind];
    if (out < 0 || !e->map) return;
    LV2_Atom_Sequence *seq = (LV2_Atom_Sequence *)(void *)e->ports[out];
    if (!seq || seq->atom.size < sizeof(LV2_Atom_Sequence)) return;
    uint32_t capacity = seq->atom.size;
    lv2_atom_forge_set_buffer(&e->forge, (uint8_t *)seq, capacity);
    lv2_atom_forge_sequence_head(&e->forge, &e->out_frame, e->urids.units_Frame);
    e->forge_active = 1;
}

/** Close the notification sequence. */
static void end_atom_output(Effect *e) {
    if (e->forge_active) {
        lv2_atom_forge_pop(&e->forge, &e->out_frame);
        e->forge_active = 0;
    }
}

/** Extract a string or path atom body without assuming null termination. */
static void atom_string(const LV2_Atom *atom, char *out, size_t cap) {
    out[0] = 0;
    if (!atom || cap < 2) return;
    size_t n = atom->size;
    const char *s = (const char *)LV2_ATOM_BODY_CONST(atom);
    while (n > 0 && s[n - 1] == 0) --n;
    if (n >= cap) n = cap - 1;
    memcpy(out, s, n);
    out[n] = 0;
}

/** Forge patch:Set with a path value. */
static void put_patch_path(Effect *e, LV2_URID property, const char *value) {
    if (!e->forge_active || !property) return;
    lv2_atom_forge_frame_time(&e->forge, 0);
    LV2_Atom_Forge_Frame frame;
    lv2_atom_forge_object(&e->forge, &frame, 0, e->urids.patch_Set);
    lv2_atom_forge_key(&e->forge, e->urids.patch_property);
    lv2_atom_forge_urid(&e->forge, property);
    lv2_atom_forge_key(&e->forge, e->urids.patch_value);
    lv2_atom_forge_path(&e->forge, value, (uint32_t)strlen(value) + 1);
    lv2_atom_forge_pop(&e->forge, &frame);
}

/** Forge patch:Set with a spectrum SVG tuple value. */
static void put_spectrum_response(Effect *e, const char *svg, const char *hold) {
    if (!e->forge_active || !e->urids.spectrumResponse) return;
    lv2_atom_forge_frame_time(&e->forge, 0);
    LV2_Atom_Forge_Frame frame, tuple;
    lv2_atom_forge_object(&e->forge, &frame, 0, e->urids.patch_Set);
    lv2_atom_forge_key(&e->forge, e->urids.patch_property);
    lv2_atom_forge_urid(&e->forge, e->urids.spectrumResponse);
    lv2_atom_forge_key(&e->forge, e->urids.patch_value);
    lv2_atom_forge_tuple(&e->forge, &tuple);
    lv2_atom_forge_string(&e->forge, svg, (uint32_t)strlen(svg));
    lv2_atom_forge_string(&e->forge, hold, (uint32_t)strlen(hold));
    lv2_atom_forge_pop(&e->forge, &tuple);
    lv2_atom_forge_pop(&e->forge, &frame);
}

/** Dispatch one patch:Set property to plugin state. */
static void patch_set(Effect *e, LV2_URID property, const LV2_Atom *value) {
    if (!property || !value) return;
    Urids *u = &e->urids;
    if (e->kind == K_SPECTRUM && property == u->spectrumEnable) {
        int enabled = ((const LV2_Atom_Bool *)value)->body != 0;
        e->state[3] += enabled ? 1.0 : -1.0;
        return;
    }
    if ((e->kind == K_CONV || e->kind == K_CONV_STEREO) && property == u->impulseFile) {
        char name[1024];
        atom_string(value, name, sizeof name);
        if (strcmp(name, e->file1)) {
            strcpy(e->file1, name);
            e->notify |= NOTIFY_FILE1;
            e->state_changed = 1;
            e->load_pending = 1;
        }
        return;
    }
    if (e->kind == K_CABIR && (property == u->cabFile1 || property == u->cabFile2 ||
                                property == u->cabFile3)) {
        char name[1024];
        atom_string(value, name, sizeof name);
        char *dst = property == u->cabFile1 ? e->file1 :
                    property == u->cabFile2 ? e->file2 : e->file3;
        if (strcmp(name, dst)) {
            strcpy(dst, name);
            e->notify |= property == u->cabFile1 ? NOTIFY_FILE1 :
                         property == u->cabFile2 ? NOTIFY_FILE2 : NOTIFY_FILE3;
            e->state_changed = 1;
            e->load_pending = 1;
        }
        return;
    }
    if ((e->kind == K_ML && property == u->mlModelFile) ||
        (e->kind == K_NAM && property == u->namModelFile)) {
        char name[1024];
        atom_string(value, name, sizeof name);
        if (strcmp(name, e->file1)) {
            strcpy(e->file1, name);
            e->notify |= NOTIFY_MODEL;
            e->state_changed = 1;
            e->load_pending = 1;
        }
        return;
    }
    if ((e->kind == K_PLAYER || e->kind == K_RECORD_MONO || e->kind == K_RECORD_STEREO) &&
        property == u->audioFile) {
        char name[1024];
        atom_string(value, name, sizeof name);
        if (strcmp(name, e->file1)) {
            strcpy(e->file1, name);
            e->notify |= NOTIFY_AUDIO;
            e->state_changed = 1;
            e->load_pending = 1;
        }
        return;
    }
    if (e->kind == K_PLAYER && property == u->seek) {
        if (value->type == u->atom_Float && value->size >= 4)
            e->pending_seek = ((const LV2_Atom_Float *)value)->body;
        else if (value->type == u->atom_Double && value->size >= 8)
            e->pending_seek = (float)((const LV2_Atom_Double *)value)->body;
        e->notify |= NOTIFY_SEEK;
        return;
    }
}

/** Dispatch patch:Get by queuing a notification for the property. */
static void patch_get(Effect *e, LV2_URID property) {
    Urids *u = &e->urids;
    if (property == 0) {
        e->notify |= NOTIFY_FILE1 | NOTIFY_FILE2 | NOTIFY_FILE3 | NOTIFY_MODEL | NOTIFY_AUDIO;
        return;
    }
    if (e->kind == K_CONV && property == u->impulseFile) e->notify |= NOTIFY_FILE1;
    if (e->kind == K_CABIR) {
        if (property == u->cabFile1) e->notify |= NOTIFY_FILE1;
        if (property == u->cabFile2) e->notify |= NOTIFY_FILE2;
        if (property == u->cabFile3) e->notify |= NOTIFY_FILE3;
    }
    if ((e->kind == K_ML && property == u->mlModelFile) ||
        (e->kind == K_NAM && property == u->namModelFile)) e->notify |= NOTIFY_MODEL;
    if (e->kind == K_ML && property == u->frequencyResponseVector) e->notify |= NOTIFY_FREQ;
    if ((e->kind == K_PLAYER || e->kind == K_RECORD_MONO || e->kind == K_RECORD_STEREO) &&
        property == u->audioFile) e->notify |= NOTIFY_AUDIO;
}

/** Read and apply host patch messages on the atom input port. */
static void handle_atom_input(Effect *e) {
    int in = atom_in[e->kind];
    if (in < 0 || !e->map) return;
    LV2_Atom_Sequence *seq = (LV2_Atom_Sequence *)(void *)e->ports[in];
    if (!seq) return;
    LV2_ATOM_SEQUENCE_FOREACH(seq, ev) {
        if (!lv2_atom_forge_is_object_type(&e->forge, ev->body.type)) continue;
        const LV2_Atom_Object *obj = (const LV2_Atom_Object *)&ev->body;
        const LV2_Atom *property = NULL, *value = NULL, *accept = NULL;
        if (obj->body.otype == e->urids.patch_Set) {
            lv2_atom_object_get(obj, e->urids.patch_property, &property,
                                e->urids.patch_value, &value, 0);
            if (property && value && property->type == e->urids.atom_URID)
                patch_set(e, ((const LV2_Atom_URID *)property)->body, value);
        } else if (obj->body.otype == e->urids.patch_Get) {
            lv2_atom_object_get(obj, e->urids.patch_accept, &accept,
                                e->urids.patch_property, &property, 0);
            const LV2_Atom *key = accept ? accept : property;
            if (key && key->type == e->urids.atom_URID)
                patch_get(e, ((const LV2_Atom_URID *)key)->body);
        }
    }
}

/** Write pending patch notifications to the atom output port. */
static void write_notifications(Effect *e) {
    if (!e->forge_active) return;
    Urids *u = &e->urids;
    if (e->state_changed) {
        e->state_changed = 0;
        if (u->state_StateChanged) {
            lv2_atom_forge_frame_time(&e->forge, 0);
            LV2_Atom_Forge_Frame frame;
            lv2_atom_forge_object(&e->forge, &frame, 0, u->state_StateChanged);
            lv2_atom_forge_pop(&e->forge, &frame);
        }
    }
    if (e->notify & NOTIFY_FILE1) {
        e->notify &= ~NOTIFY_FILE1;
        put_patch_path(e, e->kind == K_CABIR ? u->cabFile1 : u->impulseFile, e->file1);
    }
    if (e->notify & NOTIFY_FILE2) {
        e->notify &= ~NOTIFY_FILE2;
        put_patch_path(e, u->cabFile2, e->file2);
    }
    if (e->notify & NOTIFY_FILE3) {
        e->notify &= ~NOTIFY_FILE3;
        put_patch_path(e, u->cabFile3, e->file3);
    }
    if (e->notify & NOTIFY_MODEL) {
        e->notify &= ~NOTIFY_MODEL;
        put_patch_path(e, e->kind == K_NAM ? u->namModelFile : u->mlModelFile, e->file1);
    }
    if (e->notify & NOTIFY_AUDIO) {
        e->notify &= ~NOTIFY_AUDIO;
        put_patch_path(e, u->audioFile, e->file1);
    }
}

/** Process the rolling spectrum analyzer through Blood and its FFT service. */
static int run_spectrum(Effect *e, uint32_t n) {
    float *in = e->ports[audio_in_l[e->kind]];
    float *out = e->ports[audio_out_l[e->kind]];
    if (!in || !out) return 0;
    if (out != in) memmove(out, in, n * sizeof(float));
    double p[MAX_CONTROLS] = {0};
    for (unsigned i = 0; i < count[e->kind]; ++i) {
        const double *range = limits[e->kind][i];
        const float *port = e->ports[control_ports[e->kind][i]];
        p[i] = port && isfinite(*port) ? fmin(range[1], fmax(range[0], *port)) : range[2];
    }
    int ok = toob_spectrum(e->fs, out, n, e->state, e->length, p, MAX_CONTROLS);
    ok = !blood_last_trap_code() && ok;
    if (ok && e->state[8] > 0.5 && e->state[2] > 1.5) {
        e->state[8] = 0.0;
        if (e->state[3] != 0.0 && e->native) {
            char *svg = e->scratch, *hold = e->scratch + SPECTRUM_SVG;
            int reset = e->state[4] > 0.5;
            e->state[4] = 0.0;
            int good = toob_spectrum_calculate(
                e->native, e->state + 16, e->length - 16,
                (size_t)e->state[0], (float)p[0], (float)p[1], (float)p[2],
                reset, svg, SPECTRUM_SVG, hold, SPECTRUM_SVG);
            if (good) put_spectrum_response(e, svg, hold);
        }
        e->state[2] = 0.0;
    }
    return ok;
}

/** Process the chromatic tuner and run its pitch detection service. */
static int run_tuner(Effect *e, uint32_t n) {
    float *in = e->ports[audio_in_l[e->kind]];
    float *out = e->ports[audio_out_l[e->kind]];
    if (!in || !out) return 0;
    if (out != in) memmove(out, in, n * sizeof(float));
    double p[MAX_CONTROLS] = {0};
    for (unsigned i = 0; i < count[e->kind]; ++i) {
        const double *range = limits[e->kind][i];
        const float *port = e->ports[control_ports[e->kind][i]];
        p[i] = port && isfinite(*port) ? fmin(range[1], fmax(range[0], *port)) : range[2];
    }
    int ok = toob_tuner(e->fs, out, n, e->state, e->length, p, MAX_CONTROLS);
    ok = !blood_last_trap_code() && ok;
    if (ok && e->state[85] > 0.5) {
        e->state[85] = 0.0;
        float hz = 0.0f;
        if (e->native) {
            size_t head = (size_t)e->state[86];
            size_t start = head >= TUNER_FFT ? head - TUNER_FFT : head + TUNER_RING - TUNER_FFT;
            float *buf = (float *)e->scratch;
            for (size_t i = 0; i < TUNER_FFT; ++i) {
                size_t idx = start + i;
                if (idx >= TUNER_RING) idx -= TUNER_RING;
                buf[i] = (float)e->state[128 + idx];
            }
            float threshold = (float)pow(10.0, p[2] / 20.0);
            hz = (float)toob_pitch_detect(e->native, buf, threshold);
        }
        double midi = -1.0;
        if (hz != 0.0f) midi = log2((double)hz / p[1]) * 12.0 + 69.0;
        e->state[87] = midi;
    }
    float *freq = e->ports[output_ports[e->kind][0]];
    if (freq) *freq = (float)e->state[87];
    return ok;
}

/** Process one LV2 block through the Blood kernels and native services. */
static void run(LV2_Handle handle, uint32_t n) {
    Effect *e = handle;
    if (!n) return;
    begin_atom_output(e);
    handle_atom_input(e);
    int ok = 1;
    if (e->kind < 22) {
        float *out = e->ports[audio_out_l[e->kind]];
        float *in = e->ports[audio_in_l[e->kind]];
        if (!in || !out) { end_atom_output(e); return; }
        double p[MAX_CONTROLS] = {0};
        const unsigned kernel[22] = {0, 1, 2, 4, 5, 6, 7, 0, 0, 2, 7, 0, 0, 0, 0, 8, 8, 9, 10, 11, 0, 0};
        int stereo = audio_in_r[e->kind] >= 0 && audio_out_r[e->kind] >= 0;
        int has_right_out = audio_out_r[e->kind] >= 0;
        float *right = has_right_out ? e->ports[audio_out_r[e->kind]] : NULL;
        for (unsigned i = 0; i < count[e->kind]; ++i) {
            const double *range = limits[e->kind][i];
            const float *port = e->ports[control_ports[e->kind][i]];
            p[i] = port && isfinite(*port) ? fmin(range[1], fmax(range[0], *port)) : range[2];
        }
        if (stereo) {
            float *rin = e->ports[audio_in_r[e->kind]];
            for (size_t i = 0; i < n; ++i) {
                float l = in[i], r = rin ? rin[i] : 0.0f;
                out[i] = l;
                right[i] = r;
            }
        } else if (out != in) memmove(out, in, n * sizeof(float));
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
    } else if (e->kind == K_SPECTRUM) {
        ok = run_spectrum(e, n);
    } else if (e->kind == K_TUNER) {
        ok = run_tuner(e, n);
    } else {
        float *out = e->ports[audio_out_l[e->kind]];
        if (out) memset(out, 0, n * sizeof(float));
        float *right = audio_out_r[e->kind] >= 0 ? e->ports[audio_out_r[e->kind]] : NULL;
        if (right) memset(right, 0, n * sizeof(float));
    }
    if (!ok) {
        memset(e->state, 0, (e->length + 27) * sizeof(double));
        if (e->kind == K_TUNER) e->state[87] = -1.0;
    }
    write_notifications(e);
    end_atom_output(e);
}

/** Map a state path to an absolute host path when a host supports it. */
static const char *state_absolute(Effect *e, const LV2_Feature *const *features,
                                  const char *path, char *buf, size_t cap) {
    (void)e;
    if (!path[0]) return path;
    const LV2_State_Map_Path *map = NULL;
    const LV2_State_Free_Path *free_path = NULL;
    for (size_t i = 0; features && features[i]; ++i) {
        if (!strcmp(features[i]->URI, LV2_STATE__mapPath))
            map = (const LV2_State_Map_Path *)features[i]->data;
        else if (!strcmp(features[i]->URI, LV2_STATE__freePath))
            free_path = (const LV2_State_Free_Path *)features[i]->data;
    }
    if (!map) return path;
    char *mapped = map->absolute_path(map->handle, path);
    if (!mapped) return path;
    snprintf(buf, cap, "%s", mapped);
    if (free_path) free_path->free_path(free_path->handle, mapped);
    else free(mapped);
    return buf;
}

/** Save the current file property for state-capable plugins. */
static LV2_State_Status state_save(LV2_Handle handle, LV2_State_Store_Function store,
                                   LV2_State_Handle state, uint32_t flags,
                                   const LV2_Feature *const *features) {
    (void)flags;
    Effect *e = handle;
    Urids *u = &e->urids;
    struct { LV2_URID key; const char *value; } fields[3];
    unsigned n = 0;
    if (e->kind == K_CONV || e->kind == K_CONV_STEREO) {
        fields[n].key = u->impulseFile; fields[n].value = e->file1; ++n;
    } else if (e->kind == K_CABIR) {
        fields[n].key = u->cabFile1; fields[n].value = e->file1; ++n;
        fields[n].key = u->cabFile2; fields[n].value = e->file2; ++n;
        fields[n].key = u->cabFile3; fields[n].value = e->file3; ++n;
    } else if (e->kind == K_ML) {
        fields[n].key = u->mlModelFile; fields[n].value = e->file1; ++n;
    } else if (e->kind == K_NAM) {
        fields[n].key = u->namModelFile; fields[n].value = e->file1; ++n;
    } else if (e->kind == K_PLAYER || e->kind == K_RECORD_MONO || e->kind == K_RECORD_STEREO) {
        fields[n].key = u->audioFile; fields[n].value = e->file1; ++n;
    }
    const LV2_State_Map_Path *map = NULL;
    for (size_t i = 0; features && features[i]; ++i)
        if (!strcmp(features[i]->URI, LV2_STATE__mapPath))
            map = (const LV2_State_Map_Path *)features[i]->data;
    for (unsigned i = 0; i < n; ++i) {
        if (!fields[i].key) continue;
        const char *value = fields[i].value;
        char *abstract = NULL;
        if (map && value[0]) {
            abstract = map->abstract_path(map->handle, value);
            if (abstract) value = abstract;
        }
        LV2_URID type = value[0] ? u->atom_Path : u->atom_String;
        store(state, fields[i].key, value, strlen(value) + 1, type,
              LV2_STATE_IS_POD | LV2_STATE_IS_PORTABLE);
        if (abstract) {
            const LV2_State_Free_Path *free_path = NULL;
            for (size_t j = 0; features && features[j]; ++j)
                if (!strcmp(features[j]->URI, LV2_STATE__freePath))
                    free_path = (const LV2_State_Free_Path *)features[j]->data;
            if (free_path) free_path->free_path(free_path->handle, abstract);
            else free(abstract);
        }
    }
    return LV2_STATE_SUCCESS;
}

/** Restore file properties from host state. */
static LV2_State_Status state_restore(LV2_Handle handle, LV2_State_Retrieve_Function retrieve,
                                      LV2_State_Handle state, uint32_t flags,
                                      const LV2_Feature *const *features) {
    (void)flags;
    Effect *e = handle;
    Urids *u = &e->urids;
    struct { LV2_URID key; char *dst; } fields[3];
    unsigned n = 0;
    if (e->kind == K_CONV || e->kind == K_CONV_STEREO) {
        fields[n].key = u->impulseFile; fields[n].dst = e->file1; ++n;
    } else if (e->kind == K_CABIR) {
        fields[n].key = u->cabFile1; fields[n].dst = e->file1; ++n;
        fields[n].key = u->cabFile2; fields[n].dst = e->file2; ++n;
        fields[n].key = u->cabFile3; fields[n].dst = e->file3; ++n;
    } else if (e->kind == K_ML) {
        fields[n].key = u->mlModelFile; fields[n].dst = e->file1; ++n;
    } else if (e->kind == K_NAM) {
        fields[n].key = u->namModelFile; fields[n].dst = e->file1; ++n;
    } else if (e->kind == K_PLAYER || e->kind == K_RECORD_MONO || e->kind == K_RECORD_STEREO) {
        fields[n].key = u->audioFile; fields[n].dst = e->file1; ++n;
    }
    for (unsigned i = 0; i < n; ++i) {
        size_t size = 0;
        uint32_t type = 0, pflags = 0;
        const void *data = fields[i].key ?
            retrieve(state, fields[i].key, &size, &type, &pflags) : NULL;
        if (data) {
            char absolute[1024];
            fields[i].dst[0] = 0;
            snprintf(fields[i].dst, 1024, "%s", (const char *)data);
            const char *mapped = state_absolute(e, features, fields[i].dst, absolute, sizeof absolute);
            if (mapped != fields[i].dst) snprintf(fields[i].dst, 1024, "%s", mapped);
        } else if (e->kind != K_CONV && e->kind != K_CONV_STEREO) {
            fields[i].dst[0] = 0;
        }
    }
    e->notify |= NOTIFY_FILE1 | NOTIFY_FILE2 | NOTIFY_FILE3 | NOTIFY_MODEL | NOTIFY_AUDIO;
    e->state_changed = 1;
    e->load_pending = 1;
    return LV2_STATE_SUCCESS;
}

static const LV2_State_Interface state_interface = {state_save, state_restore};

/** Expose the optional state extension for all descriptors. */
static const void *extension_data(const char *uri) {
    if (!strcmp(uri, LV2_STATE__interface)) return &state_interface;
    return NULL;
}

/** Release per-instance native services and buffers. */
static void cleanup(LV2_Handle handle) {
    Effect *e = handle;
    if (e->native) {
        if (e->kind == K_SPECTRUM) toob_spectrum_destroy(e->native);
        else if (e->kind == K_TUNER) toob_pitch_destroy(e->native);
    }
    free(e->scratch);
    free(e);
}

/** Publish stable, independent identities to avoid replacing upstream presets. */
LV2_SYMBOL_EXPORT const LV2_Descriptor *lv2_descriptor(uint32_t index) {
    static const LV2_Descriptor plugins[] = {
#define ENTRY(uri) {uri, create, connect_port, activate, run, NULL, cleanup, extension_data}
        ENTRIES
    };
    return index < PLUGINS ? &plugins[index] : NULL;
}

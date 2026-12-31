#include <lv2/ui/ui.h>
#include <X11/Xlib.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ports.h"

enum { WIDTH = 480, TOP = 42, ROW = 32, START = 132, SPAN = 252 };
typedef struct {
    Display *display;
    Window window;
    GC gc;
    unsigned kind;
    int drag, dirty;
    float value[MAX_CONTROLS];
    LV2UI_Write_Function write;
    LV2UI_Controller host;
} Editor;

/** Draw the current host values only when controls or window contents change. */
static void draw(Editor *e) {
    Display *d = e->display;
    Window w = e->window;
    XClearWindow(d, w);
    XSetForeground(d, e->gc, 0xfed766);
    char title[96];
    int n = snprintf(title, sizeof title, "TooB Blood / %s", titles[e->kind]);
    XDrawString(d, w, e->gc, 14, 25, title, n);
    XDrawString(d, w, e->gc, 335, 25, "Right click to reset", 20);
    for (unsigned i = 0; i < count[e->kind]; ++i) {
        int y = TOP + ROW * i + 17;
        const double *range = limits[e->kind][i];
        const char *label = labels[e->kind][i];
        double fraction = (e->value[i] - range[0]) / (range[1] - range[0]);
        XSetForeground(d, e->gc, 0xe6e8ef);
        XDrawString(d, w, e->gc, 14, y, label, strlen(label));
        n = snprintf(title, sizeof title, "%.4g", e->value[i]);
        XDrawString(d, w, e->gc, 402, y, title, n);
        XSetForeground(d, e->gc, 0x344250);
        XFillRectangle(d, w, e->gc, START, y - 8, SPAN, 8);
        XSetForeground(d, e->gc, 0x6ee7c0);
        XFillRectangle(d, w, e->gc, START, y - 8, (unsigned)(SPAN * fraction), 8);
        XFillRectangle(d, w, e->gc, START + (int)(SPAN * fraction) - 2, y - 13, 4, 18);
    }
    XFlush(d);
    e->dirty = 0;
}

/** Send normalized slider positions to the host as native control values. */
static void change(Editor *e, int i, int x, int reset) {
    const double *range = limits[e->kind][i];
    double t = fmin(1, fmax(0, (x - START) / (double)SPAN));
    float value = reset ? range[2] : range[0] + t * (range[1] - range[0]);
    if ((e->kind == 7 && i >= 4) || ((e->kind == 0 || e->kind == 8) && i == 3)
            || (e->kind == 20 && i == 3)
            || (e->kind == 21 && (i == 3 || i == 9 || i == 16 || i == 12 || i == 19)))
        value = roundf(value);
    e->value[i] = value;
    e->write(e->host, control_ports[e->kind][i], sizeof value, 0, &value);
    e->dirty = 1;
}

/** Drain a bounded batch of X events on the UI thread. */
static int idle(LV2UI_Handle handle) {
    Editor *e = handle;
    for (int j = 0; j < 128 && XPending(e->display); ++j) {
        XEvent event;
        XNextEvent(e->display, &event);
        if (event.type == Expose) e->dirty = 1;
        if (event.type == ButtonPress && event.xbutton.y >= TOP) {
            int i = (event.xbutton.y - TOP) / ROW;
            if (i >= (int)count[e->kind]) continue;
            if (event.xbutton.button == Button1) e->drag = i;
            if (event.xbutton.button == Button1 || event.xbutton.button == Button3)
                change(e, i, event.xbutton.x, event.xbutton.button == Button3);
        }
        if (event.type == MotionNotify && e->drag >= 0)
            change(e, e->drag, event.xmotion.x, 0);
        if (event.type == ButtonRelease) e->drag = -1;
    }
    if (e->dirty) draw(e);
    return 0;
}

/** Embed a child window in the supplied LV2 parent. */
static LV2UI_Handle open_ui(const LV2UI_Descriptor *desc, const char *uri,
        const char *path, LV2UI_Write_Function write, LV2UI_Controller host,
        LV2UI_Widget *widget, const LV2_Feature *const *features) {
    (void)desc;
    (void)path;
    Window parent = 0;
    for (size_t i = 0; features && features[i]; ++i)
        if (!strcmp(features[i]->URI, LV2_UI__parent)) parent = (Window)features[i]->data;
#define ENTRY(uri) uri
    static const char *const uris[] = {ENTRIES};
    unsigned id = 0;
    while (id < PLUGINS && strcmp(uri, uris[id])) ++id;
    if (!parent || id == PLUGINS || !write) return NULL;
    Editor *e = calloc(1, sizeof *e);
    if (!e) return NULL;
    e->display = XOpenDisplay(NULL);
    if (!e->display) { free(e); return NULL; }
    e->kind = id;
    e->drag = -1;
    e->host = host;
    e->write = write;
    for (unsigned i = 0; i < count[id]; ++i) e->value[i] = limits[id][i][2];
    e->window = XCreateSimpleWindow(e->display, parent, 0, 0, WIDTH,
        TOP + count[id] * ROW + 8, 0, 0, 0x18202a);
    e->gc = XCreateGC(e->display, e->window, 0, NULL);
    XSelectInput(e->display, e->window, ExposureMask | ButtonPressMask |
                 ButtonReleaseMask | Button1MotionMask);
    XMapWindow(e->display, e->window);
    *widget = (LV2UI_Widget)e->window;
    draw(e);
    return e;
}

/** Follow host automation without echoing changes to the audio side. */
static void receive(LV2UI_Handle handle, uint32_t port, uint32_t size,
                    uint32_t format, const void *data) {
    Editor *e = handle;
    if (format || size != sizeof(float)) return;
    unsigned i = 0;
    while (i < count[e->kind] && control_ports[e->kind][i] != port) ++i;
    if (i >= count[e->kind]) return;
    const double *range = limits[e->kind][i];
    float value = *(const float *)data;
    if (!isfinite(value)) return;
    e->value[i] = fmin(range[1], fmax(range[0], value));
    e->dirty = 1;
}

/** Release all resources owned by this UI instance. */
static void close_ui(LV2UI_Handle handle) {
    Editor *e = handle;
    XFreeGC(e->display, e->gc);
    XDestroyWindow(e->display, e->window);
    XCloseDisplay(e->display);
    free(e);
}

/** Provide the event pump to hosts implementing the idle interface. */
static const void *extension(const char *uri) {
    static const LV2UI_Idle_Interface interface = {idle};
    return !strcmp(uri, LV2_UI__idleInterface) ? &interface : NULL;
}

/** Expose a shared editor for the generated port layouts. */
LV2_SYMBOL_EXPORT const LV2UI_Descriptor *lv2ui_descriptor(uint32_t index) {
    static const LV2UI_Descriptor ui = {
        "https://github.com/jardous/ToobAmp-blood#Editor", open_ui, close_ui, receive, extension
    };
    return index == 0 ? &ui : NULL;
}

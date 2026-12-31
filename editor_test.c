#include <X11/Xlib.h>
#include <assert.h>
#include <dlfcn.h>
#include <lv2/ui/ui.h>
#include "ports.h"

/** Capture slider writes, including the control port selected for stereo. */
static void capture(LV2UI_Controller controller, uint32_t index, uint32_t size,
                    uint32_t format, const void *data) {
    assert(size == sizeof(float) && !format && data);
    *(unsigned *)controller = index;
}

/** Embed each editor and simulate a right-click reset under Xvfb. */
int main(void) {
    Display *d = XOpenDisplay(NULL);
    assert(d);
    Window parent = XCreateSimpleWindow(d, DefaultRootWindow(d), 0, 0, 500, 500, 0, 0, 0);
    XMapWindow(d, parent);
    XSync(d, False);
    LV2_Feature feature = { LV2_UI__parent, (void *)parent };
    const LV2_Feature *features[] = { &feature, NULL };
    void *lib = dlopen("build/ToobAmp-blood.lv2/editor.so", RTLD_NOW);
    assert(lib);
    LV2UI_DescriptorFunction get = (LV2UI_DescriptorFunction)dlsym(lib, "lv2ui_descriptor");
    assert(get && !get(1));
    const LV2UI_Descriptor *ui = get(0);
    const LV2UI_Idle_Interface *pump = ui->extension_data(LV2_UI__idleInterface);
#define ENTRY(name) name
    const char *uris[] = { ENTRIES };
    for (unsigned id = 0; id < PLUGINS; ++id) {
        LV2UI_Widget widget;
        unsigned received = 0;
        LV2UI_Handle handle = ui->instantiate(ui, uris[id], "", capture, &received, &widget, features);
        assert(handle && widget);
        float value = 0.4f;
        unsigned first = control_ports[id][0];
        ui->port_event(handle, first, sizeof value, 0, &value);
        assert(!received);
        XEvent event = {0};
        event.xbutton.type = ButtonPress;
        event.xbutton.window = (Window)widget;
        event.xbutton.button = Button3;
        event.xbutton.y = 50;
        XSendEvent(d, (Window)widget, False, ButtonPressMask, &event);
        XSync(d, False);
        assert(pump->idle(handle) == 0);
        assert(received == first);
        ui->cleanup(handle);
    }
    dlclose(lib);
    XDestroyWindow(d, parent);
    XCloseDisplay(d);
}

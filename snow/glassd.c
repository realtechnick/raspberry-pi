/* glassd — the droplets board's glass presenter.
 *
 * A zwlr_layer_shell_v1 surface on the TOP layer showing
 * ~/board/droplets/fg.png (the droplets foreground: glass
 * bubbles at flat alpha, thread lines, captions, title) over
 * bubbled's animated middle layer and the swaybg background.
 * The image is static between board renders (~1/min): glassd
 * polls the file's mtime and re-presents when it changes.
 * Buffer follows the mode (2026-12-18): native 3840x2160
 * 1:1 normally — words and glass at true 4K — and the old
 * 1920x1080 buffer + viewporter destination (the snowd
 * trick) when performance mode is on.
 * If this client dies the glass simply vanishes (the bg and
 * animation remain) — boardd's composite mode is the fallback.
 */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#include <stdint.h>
#include <time.h>
#include <unistd.h>
#include <poll.h>
#include <ctype.h>
#include <dirent.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <wayland-client.h>
#include <cairo/cairo.h>

#include "wlr-layer-shell-unstable-v1-client-protocol.h"
#include "viewporter-client-protocol.h"

#define BW 1920   /* perf-mode buffer (1080p) */
#define BH 1080
#define MW 2560   /* mid-mode buffer (1440p) */
#define MH 1440
#define NW 3840   /* native buffer (4K) */
#define NH 2160
/* the buffer follows the mode (Boss, 2026-12-18: words
 * and glass render at 4K natively; perf mode keeps the
 * 1080p buffer; 1440p mid mode added 2026-12-28). Read
 * once at startup via perf_mode() — toggling the mode
 * restarts the presenters, same as the surface size. */
static int buf_w = NW, buf_h = NH;

static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct zwlr_layer_shell_v1 *layer_shell;
static struct wp_viewporter *viewporter;
static struct wp_viewport *viewport;
static struct wl_surface *surface;
static struct zwlr_layer_surface_v1 *layer_surface;
static bool configured;
static volatile int surface_closed;
static uint32_t surface_created_wall;
static uint32_t recreate_after;

static cairo_surface_t *fg_img;
static time_t fg_mtime;
static bool fg_dirty = true;

/* frame-callback liveness (bubbled's orphan test, adapted
 * to a static presenter): every present() arms a frame
 * callback; a live compositor fires it on the next frame.
 * If it never fires, the surface is presented nowhere --
 * the 2026-12-18 wake failure, where glassd loaded frames
 * happily for minutes over a dead surface. */
static bool frame_pending;
static uint32_t frame_wait_since;
static int frame_rearms;

static void frame_done(void *data, struct wl_callback *cb,
                       uint32_t time) {
    (void)data;
    (void)time;
    frame_pending = false;
    frame_rearms = 0;
    if (cb)
        wl_callback_destroy(cb);
}
static const struct wl_callback_listener frame_listener = {
    .done = frame_done,
};

static uint32_t wall_now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint32_t)(ts.tv_sec * 1000 + ts.tv_nsec / 1000000);
}

static char *home_path(const char *rel) {
    static char buf[512];
    snprintf(buf, sizeof(buf), "%s/%s", getenv("HOME"), rel);
    return buf;
}

static void load_fg(void) {
    const char *path = home_path("board/droplets/fg.png");
    struct stat st;
    if (stat(path, &st) != 0)
        return;
    if (st.st_mtime == fg_mtime && fg_img)
        return;
    cairo_surface_t *img = cairo_image_surface_create_from_png(
        path);
    if (cairo_surface_status(img) != CAIRO_STATUS_SUCCESS) {
        cairo_surface_destroy(img);
        return;
    }
    if (fg_img)
        cairo_surface_destroy(fg_img);
    fg_img = img;
    fg_mtime = st.st_mtime;
    fg_dirty = true;
    fprintf(stderr, "glassd: fg.png loaded (%dx%d)\n",
            cairo_image_surface_get_width(img),
            cairo_image_surface_get_height(img));
}

struct buffer {
    struct wl_buffer *wlbuf;
    uint8_t *px;
    cairo_surface_t *cs;
    cairo_t *cr;
    bool busy;
};
static struct buffer the_buf;
static int b_seq;

static void buffer_release(void *data, struct wl_buffer *wlbuf) {
    (void)data;
    (void)wlbuf;
    the_buf.busy = false;
}
static const struct wl_buffer_listener buffer_listener = {
    .release = buffer_release,
};

static void buffer_init(struct buffer *b) {
    int stride = buf_w * 4;
    int size = stride * buf_h;
    char name[64];
    snprintf(name, sizeof(name), "/glassd-%d-%d", getpid(),
             b_seq++);
    int fd = shm_open(name, O_CREAT | O_EXCL | O_RDWR, 0600);
    if (fd >= 0)
        shm_unlink(name);
    if (fd < 0 || ftruncate(fd, size) < 0) {
        perror("shm_open");
        exit(1);
    }
    uint8_t *px = mmap(NULL, size, PROT_READ | PROT_WRITE,
                       MAP_SHARED, fd, 0);
    if (px == MAP_FAILED) {
        perror("mmap");
        exit(1);
    }
    struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, size);
    b->wlbuf = wl_shm_pool_create_buffer(pool, 0, buf_w, buf_h,
                                         stride,
                                         WL_SHM_FORMAT_ARGB8888);
    wl_buffer_add_listener(b->wlbuf, &buffer_listener, b);
    wl_shm_pool_destroy(pool);
    close(fd);
    b->px = px;
    b->cs = cairo_image_surface_create_for_data(
        px, CAIRO_FORMAT_ARGB32, buf_w, buf_h, stride);
    b->cr = cairo_create(b->cs);
}

static void present(void) {
    if (!configured || !fg_img || the_buf.busy)
        return;
    if (!the_buf.wlbuf)
        buffer_init(&the_buf);
    cairo_t *cr = the_buf.cr;
    cairo_save(cr);
    cairo_set_operator(cr, CAIRO_OPERATOR_CLEAR);
    cairo_paint(cr);
    cairo_restore(cr);
    int iw = cairo_image_surface_get_width(fg_img);
    int ih = cairo_image_surface_get_height(fg_img);
    cairo_save(cr);
    cairo_scale(cr, (double)buf_w / iw, (double)buf_h / ih);
    cairo_set_source_surface(cr, fg_img, 0, 0);
    cairo_paint(cr);
    cairo_restore(cr);
    cairo_surface_flush(the_buf.cs);
    the_buf.busy = true;
    wl_surface_attach(surface, the_buf.wlbuf, 0, 0);
    wl_surface_damage_buffer(surface, 0, 0, buf_w, buf_h);
    /* the frame request must ride THIS commit (bubbled's
     * order): requested after the commit, it waits on a
     * future commit a static presenter may not make for a
     * minute -- the watchdog then mistook a healthy surface
     * for an orphan and blinked the board (Boss, 2026-12-18) */
    if (!frame_pending) {
        struct wl_callback *cb = wl_surface_frame(surface);
        wl_callback_add_listener(cb, &frame_listener, NULL);
        frame_pending = true;
        frame_wait_since = wall_now_ms();
    }
    wl_surface_commit(surface);
    fg_dirty = false;
}

static int surf_w, surf_h; /* defined below, near perf_on */

static void layer_configure(void *data,
                            struct zwlr_layer_surface_v1 *ls,
                            uint32_t serial, uint32_t w,
                            uint32_t h) {
    (void)data;
    (void)ls;
    zwlr_layer_surface_v1_ack_configure(layer_surface, serial);
    /* adopt the compositor's size — see bubbled.c's note
     * (2026-12-28): a startup-fixed 3840x2160 destination
     * center-crops on any other output mode */
    if (w > 0 && h > 0 && viewport
        && ((int)w != surf_w || (int)h != surf_h)) {
        surf_w = (int)w;
        surf_h = (int)h;
        wp_viewport_set_destination(viewport, surf_w, surf_h);
        fg_dirty = true;
        wl_surface_commit(surface);
        fprintf(stderr, "glassd: destination %dx%d\n",
                surf_w, surf_h);
    }
    if (!configured) {
        configured = true;
        fprintf(stderr, "glassd: configured\n");
        present();
    }
}
static void layer_closed(void *data,
                         struct zwlr_layer_surface_v1 *ls) {
    (void)data;
    (void)ls;
    surface_closed = 1;
}
static const struct zwlr_layer_surface_v1_listener layer_listener = {
    .configure = layer_configure,
    .closed = layer_closed,
};

static void destroy_surface(void) {
    if (layer_surface)
        zwlr_layer_surface_v1_destroy(layer_surface);
    layer_surface = NULL;
    if (viewport)
        wp_viewport_destroy(viewport);
    viewport = NULL;
    if (surface)
        wl_surface_destroy(surface);
    surface = NULL;
    configured = false;
    the_buf.busy = false;
    fg_dirty = true;
    frame_pending = false;
    frame_rearms = 0;
}

static int surf_w = 3840, surf_h = 2160;
/* ~/board/perf_mode picks the output class (set_perf.sh):
 * "1080p" = 1, "1440p" = 2, anything else/absent = 0
 * (native 4K). surf_w/h are the viewport destination —
 * they must match the sway output mode or the surface
 * center-crops (the 1440p lesson, 2026-12-28). */
static int perf_mode(void) {
    char path[256], buf[64] = "";
    snprintf(path, sizeof(path), "%s/board/perf_mode",
             getenv("HOME"));
    FILE *f = fopen(path, "r");
    if (f) {
        if (fgets(buf, sizeof(buf), f) == NULL)
            buf[0] = 0;
        fclose(f);
    }
    if (strncmp(buf, "1080p", 5) == 0)
        return 1;
    if (strncmp(buf, "1440p", 5) == 0)
        return 2;
    return 0;
}
static int perf_on(void) { return perf_mode() == 1; }

static void create_surface(void) {
    surface = wl_compositor_create_surface(compositor);
    viewport = wp_viewporter_get_viewport(viewporter, surface);
    wp_viewport_set_destination(viewport, surf_w, surf_h);
    layer_surface = zwlr_layer_shell_v1_get_layer_surface(
        layer_shell, surface, NULL,
        ZWLR_LAYER_SHELL_V1_LAYER_TOP, "glassd");
    zwlr_layer_surface_v1_add_listener(layer_surface,
                                       &layer_listener, NULL);
    zwlr_layer_surface_v1_set_anchor(
        layer_surface,
        ZWLR_LAYER_SURFACE_V1_ANCHOR_TOP
            | ZWLR_LAYER_SURFACE_V1_ANCHOR_BOTTOM
            | ZWLR_LAYER_SURFACE_V1_ANCHOR_LEFT
            | ZWLR_LAYER_SURFACE_V1_ANCHOR_RIGHT);
    zwlr_layer_surface_v1_set_exclusive_zone(layer_surface, 0);
    zwlr_layer_surface_v1_set_keyboard_interactivity(
        layer_surface,
        ZWLR_LAYER_SURFACE_V1_KEYBOARD_INTERACTIVITY_NONE);
    zwlr_layer_surface_v1_set_size(layer_surface, surf_w,
                                   surf_h);
    wl_surface_commit(surface);
    surface_created_wall = wall_now_ms();
}

static void registry_global(void *data, struct wl_registry *reg,
                            uint32_t name, const char *iface,
                            uint32_t version) {
    (void)data;
    (void)version;
    if (strcmp(iface, wl_compositor_interface.name) == 0)
        compositor = wl_registry_bind(reg, name,
                                      &wl_compositor_interface, 4);
    else if (strcmp(iface, wl_shm_interface.name) == 0)
        shm = wl_registry_bind(reg, name, &wl_shm_interface, 1);
    else if (strcmp(iface, zwlr_layer_shell_v1_interface.name) == 0)
        layer_shell = wl_registry_bind(
            reg, name, &zwlr_layer_shell_v1_interface, 1);
    else if (strcmp(iface, wp_viewporter_interface.name) == 0)
        viewporter = wl_registry_bind(reg, name,
                                      &wp_viewporter_interface, 1);
}
static void registry_remove(void *data, struct wl_registry *reg,
                            uint32_t name) {
    (void)data;
    (void)reg;
    (void)name;
}
static const struct wl_registry_listener registry_listener = {
    .global = registry_global,
    .global_remove = registry_remove,
};

/* swaybg etiquette, shared with portraitd: 1 when a
 * foreign swaybg (an announcement / report card: any
 * swaybg whose -i image is not under ~/board/) is up,
 * 0 when the board's own swaybg is serving, -1 when no
 * swaybg is running at all (the gap between a card
 * dismiss and boardd's restore -- hold state then). */
static int swaybg_state(void) {
    char home_board[512];
    snprintf(home_board, sizeof(home_board), "%s/board/",
             getenv("HOME"));
    DIR *d = opendir("/proc");
    if (!d)
        return -1;
    int state = -1;
    struct dirent *e;
    while ((e = readdir(d))) {
        if (!isdigit((unsigned char)e->d_name[0]))
            continue;
        char path[320];
        snprintf(path, sizeof(path), "/proc/%s/cmdline",
                 e->d_name);
        FILE *f = fopen(path, "rb");
        if (!f)
            continue;
        char buf[4096];
        size_t n = fread(buf, 1, sizeof(buf) - 1, f);
        fclose(f);
        if (n == 0)
            continue;
        buf[n] = 0;
        if (!strstr(buf, "swaybg"))
            continue;
        /* judge only the token after -i, as portraitd does */
        size_t i = 0;
        const char *img = NULL;
        while (i < n) {
            const char *tok = buf + i;
            size_t len = strlen(tok);
            if (strcmp(tok, "-i") == 0 && i + len + 1 < n)
                img = tok + len + 1;
            i += len + 1;
        }
        if (!img)
            continue;
        if (strncmp(img, home_board,
                    strlen(home_board)) != 0) {
            state = 1;
            break;
        }
        state = 0;
    }
    closedir(d);
    return state;
}

static bool card_up = false;

int main(void) {
    /* page gate: glassd belongs to the droplets page only */
    {
        char path[256], buf[64] = "";
        snprintf(path, sizeof(path), "%s/board/page_override",
                 getenv("HOME"));
        FILE *f = fopen(path, "r");
        if (f) {
            if (fgets(buf, sizeof(buf), f) == NULL)
                buf[0] = 0;
            fclose(f);
        }
        if (strncmp(buf, "droplets", 8) != 0)
            return 0;
    }
    if (perf_mode() == 1) {
        surf_w = 1920;
        surf_h = 1080;
        buf_w = BW;
        buf_h = BH;
    } else if (perf_mode() == 2) {
        surf_w = 2560;
        surf_h = 1440;
        buf_w = MW;
        buf_h = MH;
    }
    fprintf(stderr, "glassd: surface %dx%d, buffer %dx%d%s\n",
            surf_w, surf_h, buf_w, buf_h,
            perf_mode() == 1 ? " (perf)"
            : perf_mode() == 2 ? " (mid 1440p)"
            : " (native 4K)");
    load_fg();

    struct wl_display *display = wl_display_connect(NULL);
    if (!display) {
        fprintf(stderr, "glassd: cannot connect to wayland\n");
        return 1;
    }
    struct wl_registry *reg = wl_display_get_registry(display);
    wl_registry_add_listener(reg, &registry_listener, NULL);
    wl_display_roundtrip(display);
    if (!compositor || !shm || !layer_shell || !viewporter) {
        fprintf(stderr, "glassd: missing globals\n");
        return 1;
    }
    create_surface();

    uint32_t last_poll = 0;
    for (;;) {
        while (wl_display_prepare_read(display) != 0)
            wl_display_dispatch_pending(display);
        wl_display_flush(display);
        struct pollfd pfd = {.fd = wl_display_get_fd(display),
                             .events = POLLIN};
        int r = poll(&pfd, 1, 250);
        if (r > 0 && (pfd.revents & POLLIN))
            wl_display_read_events(display);
        else
            wl_display_cancel_read(display);
        if (wl_display_dispatch_pending(display) < 0)
            break;
        if (wall_now_ms() - last_poll > 1000) {
            last_poll = wall_now_ms();
            load_fg();
            if (fg_dirty)
                present();
            /* card etiquette (Boss, 2026-12-18): while an
             * announcement / report card owns the
             * background, the droplets layers vacate --
             * glass over the card made it unreadable.
             * Return only when the board's own swaybg is
             * back (state 0); hold through the gap. */
            int sbg = swaybg_state();
            if (sbg == 1 && !card_up) {
                card_up = true;
                fprintf(stderr, "glassd: card up, "
                                "vacating\n");
                if (surface)
                    destroy_surface();
            } else if (sbg == 0 && card_up) {
                card_up = false;
                fprintf(stderr, "glassd: card gone, "
                                "returning\n");
                recreate_after = 0;
            }
            /* orphan watchdog: a presented frame whose
             * callback never fires means the surface is
             * on no output. bubbled's two-strike rule: the
             * first miss re-presents and re-arms; only a
             * second consecutive miss recreates. */
            if (frame_pending
                && wall_now_ms() - frame_wait_since > 4000) {
                frame_pending = false;
                if (frame_rearms >= 1) {
                    fprintf(stderr, "glassd: frame "
                                    "callback never fired "
                                    "twice, surface "
                                    "presumed orphaned, "
                                    "recreating\n");
                    frame_rearms = 0;
                    surface_closed = 1;
                } else {
                    fprintf(stderr, "glassd: frame "
                                    "callback missed, "
                                    "re-presenting\n");
                    frame_rearms++;
                    fg_dirty = true;
                }
            }
        }
        if (surface_closed) {
            destroy_surface();
            surface_closed = 0;
            recreate_after = wall_now_ms() + 2000;
        }
        if (!surface && !card_up
            && wall_now_ms() >= recreate_after)
            create_surface();
        if (surface && !configured
            && wall_now_ms() - surface_created_wall > 5000) {
            fprintf(stderr, "glassd: never configured, "
                            "recreating\n");
            surface_closed = 1;
            continue;
        }
    }
    return 0;
}

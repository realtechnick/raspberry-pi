/* lightsd — the christmas string lights, as an overlay.
 *
 * Replaces boardd's swap-frame lights ticker (Boss's call,
 * 2026-12-05): the strands used to be baked into two full 4K
 * JPEGs that swaybg swapped once a second — ~68 MB of transient
 * churn per board cycle to change 280 rows, and the swaps were
 * the compositor's most expensive moment (they visibly hitched
 * the snow overlay). Here the strands are a layer-shell surface
 * only as tall as the strip (3840x280, native res — bulbs want
 * crisp edges), everything else transparent, redrawn in place
 * once a second. Working set ~10 MB, no full frames anywhere.
 *
 * The art is a port of board.py's draw_strands(): same wire
 * parabola, same bulb layout, same palette, same per-theme
 * night-tint factors applied to the colors (the board under
 * this surface is already tinted; these colors are pre-tinted
 * the same way board.py pre-tints, so the bulbs match the
 * board's rendering of them). Phase = wall-clock seconds % 4,
 * so bulb k wears BULB_COLS[(k + phase) % 4] and the colors
 * chase once a second, self-synchronized with no drift.
 *
 * Theme follows ~/board/theme_now (rewritten by every board
 * render) and ~/board/tint_override, re-read each tick.
 * Season-gated exactly like snowd: exits unless the christmas
 * pack is active; set_season.sh starts/stops it.
 */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#include <stdint.h>
#include <math.h>
#include <time.h>
#include <unistd.h>
#include <fcntl.h>
#include <poll.h>
#include <sys/mman.h>
#include <wayland-client.h>
#include <cairo/cairo.h>

#include "wlr-layer-shell-unstable-v1-client-protocol.h"

#define SW 3840
#define SH 280
/* perf mode: buffer halves; drawing stays in 3840x280
 * space under a cairo scale (see draw_strip) */
static int buf_w = SW, buf_h = SH;
static double draw_scale = 1.0;

/* Performance mode (~/board/perf_mode, written by
 * set_perf.sh): "1080p" halves every output-space size;
 * absent/other = the full 4K board. Read once at startup --
 * set_perf.sh restarts the overlay services after flipping
 * the file, so the mode is a file contract like theme_now. */
static int perf_on(void) {
    char path[256], buf[64] = "";
    snprintf(path, sizeof(path), "%s/board/perf_mode",
             getenv("HOME"));
    FILE *f = fopen(path, "r");
    if (f) {
        if (fgets(buf, sizeof(buf), f) == NULL)
            buf[0] = 0;
        fclose(f);
    }
    return strncmp(buf, "1080p", 5) == 0;
}

#define NBUF 2

static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct zwlr_layer_shell_v1 *layer_shell;
static struct wl_surface *surface;
static struct zwlr_layer_surface_v1 *layer_surface;
static bool configured;
static struct wl_display *display;

/* frame pacing state (v3): draws are paced by the
 * compositor's frame callbacks, snowd-style, because free-
 * running 1 Hz commits got coalesced by sway's presentation —
 * the panel flickered through phases and settled on every
 * other one (Boss's report, 2026-12-05). The poll loop still
 * wakes every 250 ms and draws directly whenever no callback
 * is outstanding, and a watchdog re-arms a lost callback
 * chain, so a static scene or an output cycle can't stall
 * the chase either. */
static int drawn_phase = -1;
static int frame_outstanding;
static int cur_gen;
static uint32_t last_frame_wall;
/* output-cycle hardening (2026-12-05 evening): a stall that
 * survives one re-arm means the surface itself is orphaned —
 * sway neither presents it nor sent closed (the 3 PM wake:
 * processes healthy, nothing on screen). Escalate to a full
 * surface recreation. stall_rearms resets on any live frame. */
static int stall_rearms;
static uint32_t surface_created_wall;
static uint32_t wall_now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint32_t)(ts.tv_sec * 1000 + ts.tv_nsec / 1000000);
}

struct buffer {
    struct wl_buffer *wlbuf;
    uint8_t *px;
    cairo_surface_t *cs;
    cairo_t *cr;
    bool busy;
};
static struct buffer bufs[NBUF];
static int b_seq;

/* ---- palette, ported from board.py ---- */
static const double BULB_COLS[4][3] = {
    {226, 60, 52}, {246, 196, 92}, {96, 204, 116}, {255, 222, 160}};
static const double WIRE_RGB[3] = {22, 42, 26};
static const double SOCK_RGB[3] = {40, 40, 40};

static char theme_name[16] = "dark";
static double tint_f[3] = {1.0, 0.68, 0.44};

static void read_theme(void) {
    char path[256], buf[64];
    snprintf(path, sizeof(path), "%s/board/theme_now",
             getenv("HOME"));
    FILE *f = fopen(path, "r");
    if (f) {
        if (fgets(buf, sizeof(buf), f) != NULL) {
            buf[strcspn(buf, " \r\n")] = 0;
            if (buf[0])
                snprintf(theme_name, sizeof(theme_name), "%s",
                         buf);
        }
        fclose(f);
    }
    double fac[3];
    if (strcmp(theme_name, "light") == 0) {
        fac[0] = 1.0; fac[1] = 0.94; fac[2] = 0.86;
    } else {
        fac[0] = 1.0; fac[1] = 0.68; fac[2] = 0.44;
    }
    snprintf(path, sizeof(path), "%s/board/tint_override",
             getenv("HOME"));
    f = fopen(path, "r");
    if (f) {
        if (fgets(buf, sizeof(buf), f) != NULL
            && strncmp(buf, "off", 3) == 0) {
            fac[0] = fac[1] = fac[2] = 1.0;
        }
        fclose(f);
    }
    memcpy(tint_f, fac, sizeof(fac));
}

static void set_col(cairo_t *cr, const double rgb[3], double alpha) {
    double r = (int)(rgb[0] * tint_f[0]);
    double g = (int)(rgb[1] * tint_f[1]);
    double b = (int)(rgb[2] * tint_f[2]);
    if (r > 255) r = 255;
    if (g > 255) g = 255;
    if (b > 255) b = 255;
    cairo_set_source_rgba(cr, r / 255.0, g / 255.0, b / 255.0,
                          alpha);
}

static void ellipse(cairo_t *cr, double cx, double cy, double rx,
                    double ry) {
    cairo_save(cr);
    cairo_translate(cr, cx, cy);
    cairo_scale(cr, rx, ry);
    cairo_arc(cr, 0, 0, 1, 0, 6.2832);
    cairo_restore(cr);
    cairo_fill(cr);
}

/* one strand: wire parabola + per-bulb glow, socket, bulb,
 * shine — draw_strands() in cairo. pass 0 draws wires+glows,
 * pass 1 the bulbs (board.py composites the blurred glow layer
 * between the two passes the same way). */
static void strand(cairo_t *cr, double x0, double x1, int ph,
                   int pass) {
    const double ytop = -6, sag = 118;
    int n = (int)((x1 - x0) / 150);
    if (pass == 0) {
        set_col(cr, WIRE_RGB, 1.0);
        cairo_set_line_width(cr, 5);
        for (int i = 0; i <= 80; i++) {
            double t = i / 80.0;
            double x = x0 + (x1 - x0) * t;
            double y = ytop + sag * 4 * t * (1 - t);
            if (i == 0)
                cairo_move_to(cr, x, y);
            else
                cairo_line_to(cr, x, y);
        }
        cairo_stroke(cr);
    }
    for (int k = 1; k < n; k++) {
        double t = (double)k / n;
        double x = x0 + (x1 - x0) * t;
        double y = ytop + sag * 4 * t * (1 - t);
        const double *col = BULB_COLS[(k + ph) % 4];
        if (pass == 0) {
            /* glow: PIL fills a r=48 circle at alpha 120 and
             * blurs it 16px; a radial gradient is the cairo
             * equivalent */
            double r = (int)(col[0] * tint_f[0]);
            double g = (int)(col[1] * tint_f[1]);
            double b = (int)(col[2] * tint_f[2]);
            if (r > 255) r = 255;
            if (g > 255) g = 255;
            if (b > 255) b = 255;
            cairo_pattern_t *gr = cairo_pattern_create_radial(
                x, y + 44, 0, x, y + 44, 62);
            cairo_pattern_add_color_stop_rgba(
                gr, 0.0, r / 255.0, g / 255.0, b / 255.0, 0.47);
            cairo_pattern_add_color_stop_rgba(
                gr, 0.6, r / 255.0, g / 255.0, b / 255.0, 0.28);
            cairo_pattern_add_color_stop_rgba(
                gr, 1.0, r / 255.0, g / 255.0, b / 255.0, 0.0);
            cairo_set_source(cr, gr);
            cairo_arc(cr, x, y + 44, 62, 0, 6.2832);
            cairo_fill(cr);
            cairo_pattern_destroy(gr);
        } else {
            set_col(cr, WIRE_RGB, 1.0);
            cairo_set_line_width(cr, 5);
            cairo_move_to(cr, x, y);
            cairo_line_to(cr, x, y + 16);
            cairo_stroke(cr);
            set_col(cr, SOCK_RGB, 1.0);
            ellipse(cr, x, y + 18, 7, 6);
            set_col(cr, col, 1.0);
            ellipse(cr, x, y + 44, 17, 20);
            cairo_set_source_rgba(cr, 1, 1, 1, 0.667);
            ellipse(cr, x - 2, y + 36, 4, 6);
        }
    }
}

static void draw_strip_cr(cairo_t *cr, int phase) {
    cairo_set_operator(cr, CAIRO_OPERATOR_CLEAR);
    cairo_paint(cr);
    cairo_set_operator(cr, CAIRO_OPERATOR_OVER);
    strand(cr, -30, SW / 2 + 20, phase, 0);
    strand(cr, SW / 2 - 20, SW + 30, phase + 2, 0);
    strand(cr, -30, SW / 2 + 20, phase, 1);
    strand(cr, SW / 2 - 20, SW + 30, phase + 2, 1);
}

static void draw_strip(struct buffer *b, int phase) {
    cairo_save(b->cr);
    cairo_scale(b->cr, draw_scale, draw_scale);
    draw_strip_cr(b->cr, phase);
    cairo_restore(b->cr);
    cairo_surface_flush(b->cs);
}

/* ---- wayland plumbing (same pattern as snowd) ---- */
static void buffer_release(void *data, struct wl_buffer *wlbuf) {
    (void)wlbuf;
    ((struct buffer *)data)->busy = false;
}
static const struct wl_buffer_listener buffer_listener = {
    .release = buffer_release,
};

static void buffer_init(struct buffer *b) {
    int stride = buf_w * 4;
    int size = stride * buf_h;
    char name[64];
    snprintf(name, sizeof(name), "/lightsd-%d-%d", getpid(),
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
    b->wlbuf = wl_shm_pool_create_buffer(pool, 0, buf_w, buf_h, stride,
                                         WL_SHM_FORMAT_ARGB8888);
    wl_buffer_add_listener(b->wlbuf, &buffer_listener, b);
    wl_shm_pool_destroy(pool);
    close(fd);
    b->px = px;
    b->cs = cairo_image_surface_create_for_data(
        px, CAIRO_FORMAT_ARGB32, buf_w, buf_h, stride);
    b->cr = cairo_create(b->cs);
}

static void draw_and_commit(void);
static void frame_done(void *data, struct wl_callback *cb,
                       uint32_t ms);
static const struct wl_callback_listener frame_listener = {
    .done = frame_done,
};

static void draw_and_commit(void) {
    int phase = (int)(time(NULL) % 4);
    struct buffer *b = NULL;
    for (int i = 0; i < NBUF; i++)
        if (!bufs[i].busy) {
            b = &bufs[i];
            break;
        }
    if (!b)
        return; /* both buffers in flight: next frame retries */
    if (!b->wlbuf)
        buffer_init(b);
    read_theme();
    draw_strip(b, phase);
    b->busy = true;
    wl_surface_attach(surface, b->wlbuf, 0, 0);
    wl_surface_damage_buffer(surface, 0, 0, buf_w, buf_h);
    struct wl_callback *cb = wl_surface_frame(surface);
    wl_callback_add_listener(cb, &frame_listener,
                             (void *)(intptr_t)cur_gen);
    wl_surface_commit(surface);
    wl_display_flush(display);
    frame_outstanding = 1;
    drawn_phase = phase;
    if (getenv("LIGHTSD_DEBUG"))
        fprintf(stderr, "draw: t=%ld phase=%d busy=[%d,%d]\n",
                (long)time(NULL), phase, bufs[0].busy,
                bufs[1].busy);
}

static void frame_done(void *data, struct wl_callback *cb,
                       uint32_t ms) {
    (void)ms;
    wl_callback_destroy(cb);
    last_frame_wall = wall_now_ms();
    if ((int)(intptr_t)data != cur_gen)
        return; /* stale chain retired by a watchdog re-arm */
    frame_outstanding = 0;
    stall_rearms = 0;
    if ((int)(time(NULL) % 4) != drawn_phase)
        draw_and_commit();
    else {
        /* phase unchanged: keep the callback chain alive so
         * the next step lands presentation-paced */
        struct wl_callback *ncb = wl_surface_frame(surface);
        wl_callback_add_listener(ncb, &frame_listener,
                                 (void *)(intptr_t)cur_gen);
        wl_surface_commit(surface);
        wl_display_flush(display);
        frame_outstanding = 1;
    }
}

static void layer_configure(void *data,
                            struct zwlr_layer_surface_v1 *ls,
                            uint32_t serial, uint32_t w,
                            uint32_t h) {
    (void)data;
    (void)ls;
    zwlr_layer_surface_v1_ack_configure(layer_surface, serial);
    if (!configured) {
        configured = true;
        last_frame_wall = wall_now_ms();
        stall_rearms = 0;
        fprintf(stderr, "lightsd: configured %ux%u\n", w, h);
        draw_and_commit();
    }
}
static volatile int surface_closed;
static void layer_closed(void *data,
                         struct zwlr_layer_surface_v1 *ls) {
    (void)data;
    (void)ls;
    /* sway closes layer surfaces that have no live output to
     * sit on — e.g. lightsd starting while the panel is off.
     * Don't die: flag it and let main tear down and retry, so
     * the lights appear on their own when the panel wakes.
     * (snowd exits on closed instead; it is created while the
     * output is on and survives a disable. Same hardening is
     * owed there — noted in the manual.) */
    surface_closed = 1;
}
static const struct zwlr_layer_surface_v1_listener layer_listener = {
    .configure = layer_configure,
    .closed = layer_closed,
};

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

/* Wait up to ms milliseconds, dispatching wayland events as
 * they arrive. This is the standard poll-on-the-display-fd
 * loop, and it exists because wl_display_dispatch_timeout was
 * a trap: its timespec is an absolute deadline in a clock
 * domain that is not CLOCK_REALTIME, so a realtime deadline
 * parks the loop until the next compositor event — the lights
 * froze and stepped once per board swap, when a buffer release
 * happened to wake it (Boss's catch, 2026-12-05). */
static void wait_ms(struct wl_display *display, int ms) {
    while (wl_display_prepare_read(display) != 0)
        wl_display_dispatch_pending(display);
    wl_display_flush(display);
    struct pollfd pfd = {.fd = wl_display_get_fd(display),
                         .events = POLLIN};
    int r = poll(&pfd, 1, ms);
    if (r > 0 && (pfd.revents & POLLIN))
        wl_display_read_events(display);
    else
        wl_display_cancel_read(display);
    wl_display_dispatch_pending(display);
}

int main(int argc, char **argv) {
    /* diagnostic mode: `lightsd --dump DIR` renders the four
     * phase strips to DIR/strip_phase<N>.png with the live
     * theme files and exits — no Wayland, no season gate. It
     * exists so the cairo port can be verified (and recorded)
     * without waking the panel. */
    if (argc >= 3 && strcmp(argv[1], "--dump") == 0) {
        read_theme();
        for (int phase = 0; phase < 4; phase++) {
            cairo_surface_t *cs = cairo_image_surface_create(
                CAIRO_FORMAT_ARGB32, SW, SH);
            cairo_t *cr = cairo_create(cs);
            draw_strip_cr(cr, phase);
            cairo_surface_flush(cs);
            char out[512];
            snprintf(out, sizeof(out), "%s/strip_phase%d.png",
                     argv[2], phase);
            cairo_surface_write_to_png(cs, out);
            cairo_destroy(cr);
            cairo_surface_destroy(cs);
            fprintf(stderr, "lightsd dump: %s (theme %s)\n", out,
                    theme_name);
        }
        return 0;
    }

    /* season gate, same as snowd */
    {
        char path[256], buf[64] = "";
        snprintf(path, sizeof(path), "%s/board/season_override",
                 getenv("HOME"));
        FILE *f = fopen(path, "r");
        if (f) {
            if (fgets(buf, sizeof(buf), f) == NULL)
                buf[0] = 0;
            fclose(f);
        }
        if (strncmp(buf, "christmas", 9) != 0)
            return 0;
    }

    /* page gate: the droplets page has no string lights,
     * so on that page lightsd is a no-op — at boot as much
     * as on a swap. set_view stops lightsd for swaps; this
     * covers reboots, where the enabled unit would
     * otherwise start over the droplets board. */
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
        if (strncmp(buf, "droplets", 8) == 0)
            return 0;
    }

    display = wl_display_connect(NULL);
    if (!display) {
        fprintf(stderr, "lightsd: cannot connect to wayland\n");
        return 1;
    }
    struct wl_registry *reg = wl_display_get_registry(display);
    wl_registry_add_listener(reg, &registry_listener, NULL);
    wl_display_roundtrip(display);
    if (!compositor || !shm || !layer_shell) {
        fprintf(stderr, "lightsd: missing globals\n");
        return 1;
    }
    if (perf_on()) {
        buf_w = SW / 2;
        buf_h = SH / 2;
        draw_scale = 0.5;
    }
    while (1) {
        if (!layer_surface) {
            surface = wl_compositor_create_surface(compositor);
            layer_surface = zwlr_layer_shell_v1_get_layer_surface(
                layer_shell, surface, NULL,
                ZWLR_LAYER_SHELL_V1_LAYER_TOP, "lights");
            zwlr_layer_surface_v1_add_listener(layer_surface,
                                               &layer_listener,
                                               NULL);
            zwlr_layer_surface_v1_set_anchor(
                layer_surface,
                ZWLR_LAYER_SURFACE_V1_ANCHOR_TOP
                    | ZWLR_LAYER_SURFACE_V1_ANCHOR_LEFT
                    | ZWLR_LAYER_SURFACE_V1_ANCHOR_RIGHT);
            zwlr_layer_surface_v1_set_exclusive_zone(
                layer_surface, 0);
            zwlr_layer_surface_v1_set_keyboard_interactivity(
                layer_surface,
                ZWLR_LAYER_SURFACE_V1_KEYBOARD_INTERACTIVITY_NONE);
            zwlr_layer_surface_v1_set_size(layer_surface, buf_w, buf_h);
            wl_surface_commit(surface);
            wl_display_flush(display);
            surface_created_wall = wall_now_ms();
        }
        if (surface_closed) {
            zwlr_layer_surface_v1_destroy(layer_surface);
            layer_surface = NULL;
            wl_surface_destroy(surface);
            surface = NULL;
            configured = false;
            drawn_phase = -1;
            frame_outstanding = 0;
            cur_gen++;
            surface_closed = 0;
            for (int i = 0; i < NBUF; i++)
                bufs[i].busy = false;
            wait_ms(display, 2000); /* retry cadence */
            continue;
        }
        wait_ms(display, 250);
        if (layer_surface && !configured && !surface_closed
            && wall_now_ms() - surface_created_wall > 5000) {
            /* created but never configured and never closed:
             * a hung surface — recreate it */
            fprintf(stderr, "lightsd: never configured, "
                            "recreating\n");
            surface_closed = 1;
            continue;
        }
        if (!configured || !layer_surface || surface_closed)
            continue;
        if (frame_outstanding
            && wall_now_ms() - last_frame_wall > 2000) {
            if (stall_rearms >= 1) {
                /* a re-arm already failed on this surface:
                 * it is orphaned — recreate it through the
                 * teardown path above */
                fprintf(stderr, "lightsd: surface presumed "
                                "orphaned, recreating\n");
                stall_rearms = 0;
                surface_closed = 1;
                continue;
            }
            /* lost callback chain: retire it and draw
             * directly (first stall only) */
            fprintf(stderr, "lightsd: frame chain stalled, "
                            "re-arming\n");
            stall_rearms++;
            cur_gen++;
            frame_outstanding = 0;
            last_frame_wall = wall_now_ms();
            draw_and_commit();
        } else if (!frame_outstanding
                   && (int)(time(NULL) % 4) != drawn_phase) {
            /* no chain running (e.g. both buffers were busy at
             * the last frame): draw on the poll cadence */
            draw_and_commit();
        }
    }
    return 0;
}

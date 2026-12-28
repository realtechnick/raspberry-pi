/* snowd — falling snow over the musepi board.
 *
 * A transparent zwlr_layer_shell_v1 surface on the TOP layer,
 * above swaybg. Nothing is drawn but flakes; per-frame damage
 * covers only the flakes' old and new bounding boxes, so the
 * compositor's per-frame work stays tiny. The buffer is half
 * the output size (1920x1080 for the 4K panel) with buffer
 * scale 2 — snow is soft by nature, and it quarters the cost.
 * Frame callbacks pace the animation at the output's own
 * refresh (30 Hz on this panel): vsync-locked, no busy loop.
 *
 * The board underneath is untouched; if this client dies, the
 * snow simply stops. Started/stopped with the christmas pack
 * by set_season.sh (snowd.service).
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
#include <poll.h>
#include <sys/mman.h>
#include <fcntl.h>
#include <wayland-client.h>
#include <cairo/cairo.h>

#include "wlr-layer-shell-unstable-v1-client-protocol.h"
#include "viewporter-client-protocol.h"

#define BW 1920
#define BH 1080
#define NFLAKES 260
#define NBUF 2

static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct zwlr_layer_shell_v1 *layer_shell;
static struct wp_viewporter *viewporter;
static struct wp_viewport *viewport;
static struct wl_surface *surface;
static struct zwlr_layer_surface_v1 *layer_surface;
static bool configured;
static uint32_t out_w, out_h;

struct flake {
    float base_x, y, r, spd, amp, freq, phase, alpha;
};
static struct flake flakes[NFLAKES];
static double elapsed;

struct buffer {
    struct wl_buffer *wlbuf;
    uint8_t *px;
    cairo_surface_t *cs;
    cairo_t *cr;
    bool busy, init;
    float dx[NFLAKES], dy[NFLAKES], dr[NFLAKES];
};
static struct buffer bufs[NBUF];
static int b_seq;

static float frand(float lo, float hi) {
    return lo + (hi - lo) * (rand() / (float)RAND_MAX);
}

static void flake_reset(struct flake *f, bool anywhere) {
    f->r = frand(1.2f, 3.4f);
    f->base_x = frand(0, BW);
    f->y = anywhere ? frand(0, BH) : frand(-40, -4);
    /* bigger flakes are nearer: faster and brighter */
    float depth = (f->r - 1.2f) / 2.2f;
    f->spd = 34 + 78 * depth + frand(0, 14);
    f->alpha = 0.35f + 0.6f * depth;
    f->amp = frand(6, 26);
    f->freq = frand(0.25f, 0.7f);
    f->phase = frand(0, 6.2832f);
}

static float flake_x(const struct flake *f) {
    return f->base_x + sinf((float)elapsed * f->freq + f->phase)
           * f->amp;
}

/* Flakes are drawn from pre-rendered sprites (a radial-gradient
 * disc per size, rendered once at startup): per frame a flake
 * costs one raw-memory erase of its old box plus one clipped
 * sprite blit. Drawing arcs per flake per frame cost ~16 ms —
 * sprites bring it to ~3 ms. Damage is one union rect per
 * flake (see buffer_draw). */
#define NSPRITES 8
static cairo_surface_t *sprites[NSPRITES];
static const int sprite_rad[NSPRITES] = {4, 5, 6, 7, 8, 9, 10, 11};

static void sprites_init(void) {
    for (int i = 0; i < NSPRITES; i++) {
        int R = sprite_rad[i], S = 2 * R;
        cairo_surface_t *s = cairo_image_surface_create(
            CAIRO_FORMAT_ARGB32, S, S);
        cairo_t *c = cairo_create(s);
        cairo_pattern_t *g = cairo_pattern_create_radial(
            R, R, 0, R, R, R);
        cairo_pattern_add_color_stop_rgba(g, 0.0, 1, 1, 1, 1.0);
        cairo_pattern_add_color_stop_rgba(g, 0.35, 1, 1, 1, 0.55);
        cairo_pattern_add_color_stop_rgba(g, 0.62, 1, 1, 1, 0.16);
        cairo_pattern_add_color_stop_rgba(g, 1.0, 1, 1, 1, 0.0);
        cairo_set_source(c, g);
        cairo_arc(c, R, R, R, 0, 6.2832f);
        cairo_fill(c);
        cairo_pattern_destroy(g);
        cairo_destroy(c);
        cairo_surface_flush(s);
        sprites[i] = s;
    }
}

static int sprite_for(float r) {
    int need = (int)(r * 2.3f) + 1;
    for (int i = 0; i < NSPRITES; i++)
        if (sprite_rad[i] >= need)
            return i;
    return NSPRITES - 1;
}

static void erase_box(struct buffer *b, int x, int y, int w, int h) {
    if (x < 0) { w += x; x = 0; }
    if (y < 0) { h += y; y = 0; }
    if (x + w > BW) w = BW - x;
    if (y + h > BH) h = BH - y;
    if (w <= 0 || h <= 0)
        return;
    for (int row = 0; row < h; row++)
        memset(b->px + (size_t)(y + row) * BW * 4 + (size_t)x * 4,
               0, (size_t)w * 4);
}

static void buffer_draw(struct buffer *b) {
    cairo_t *cr = b->cr;
    /* Damage granularity matters more than call count here:
     * flakes spread over the whole screen mark nearly every
     * cell of a coarse grid (~90% of the frame re-uploaded per
     * frame), while one union rect per flake (old box merged
     * with new — a flake moves only a few px per frame) keeps
     * the damaged area at ~6% of the frame. */
    int ox[NFLAKES], oy[NFLAKES], orad[NFLAKES];
    bool fresh = !b->init;
    if (fresh) {
        memset(b->px, 0, (size_t)BW * BH * 4);
        wl_surface_damage_buffer(surface, 0, 0, BW, BH);
        b->init = true;
    } else {
        for (int i = 0; i < NFLAKES; i++) {
            int R = (int)b->dr[i] + 2;
            ox[i] = (int)b->dx[i];
            oy[i] = (int)b->dy[i];
            orad[i] = R;
            erase_box(b, ox[i] - R, oy[i] - R, 2 * R, 2 * R);
        }
    }
    for (int i = 0; i < NFLAKES; i++) {
        struct flake *f = &flakes[i];
        float x = flake_x(f), y = f->y;
        int si = sprite_for(f->r);
        int R = sprite_rad[si];
        cairo_save(cr);
        cairo_rectangle(cr, (int)x - R, (int)y - R, 2 * R, 2 * R);
        cairo_clip(cr);
        cairo_set_source_surface(cr, sprites[si], (int)x - R,
                                 (int)y - R);
        cairo_paint_with_alpha(cr, f->alpha);
        cairo_restore(cr);
        if (!fresh) {
            int x0 = ox[i] - orad[i], y0 = oy[i] - orad[i];
            int x1 = ox[i] + orad[i], y1 = oy[i] + orad[i];
            if ((int)x - R < x0) x0 = (int)x - R;
            if ((int)y - R < y0) y0 = (int)y - R;
            if ((int)x + R > x1) x1 = (int)x + R;
            if ((int)y + R > y1) y1 = (int)y + R;
            wl_surface_damage_buffer(surface, x0, y0, x1 - x0,
                                     y1 - y0);
        }
        b->dx[i] = x;
        b->dy[i] = y;
        b->dr[i] = (float)R;
    }
    cairo_surface_flush(b->cs);
}

static void buffer_release(void *data, struct wl_buffer *wlbuf) {
    (void)wlbuf;
    ((struct buffer *)data)->busy = false;
}
static const struct wl_buffer_listener buffer_listener = {
    .release = buffer_release,
};

static void buffer_init(struct buffer *b) {
    int stride = BW * 4;
    int size = stride * BH;
    char name[64];
    snprintf(name, sizeof(name), "/snowd-%d-%d", getpid(),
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
    b->wlbuf = wl_shm_pool_create_buffer(pool, 0, BW, BH, stride,
                                         WL_SHM_FORMAT_ARGB8888);
    /* the listener data must be the buffer's permanent address —
     * a temporary here would leave release events writing into
     * freed memory and the buffer stuck busy forever */
    wl_buffer_add_listener(b->wlbuf, &buffer_listener, b);
    wl_shm_pool_destroy(pool);
    close(fd);
    b->px = px;
    b->cs = cairo_image_surface_create_for_data(
        px, CAIRO_FORMAT_ARGB32, BW, BH, stride);
    b->cr = cairo_create(b->cs);
}

static uint32_t last_ms;
/* watchdog state: the animation is a frame-callback chain, and
 * a callback can be lost when the output is disabled and
 * re-enabled (the panel slept 2026-12-04 night and the snow
 * never resumed — the chain had no way to notice). last_frame_
 * wall is CLOCK_MONOTONIC ms of the last callback; cur_gen
 * tags the live chain so a watchdog re-arm retires the old one
 * instead of doubling it. */
static uint32_t last_frame_wall;
static int cur_gen;
/* output-cycle hardening (2026-12-05 evening): sway can
 * orphan a layer surface across an output disable/enable —
 * no closed event, no presentation, process healthy (the
 * 3 PM wake: snow frozen, watchdog re-arming a dead surface
 * forever). Defenses: closed now recreates instead of
 * exiting; a stall that survives one re-arm recreates the
 * surface; a surface that never configures recreates too. */
static volatile int surface_closed;
static int stall_rearms;
static uint32_t surface_created_wall;
static uint32_t recreate_after;
static uint32_t wall_now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint32_t)(ts.tv_sec * 1000 + ts.tv_nsec / 1000000);
}
static int frame_count;
static uint32_t fps_start_ms;
static double draw_ms_total;
static int draw_ms_count, skip_count;

static void draw_frame(void);

static void frame_done(void *data, struct wl_callback *cb,
                       uint32_t ms) {
    wl_callback_destroy(cb);
    last_frame_wall = wall_now_ms();
    if ((int)(intptr_t)data != cur_gen)
        return; /* stale chain retired by a watchdog re-arm */
    stall_rearms = 0;

    float dt = last_ms ? (ms - last_ms) / 1000.0f : 0.033f;
    if (dt > 0.1f)
        dt = 0.1f;
    last_ms = ms;
    elapsed += dt;
    for (int i = 0; i < NFLAKES; i++) {
        flakes[i].y += flakes[i].spd * dt;
        if (flakes[i].y - flakes[i].r * 2.3f > BH)
            flake_reset(&flakes[i], false);
    }
    frame_count++;
    if (ms - fps_start_ms >= 5000 && fps_start_ms) {
        fprintf(stderr, "snowd: %.1f fps, draw %.1f ms, skips %d\n",
                frame_count * 1000.0 / (ms - fps_start_ms),
                draw_ms_count ? draw_ms_total / draw_ms_count : 0,
                skip_count);
        frame_count = 0;
        draw_ms_total = 0;
        draw_ms_count = 0;
        skip_count = 0;
        fps_start_ms = ms;
    }
    if (!fps_start_ms)
        fps_start_ms = ms;
    draw_frame();
}
static const struct wl_callback_listener frame_listener = {
    .done = frame_done,
};

static void draw_frame(void) {
    struct buffer *b = NULL;
    for (int i = 0; i < NBUF; i++)
        if (!bufs[i].busy) {
            b = &bufs[i];
            break;
        }
    if (!b) {
        skip_count++;
        return; /* compositor behind: skip, next release retries */
    }
    if (!b->wlbuf)
        buffer_init(b);
    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    buffer_draw(b);
    clock_gettime(CLOCK_MONOTONIC, &t1);
    draw_ms_total += (t1.tv_sec - t0.tv_sec) * 1000.0
                     + (t1.tv_nsec - t0.tv_nsec) / 1e6;
    draw_ms_count++;
    b->busy = true;
    wl_surface_attach(surface, b->wlbuf, 0, 0);
    struct wl_callback *cb = wl_surface_frame(surface);
    wl_callback_add_listener(cb, &frame_listener,
                             (void *)(intptr_t)cur_gen);
    wl_surface_commit(surface);
}

static void layer_configure(void *data,
                            struct zwlr_layer_surface_v1 *ls,
                            uint32_t serial, uint32_t w,
                            uint32_t h) {
    (void)data;
    (void)ls;
    zwlr_layer_surface_v1_ack_configure(layer_surface, serial);
    out_w = w;
    out_h = h;
    if (!configured) {
        configured = true;
        last_frame_wall = wall_now_ms();
        stall_rearms = 0;
        fprintf(stderr, "snowd: configured %ux%u\n", w, h);
        draw_frame();
    }
}
static void layer_closed(void *data,
                         struct zwlr_layer_surface_v1 *ls) {
    (void)data;
    (void)ls;
    /* recreate, don't exit: the main loop tears down and
     * rebuilds the surface (lightsd's pattern, adopted
     * 2026-12-05 after the output-cycle orphaning) */
    surface_closed = 1;
}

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
    cur_gen++;
    for (int i = 0; i < NBUF; i++)
        bufs[i].busy = false;
}

static const struct zwlr_layer_surface_v1_listener layer_listener = {
    .configure = layer_configure,
    .closed = layer_closed,
};

static int surf_w = 3840, surf_h = 2160;

/* Output class (~/board/perf_mode, written by
 * set_perf.sh): "1080p" = 1, "1440p" = 2, absent/other =
 * 0 (native 4K). surf_w/h are the viewport destination
 * and must match the sway output mode. Read once at
 * startup — set_perf.sh restarts the overlay services
 * after flipping the file, so the mode is a file
 * contract like theme_now. */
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
    /* The buffer is 1920x1080 and must cover the whole 4K
     * output. wl_surface_set_buffer_scale did NOT achieve that
     * under sway/wlroots for this layer surface — the snow
     * rendered 1:1 in the top-left quadrant (Boss's report,
     * 2026-12-04). The viewporter destination is the explicit
     * mechanism: it fixes the surface's logical size at
     * 3840x2160 and the compositor scales the buffer into it. */
    viewport = wp_viewporter_get_viewport(viewporter, surface);
    wp_viewport_set_destination(viewport, surf_w, surf_h);
    layer_surface = zwlr_layer_shell_v1_get_layer_surface(
        layer_shell, surface, NULL, ZWLR_LAYER_SHELL_V1_LAYER_TOP,
        "snow");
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
    /* explicit size, not (0,0): with (0,0) sway granted the full
     * output at configure time but the composited result still
     * landed at buffer size — the surface never actually scaled
     * (Boss's report, 2026-12-04: snow in the top-left quadrant
     * only). Scaling is the viewport's job (above). */
    zwlr_layer_surface_v1_set_size(layer_surface, surf_w, surf_h);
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

int main(void) {
    /* season gate: snowd is enabled at boot so a mid-season
     * reboot brings the snow back, but outside the christmas
     * pack it must be a no-op (set_season starts/stops it for
     * swaps; a start out of season exits cleanly here). */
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
    /* page gate: the droplets page draws its own weather
     * snow, so on that page snowd is a no-op — at boot as
     * much as on a swap. set_view stops snowd for swaps;
     * this covers reboots, where the enabled unit would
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
    if (perf_mode() == 1) {
        surf_w = 1920;
        surf_h = 1080;
    } else if (perf_mode() == 2) {
        surf_w = 2560;
        surf_h = 1440;
    }
    srand((unsigned)(time(NULL) ^ getpid()));
    for (int i = 0; i < NFLAKES; i++)
        flake_reset(&flakes[i], true);
    sprites_init();

    struct wl_display *display = wl_display_connect(NULL);
    if (!display) {
        fprintf(stderr, "snowd: cannot connect to wayland\n");
        return 1;
    }
    struct wl_registry *reg = wl_display_get_registry(display);
    wl_registry_add_listener(reg, &registry_listener, NULL);
    wl_display_roundtrip(display);
    if (!compositor || !shm || !layer_shell || !viewporter) {
        fprintf(stderr, "snowd: missing globals\n");
        return 1;
    }
    create_surface();

    /* timed dispatch (poll on the display fd, 250 ms cap) so
     * the watchdog can notice a dead frame-callback chain: if
     * no callback lands for 2 s while configured, bump the
     * generation and draw again, which requests a fresh
     * callback. The stale chain, if it ever fires, sees an old
     * generation and retires itself. A stall that survives one
     * re-arm escalates to a surface recreation (see the
     * hardening note at the state globals). */
    for (;;) {
        while (wl_display_prepare_read(display) != 0)
            wl_display_dispatch_pending(display);
        wl_display_flush(display);
        struct pollfd pfd = {.fd = wl_display_get_fd(display),
                             .events = POLLIN};
        int r = poll(&pfd, 1, 250);
        if (r > 0 && (pfd.revents & POLLIN))
            wl_display_read_events(display);
        else if (r == 0 || (pfd.revents & (POLLHUP | POLLERR)))
            wl_display_cancel_read(display);
        else
            wl_display_cancel_read(display);
        if (wl_display_dispatch_pending(display) < 0)
            break;
        if (surface_closed) {
            destroy_surface();
            surface_closed = 0;
            recreate_after = wall_now_ms() + 2000;
        }
        if (!surface && wall_now_ms() >= recreate_after)
            create_surface();
        if (surface && !configured
            && wall_now_ms() - surface_created_wall > 5000) {
            fprintf(stderr, "snowd: never configured, "
                            "recreating\n");
            surface_closed = 1;
            continue;
        }
        if (configured
            && wall_now_ms() - last_frame_wall > 2000) {
            if (stall_rearms >= 1) {
                fprintf(stderr, "snowd: surface presumed "
                                "orphaned, recreating\n");
                stall_rearms = 0;
                surface_closed = 1;
                continue;
            }
            fprintf(stderr, "snowd: frame chain stalled, "
                            "re-arming\n");
            stall_rearms++;
            cur_gen++;
            last_frame_wall = wall_now_ms();
            draw_frame();
        }
    }
    return 0;
}

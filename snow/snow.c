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
#include <sys/mman.h>
#include <fcntl.h>
#include <wayland-client.h>
#include <cairo/cairo.h>

#include "wlr-layer-shell-unstable-v1-client-protocol.h"

#define BW 1920
#define BH 1080
#define NFLAKES 260
#define NBUF 2

static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct zwlr_layer_shell_v1 *layer_shell;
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
 * sprites bring it to ~2-3 ms. Damage is batched: the buffer is
 * divided into a grid of cells, cells touched by any old/new
 * flake box are marked, and runs of marked cells per row are
 * merged into single damage rects (~tens of protocol calls per
 * frame instead of ~520). */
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

#define CELL 120
#define COLS (BW / CELL)
#define ROWS (BH / CELL)
static bool cell_mark[COLS * ROWS];

static void mark_cells(int x, int y, int w, int h) {
    int cx0 = x / CELL, cy0 = y / CELL;
    int cx1 = (x + w - 1) / CELL, cy1 = (y + h - 1) / CELL;
    if (cx0 < 0) cx0 = 0;
    if (cy0 < 0) cy0 = 0;
    if (cx1 >= COLS) cx1 = COLS - 1;
    if (cy1 >= ROWS) cy1 = ROWS - 1;
    for (int cy = cy0; cy <= cy1; cy++)
        for (int cx = cx0; cx <= cx1; cx++)
            cell_mark[cy * COLS + cx] = true;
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
    memset(cell_mark, 0, sizeof(cell_mark));
    if (!b->init) {
        memset(b->px, 0, (size_t)BW * BH * 4);
        wl_surface_damage_buffer(surface, 0, 0, BW, BH);
        b->init = true;
    } else {
        for (int i = 0; i < NFLAKES; i++) {
            int R = (int)b->dr[i] + 2;
            int x = (int)b->dx[i] - R, y = (int)b->dy[i] - R;
            erase_box(b, x, y, 2 * R, 2 * R);
            mark_cells(x, y, 2 * R, 2 * R);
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
        mark_cells((int)x - R, (int)y - R, 2 * R, 2 * R);
        b->dx[i] = x;
        b->dy[i] = y;
        b->dr[i] = (float)R;
    }
    cairo_surface_flush(b->cs);
    for (int cy = 0; cy < ROWS; cy++) {
        int cx = 0;
        while (cx < COLS) {
            if (!cell_mark[cy * COLS + cx]) {
                cx++;
                continue;
            }
            int start = cx;
            while (cx < COLS && cell_mark[cy * COLS + cx])
                cx++;
            wl_surface_damage_buffer(surface, start * CELL,
                                     cy * CELL,
                                     (cx - start) * CELL, CELL);
        }
    }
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
static int frame_count;
static uint32_t fps_start_ms;
static double draw_ms_total;
static int draw_ms_count, skip_count;

static void draw_frame(void);

static void frame_done(void *data, struct wl_callback *cb,
                       uint32_t ms) {
    (void)data;
    wl_callback_destroy(cb);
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
    wl_callback_add_listener(cb, &frame_listener, NULL);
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
        fprintf(stderr, "snowd: configured %ux%u\n", w, h);
        draw_frame();
    }
}
static void layer_closed(void *data,
                         struct zwlr_layer_surface_v1 *ls) {
    (void)data;
    (void)ls;
    exit(0);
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

int main(void) {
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
    if (!compositor || !shm || !layer_shell) {
        fprintf(stderr, "snowd: missing globals\n");
        return 1;
    }
    surface = wl_compositor_create_surface(compositor);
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
    zwlr_layer_surface_v1_set_size(layer_surface, 0, 0);
    wl_surface_set_buffer_scale(surface, 2);
    wl_surface_commit(surface);

    while (wl_display_dispatch(display) >= 0) {
    }
    return 0;
}

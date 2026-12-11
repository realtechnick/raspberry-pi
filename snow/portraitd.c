/* portraitd — the living portrait, as an overlay.
 *
 * Boss asked for the avatar card to be alive (2026-12-05). The
 * portrait panel of the board is a static PIL render everywhere
 * else in this stack, so the animation lives here, in a third
 * overlay client next to snowd and lightsd: a layer-shell
 * surface exactly the size of the photo print (600x667),
 * positioned over the print in the board's portrait panel
 * (board coords x=184, y=1060 — measured from board.py's paste
 * geometry and verified against a production render: the cream
 * border lands at (168,1044), the photo 16px inside it). The
 * surface draws the current print (from portrait_prep.py's
 * assets) and animates two small things over it:
 *
 *   - a blink: a lid line sweeps down over each bead eye, the
 *     covered part of the bead replaced by an eye-less patch
 *     through the bead's alpha mask, with a soft seam arc at
 *     full close. The recipe is the one Boss approved in the
 *     2026-12-05 previews (v3) — an earlier squash-the-bead
 *     version read as "slits flashing", and a breathing swell
 *     read as a zoom pulse and was cut. Still portrait, blink,
 *     glint: that is the whole repertoire.
 *   - a glint: a soft light band sweeping the lenses every
 *     12-20 s, clipped to lens ellipses pulled inboard of the
 *     rims (measured spill outside the lenses: zero), at about
 *     half the strength of the first preview, which Boss found
 *     too strong.
 *
 * Between events the client commits nothing and sleeps — the
 * compositor keeps the last buffer, so an idle portrait costs
 * one static image (~5 MB working set). If the client dies,
 * board.png's own static print is sitting underneath: the
 * failure mode is a portrait that stopped blinking.
 *
 * Etiquette (checked once a second) — the portrait vacates its
 * panel, by destroying the surface, whenever the panel is not
 * showing the portrait:
 *   - ~/board/page_override exists (inventory page up);
 *   - a foreign swaybg is running (announcement / report card:
 *     any swaybg whose -i image is not under ~/board/);
 *   - Soloist reports an active playing/paused track (the
 *     now-playing tile owns the panel then; same source boardd
 *     polls, checked every 2 s).
 * Hiding is always safe: board.png underneath either shows the
 * static portrait or the thing that replaced it.
 *
 * Assets come from scripts/portrait_prep.py (bead detection,
 * clean patches, masks, PNG conversion — cairo cannot read the
 * WebP prints). portraitd re-runs prep and reloads when the
 * current theme's print changes (Wardrobe swaps), follows the
 * theme via ~/board/theme_now (written by every board render
 * since the portraitd deploy), and re-tints on tint_override
 * changes. Tint factors mirror board.py's, applied to the
 * loaded pixels at load time, the way lightsd pre-tints its
 * bulb colors.
 *
 * Output-cycle hardening is the same three layers as snowd /
 * lightsd (2026-12-05 evening): closed -> recreate, a frame
 * stall that survives one re-arm -> recreate, a surface still
 * unconfigured after 5 s -> recreate.
 */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#include <stdint.h>
#include <ctype.h>
#include <math.h>
#include <time.h>
#include <unistd.h>
#include <fcntl.h>
#include <poll.h>
#include <dirent.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <wayland-client.h>
#include <cairo/cairo.h>

#include "wlr-layer-shell-unstable-v1-client-protocol.h"

#define SW 600
#define SH 667
#define POS_L 184
#define POS_T 1060
/* perf mode: surface size and board-space position halve;
 * drawing stays in 600x667 print space under a cairo scale
 * (see draw_current), so the blink/glint geometry is
 * authored once */
static int buf_w = SW, buf_h = SH;
static int pos_l = POS_L, pos_t = POS_T;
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
#define FRAME_MS 83 /* 12 fps, the preview's cadence */

static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct zwlr_layer_shell_v1 *layer_shell;
static struct wl_surface *surface;
static struct zwlr_layer_surface_v1 *layer_surface;
static bool configured;
static struct wl_display *display;

static int frame_outstanding;
static int cur_gen;
static uint32_t last_frame_wall;
static int stall_rearms;
static uint32_t surface_created_wall;
static volatile int surface_closed;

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

/* ---- theme + tint (mirrors lightsd / board.py) ---- */
static char theme_name[16] = "dark";
static double tint_f[3] = {1.0, 0.68, 0.44};

static void read_theme(void) {
    char path[512], buf[64];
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

/* ---- assets (built by portrait_prep.py) ---- */
static cairo_surface_t *base_surf, *clean_surf[2], *mask_surf[2];
static double eye_x[2], eye_y[2], lens_v[2][4];
static bool assets_ok;
static char loaded_theme[8]; /* "day" | "night" */
static time_t loaded_webp_mtime, tint_mtime_seen;

static cairo_surface_t *load_png(const char *path, bool tint) {
    cairo_surface_t *s = cairo_image_surface_create_from_png(path);
    if (cairo_surface_status(s) != CAIRO_STATUS_SUCCESS) {
        cairo_surface_destroy(s);
        return NULL;
    }
    int w = cairo_image_surface_get_width(s);
    int h = cairo_image_surface_get_height(s);
    cairo_surface_t *out = cairo_image_surface_create(
        CAIRO_FORMAT_ARGB32, w, h);
    cairo_t *cr = cairo_create(out);
    cairo_set_source_surface(cr, s, 0, 0);
    cairo_paint(cr);
    cairo_destroy(cr);
    cairo_surface_destroy(s);
    if (tint) {
        cairo_surface_flush(out);
        unsigned char *d = cairo_image_surface_get_data(out);
        int stride = cairo_image_surface_get_stride(out);
        for (int y = 0; y < h; y++) {
            uint32_t *row = (uint32_t *)(d + (size_t)y * stride);
            for (int x = 0; x < w; x++) {
                uint32_t p = row[x];
                int b = p & 0xff, g = (p >> 8) & 0xff;
                int r = (p >> 16) & 0xff, a = (p >> 24) & 0xff;
                r = (int)(r * tint_f[0]);
                g = (int)(g * tint_f[1]);
                b = (int)(b * tint_f[2]);
                if (r > 255) r = 255;
                if (g > 255) g = 255;
                if (b > 255) b = 255;
                row[x] = ((uint32_t)a << 24) | ((uint32_t)r << 16)
                    | ((uint32_t)g << 8) | (uint32_t)b;
            }
        }
        cairo_surface_mark_dirty(out);
    }
    return out;
}

/* pull the next n integers out of the json after key */
static bool json_ints(const char *txt, const char *key, int n,
                      double *out) {
    const char *p = strstr(txt, key);
    if (!p)
        return false;
    for (int i = 0; i < n; i++) {
        while (*p && !isdigit((unsigned char)*p) && *p != '-')
            p++;
        if (!*p)
            return false;
        char *end;
        out[i] = strtod(p, &end);
        if (end == p)
            return false;
        p = end;
    }
    return true;
}

static void free_assets(void) {
    if (base_surf) cairo_surface_destroy(base_surf);
    base_surf = NULL;
    for (int i = 0; i < 2; i++) {
        if (clean_surf[i]) cairo_surface_destroy(clean_surf[i]);
        if (mask_surf[i]) cairo_surface_destroy(mask_surf[i]);
        clean_surf[i] = mask_surf[i] = NULL;
    }
    assets_ok = false;
}

static bool load_assets(const char *theme) {
    char path[512];
    const char *home = getenv("HOME");
    free_assets();
    read_theme();
    snprintf(path, sizeof(path), "%s/board/portrait_assets/"
             "eyes_%s.json", home, theme);
    FILE *f = fopen(path, "r");
    if (!f)
        return false;
    char txt[1024];
    size_t n = fread(txt, 1, sizeof(txt) - 1, f);
    fclose(f);
    txt[n] = 0;
    double eyes[4], lenses[8];
    if (!json_ints(txt, "\"eyes\"", 4, eyes)
        || !json_ints(txt, "\"lenses\"", 8, lenses))
        return false;
    for (int i = 0; i < 2; i++) {
        eye_x[i] = eyes[i * 2];
        eye_y[i] = eyes[i * 2 + 1];
        for (int k = 0; k < 4; k++)
            lens_v[i][k] = lenses[i * 4 + k];
    }
    snprintf(path, sizeof(path), "%s/board/portrait_assets/"
             "base_%s.png", home, theme);
    base_surf = load_png(path, true);
    bool ok = base_surf != NULL;
    for (int i = 0; i < 2 && ok; i++) {
        snprintf(path, sizeof(path), "%s/board/portrait_assets/"
                 "clean_%s_%d.png", home, theme, i);
        clean_surf[i] = load_png(path, true);
        snprintf(path, sizeof(path), "%s/board/portrait_assets/"
                 "mask_%s_%d.png", home, theme, i);
        mask_surf[i] = load_png(path, false);
        ok = clean_surf[i] && mask_surf[i];
    }
    if (!ok) {
        free_assets();
        return false;
    }
    snprintf(loaded_theme, sizeof(loaded_theme), "%s", theme);
    struct stat st;
    snprintf(path, sizeof(path), "%s/board/avatar_photo_%s.webp",
             home, theme);
    loaded_webp_mtime = stat(path, &st) == 0 ? st.st_mtime : 0;
    snprintf(path, sizeof(path), "%s/board/tint_override", home);
    tint_mtime_seen = stat(path, &st) == 0 ? st.st_mtime : 0;
    assets_ok = true;
    fprintf(stderr, "portraitd: assets loaded (%s), eyes "
            "(%.0f,%.0f) (%.0f,%.0f)\n", theme, eye_x[0], eye_y[0],
            eye_x[1], eye_y[1]);
    return true;
}

static void run_prep(void) {
    char cmd[1024];
    snprintf(cmd, sizeof(cmd), "python3 %s/board/portrait_prep.py"
             " >> %s/board/portraitd-prep.log 2>&1",
             getenv("HOME"), getenv("HOME"));
    int rc = system(cmd);
    fprintf(stderr, "portraitd: ran portrait_prep.py (rc=%d)\n",
            rc);
}

/* ---- drawing ---- */
static const double BLINK_PROFILE[5] = {0.35, 0.7, 1.0, 0.7,
                                        0.35};

static void ellipse_path(cairo_t *cr, double cx, double cy,
                         double rx, double ry) {
    cairo_save(cr);
    cairo_translate(cr, cx, cy);
    cairo_scale(cr, rx, ry);
    cairo_arc(cr, 0, 0, 1, 0, 6.2832);
    cairo_restore(cr);
}

static void draw_frame_cr(cairo_t *cr, double blink_f,
                          double glint_t) {
    cairo_set_operator(cr, CAIRO_OPERATOR_CLEAR);
    cairo_paint(cr);
    cairo_set_operator(cr, CAIRO_OPERATOR_OVER);
    cairo_set_source_surface(cr, base_surf, 0, 0);
    cairo_paint(cr);
    if (blink_f > 0) {
        static const double SEAM[3] = {38, 44, 32};
        for (int i = 0; i < 2; i++) {
            double px0 = eye_x[i] - 22, py0 = eye_y[i] - 22;
            /* lid line in patch rows: sweeps from above the
             * bead to below it as blink_f goes 0 -> 1 (the
             * preview recipe: lid = 9 + (-13 + f*27)) */
            double lid = 9 + (-13 + blink_f * 27);
            if (lid > 0) {
                cairo_save(cr);
                cairo_rectangle(cr, px0, py0, 44, lid);
                cairo_clip(cr);
                cairo_set_source_surface(cr, clean_surf[i],
                                         px0, py0);
                cairo_mask_surface(cr, mask_surf[i], px0, py0);
                cairo_restore(cr);
            }
            if (blink_f > 0.55) {
                set_col(cr, SEAM,
                        0.78 * (blink_f - 0.55) / 0.45);
                cairo_set_line_width(cr, 2);
                cairo_move_to(cr, eye_x[i] - 11, eye_y[i]);
                cairo_curve_to(cr, eye_x[i] - 4, eye_y[i] + 4.2,
                               eye_x[i] + 4, eye_y[i] + 4.2,
                               eye_x[i] + 11, eye_y[i]);
                cairo_stroke(cr);
            }
        }
    }
    if (glint_t >= 0) {
        double env = sin(3.14159265 * glint_t);
        double bx = 170 + 270 * glint_t;
        static const double WHITE[3] = {255, 255, 250};
        double r = (int)(WHITE[0] * tint_f[0]);
        double g = (int)(WHITE[1] * tint_f[1]);
        double b = (int)(WHITE[2] * tint_f[2]);
        if (r > 255) r = 255;
        if (g > 255) g = 255;
        if (b > 255) b = 255;
        cairo_save(cr);
        cairo_new_path(cr);
        for (int i = 0; i < 2; i++)
            ellipse_path(cr, lens_v[i][0], lens_v[i][1],
                         lens_v[i][2], lens_v[i][3]);
        cairo_clip(cr);
        cairo_translate(cr, bx, 212);
        cairo_rotate(cr, -0.314);
        cairo_pattern_t *gr = cairo_pattern_create_linear(
            -60, 0, 60, 0);
        cairo_pattern_add_color_stop_rgba(
            gr, 0.0, r / 255.0, g / 255.0, b / 255.0, 0.0);
        cairo_pattern_add_color_stop_rgba(
            gr, 0.5, r / 255.0, g / 255.0, b / 255.0,
            0.37 * env);
        cairo_pattern_add_color_stop_rgba(
            gr, 1.0, r / 255.0, g / 255.0, b / 255.0, 0.0);
        cairo_set_source(cr, gr);
        cairo_rectangle(cr, -60, -180, 120, 360);
        cairo_fill(cr);
        cairo_pattern_destroy(gr);
        cairo_restore(cr);
    }
}

/* ---- animation state ---- */
static int anim; /* 0 none, 1 blink, 2 glint */
static int anim_frame;
static uint32_t anim_t0;
static uint32_t next_blink, next_glint;
static uint32_t rng_state = 12345;

static uint32_t rng_next(void) {
    rng_state = rng_state * 1103515245 + 12345;
    return (rng_state >> 16) & 0x7fff;
}

static int anim_last_frame(void) {
    /* blink draws profile frames 0..4 plus a final open frame;
     * glint draws t = frame/10 for frames 0..10 (t=1 is env 0,
     * already the static picture) */
    return anim == 1 ? 5 : 10;
}

static void draw_and_commit(void);
static void frame_done(void *data, struct wl_callback *cb,
                       uint32_t ms);
static const struct wl_callback_listener frame_listener = {
    .done = frame_done,
};

static void draw_current(struct buffer *b) {
    double blink_f = 0, glint_t = -1;
    if (anim == 1)
        blink_f = anim_frame <= 4 ? BLINK_PROFILE[anim_frame]
                                  : 0.0;
    else if (anim == 2)
        glint_t = anim_frame / 10.0;
    cairo_save(b->cr);
    cairo_scale(b->cr, draw_scale, draw_scale);
    draw_frame_cr(b->cr, blink_f, glint_t);
    cairo_restore(b->cr);
    cairo_surface_flush(b->cs);
}

static void draw_and_commit(void) {
    struct buffer *b = NULL;
    for (int i = 0; i < NBUF; i++)
        if (!bufs[i].busy) {
            b = &bufs[i];
            break;
        }
    if (!b)
        return;
    if (!b->wlbuf)
        return; /* buffers are (re)created in buffer_init_all */
    draw_current(b);
    b->busy = true;
    wl_surface_attach(surface, b->wlbuf, 0, 0);
    wl_surface_damage_buffer(surface, 0, 0, buf_w, buf_h);
    struct wl_callback *cb = wl_surface_frame(surface);
    wl_callback_add_listener(cb, &frame_listener,
                             (void *)(intptr_t)cur_gen);
    wl_surface_commit(surface);
    wl_display_flush(display);
    frame_outstanding = 1;
    last_frame_wall = wall_now_ms();
    if (getenv("PORTRAITD_DEBUG"))
        fprintf(stderr, "portraitd: draw anim=%d frame=%d\n",
                anim, anim_frame);
}

static void frame_done(void *data, struct wl_callback *cb,
                       uint32_t ms) {
    (void)ms;
    wl_callback_destroy(cb);
    last_frame_wall = wall_now_ms();
    if ((int)(intptr_t)data != cur_gen)
        return;
    frame_outstanding = 0;
    stall_rearms = 0;
    if (!anim)
        return; /* static frame: the chain ends, we sleep */
    uint32_t elapsed = wall_now_ms() - anim_t0;
    int want = (int)(elapsed / FRAME_MS);
    if (want <= anim_frame) {
        /* early callback: keep the chain alive, draw nothing */
        struct wl_callback *ncb = wl_surface_frame(surface);
        wl_callback_add_listener(ncb, &frame_listener,
                                 (void *)(intptr_t)cur_gen);
        wl_surface_commit(surface);
        wl_display_flush(display);
        frame_outstanding = 1;
        return;
    }
    anim_frame = want;
    if (anim_frame > anim_last_frame()) {
        if (anim == 1)
            next_blink = wall_now_ms() + 2800 + rng_next() % 2700;
        else
            next_glint = wall_now_ms() + 12000 + rng_next() % 8000;
        anim = 0;
        return;
    }
    draw_and_commit();
}

/* ---- etiquette ---- */
static bool foreign_swaybg(void) {
    char home_board[512];
    snprintf(home_board, sizeof(home_board), "%s/board/",
             getenv("HOME"));
    DIR *d = opendir("/proc");
    if (!d)
        return false;
    bool foreign = false;
    struct dirent *e;
    while ((e = readdir(d)) && !foreign) {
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
        /* judge only the token after -i (argv[0] is the swaybg
         * binary itself, an absolute path outside ~/board/) */
        size_t i = 0;
        const char *img = NULL;
        while (i < n) {
            const char *tok = buf + i;
            size_t len = strlen(tok);
            if (strcmp(tok, "-i") == 0 && i + len + 1 < n)
                img = tok + len + 1;
            i += len + 1;
        }
        if (img && strncmp(img, home_board,
                           strlen(home_board)) != 0)
            foreign = true;
    }
    closedir(d);
    return foreign;
}

static bool np_active(void) {
    /* Boss's pause timeout (2026-12-11): boardd publishes
       ~/board/np_yield when a pause runs over five minutes; the
       portrait slot is ours again until the file clears. */
    char ypath[512];
    snprintf(ypath, sizeof(ypath), "%s/board/np_yield",
             getenv("HOME"));
    if (access(ypath, F_OK) == 0)
        return false;
    char cmd[512];
    snprintf(cmd, sizeof(cmd), "%s/soloist/soloist ctl now "
             "--json 2>/dev/null", getenv("HOME"));
    FILE *p = popen(cmd, "r");
    if (!p)
        return false;
    char buf[8192];
    size_t n = fread(buf, 1, sizeof(buf) - 1, p);
    pclose(p);
    buf[n] = 0;
    bool active = strstr(buf, "\"is_active\": true")
        || strstr(buf, "\"is_active\":true");
    bool playing = strstr(buf, "\"status\": \"playing\"")
        || strstr(buf, "\"status\":\"playing\"")
        || strstr(buf, "\"status\": \"paused\"")
        || strstr(buf, "\"status\":\"paused\"");
    return active && playing;
}

/* ---- wayland plumbing (same pattern as snowd/lightsd) ---- */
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
    snprintf(name, sizeof(name), "/portraitd-%d-%d", getpid(),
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

static void layer_configure(void *data,
                            struct zwlr_layer_surface_v1 *ls,
                            uint32_t serial, uint32_t w,
                            uint32_t h) {
    (void)data;
    (void)ls;
    (void)w;
    (void)h;
    zwlr_layer_surface_v1_ack_configure(layer_surface, serial);
    if (!configured) {
        configured = true;
        last_frame_wall = wall_now_ms();
        stall_rearms = 0;
        fprintf(stderr, "portraitd: configured\n");
        for (int i = 0; i < NBUF; i++)
            if (!bufs[i].wlbuf)
                buffer_init(&bufs[i]);
        draw_and_commit();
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

static void destroy_surface(void) {
    if (layer_surface)
        zwlr_layer_surface_v1_destroy(layer_surface);
    layer_surface = NULL;
    if (surface)
        wl_surface_destroy(surface);
    surface = NULL;
    configured = false;
    frame_outstanding = 0;
    anim = 0;
    cur_gen++;
    for (int i = 0; i < NBUF; i++)
        bufs[i].busy = false;
}

static void create_surface(void) {
    surface = wl_compositor_create_surface(compositor);
    layer_surface = zwlr_layer_shell_v1_get_layer_surface(
        layer_shell, surface, NULL,
        ZWLR_LAYER_SHELL_V1_LAYER_BOTTOM, "portrait");
    zwlr_layer_surface_v1_add_listener(layer_surface,
                                       &layer_listener, NULL);
    zwlr_layer_surface_v1_set_anchor(
        layer_surface,
        ZWLR_LAYER_SURFACE_V1_ANCHOR_TOP
            | ZWLR_LAYER_SURFACE_V1_ANCHOR_LEFT);
    zwlr_layer_surface_v1_set_exclusive_zone(layer_surface, 0);
    zwlr_layer_surface_v1_set_keyboard_interactivity(
        layer_surface,
        ZWLR_LAYER_SURFACE_V1_KEYBOARD_INTERACTIVITY_NONE);
    zwlr_layer_surface_v1_set_size(layer_surface, buf_w, buf_h);
    zwlr_layer_surface_v1_set_margin(layer_surface, pos_t, 0, 0,
                                       pos_l);
    wl_surface_commit(surface);
    wl_display_flush(display);
    surface_created_wall = wall_now_ms();
}

int main(int argc, char **argv) {
    const char *home = getenv("HOME");
    rng_state = (uint32_t)time(NULL) ^ (uint32_t)getpid();

    /* diagnostic mode: render the three key frames with the
     * live assets and exit — no Wayland. Verifies the cairo
     * port against the approved PIL preview without touching
     * the panel. */
    if (argc >= 3 && strcmp(argv[1], "--dump") == 0) {
        read_theme();
        const char *theme = strcmp(theme_name, "light") == 0
            ? "day" : "night";
        if (!load_assets(theme)) {
            run_prep();
            if (!load_assets(theme)) {
                fprintf(stderr, "portraitd dump: no assets\n");
                return 1;
            }
        }
        struct {
            const char *name;
            double blink, glint;
        } shots[3] = {{"static", 0, -1},
                      {"blink", 1.0, -1},
                      {"glint", 0, 0.5}};
        for (int i = 0; i < 3; i++) {
            cairo_surface_t *cs = cairo_image_surface_create(
                CAIRO_FORMAT_ARGB32, SW, SH);
            cairo_t *cr = cairo_create(cs);
            draw_frame_cr(cr, shots[i].blink, shots[i].glint);
            cairo_surface_flush(cs);
            char out[512];
            snprintf(out, sizeof(out), "%s/dump_%s.png", argv[2],
                     shots[i].name);
            cairo_surface_write_to_png(cs, out);
            cairo_destroy(cr);
            cairo_surface_destroy(cs);
            fprintf(stderr, "portraitd dump: %s\n", out);
        }
        return 0;
    }

    if (perf_on()) {
        draw_scale = 0.5;
        buf_w = SW / 2;
        buf_h = (SH + 1) / 2;
        pos_l = POS_L / 2;
        pos_t = POS_T / 2;
    }

    /* initial assets: prep if missing, then load */
    read_theme();
    {
        const char *theme = strcmp(theme_name, "light") == 0
            ? "day" : "night";
        if (!load_assets(theme)) {
            run_prep();
            load_assets(theme);
        }
    }

    display = wl_display_connect(NULL);
    if (!display) {
        fprintf(stderr, "portraitd: cannot connect to wayland\n");
        return 1;
    }
    struct wl_registry *reg = wl_display_get_registry(display);
    wl_registry_add_listener(reg, &registry_listener, NULL);
    wl_display_roundtrip(display);
    if (!compositor || !shm || !layer_shell) {
        fprintf(stderr, "portraitd: missing globals\n");
        return 1;
    }

    bool vacated = false, np_cache = false;
    uint32_t last_etiquette = 0, last_np = 0, last_assets = 0;
    next_blink = wall_now_ms() + 1500;
    next_glint = wall_now_ms() + 9000;

    while (1) {
        uint32_t now = wall_now_ms();

        /* etiquette, 1 s cadence (np on its own 2 s cadence) */
        if (now - last_etiquette >= 1000) {
            last_etiquette = now;
            char path[512];
            snprintf(path, sizeof(path), "%s/board/page_override",
                     home);
            bool v = access(path, F_OK) == 0 || foreign_swaybg();
            if (now - last_np >= 2000) {
                last_np = now;
                np_cache = np_active();
            }
            v = v || np_cache;
            if (v != vacated) {
                vacated = v;
                fprintf(stderr, "portraitd: %s\n",
                        vacated ? "vacating (panel is not ours)"
                                : "panel is ours again");
                if (vacated && layer_surface)
                    destroy_surface();
            }
        }

        /* asset freshness, 5 s cadence */
        if (now - last_assets >= 5000) {
            last_assets = now;
            read_theme();
            const char *want = strcmp(theme_name, "light") == 0
                ? "day" : "night";
            bool reload = !assets_ok
                || strcmp(want, loaded_theme) != 0;
            struct stat st;
            char path[512];
            snprintf(path, sizeof(path), "%s/board/tint_override",
                     home);
            time_t tm = stat(path, &st) == 0 ? st.st_mtime : 0;
            if (tm != tint_mtime_seen)
                reload = true;
            snprintf(path, sizeof(path),
                     "%s/board/avatar_photo_%s.webp", home, want);
            time_t wm = stat(path, &st) == 0 ? st.st_mtime : 0;
            if (assets_ok && wm > loaded_webp_mtime) {
                run_prep();
                reload = true;
            }
            if (reload) {
                if (load_assets(want) && layer_surface
                    && configured && !anim)
                    draw_and_commit();
            }
        }

        bool want_surface = assets_ok && !vacated;
        if (want_surface && !layer_surface) {
            create_surface();
        }
        if (surface_closed) {
            destroy_surface();
            surface_closed = 0;
            wait_ms(display, 2000); /* retry cadence */
            continue;
        }
        if (!layer_surface) {
            wait_ms(display, 250);
            continue;
        }
        if (!configured) {
            if (wall_now_ms() - surface_created_wall > 5000) {
                fprintf(stderr, "portraitd: never configured, "
                                "recreating\n");
                surface_closed = 1;
            }
            wait_ms(display, 250);
            continue;
        }

        /* animation scheduling */
        now = wall_now_ms();
        if (!anim && now >= next_blink) {
            anim = 1;
            anim_frame = 0;
            anim_t0 = now;
            draw_and_commit();
        } else if (!anim && now >= next_glint) {
            anim = 2;
            anim_frame = 0;
            anim_t0 = now;
            draw_and_commit();
        }

        /* frame-chain watchdog (only while a chain is live) */
        if (frame_outstanding
            && wall_now_ms() - last_frame_wall > 2000) {
            if (stall_rearms >= 1) {
                fprintf(stderr, "portraitd: surface presumed "
                                "orphaned, recreating\n");
                stall_rearms = 0;
                surface_closed = 1;
                continue;
            }
            fprintf(stderr, "portraitd: frame chain stalled, "
                            "re-arming\n");
            stall_rearms++;
            cur_gen++;
            frame_outstanding = 0;
            last_frame_wall = wall_now_ms();
            if (anim)
                draw_and_commit();
        } else if (!frame_outstanding && anim) {
            draw_and_commit(); /* backstop, e.g. buffers busy */
        }

        wait_ms(display, anim ? 30 : 200);
    }
    return 0;
}

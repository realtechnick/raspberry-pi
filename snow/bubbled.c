/* bubbled — the droplets board's animated middle layer.
 *
 * A transparent zwlr_layer_shell_v1 surface on the BOTTOM
 * layer: above the swaybg background (bg.png), below glassd's
 * glass (fg.png, TOP layer). Two jobs, both Boss's design:
 *   1. the underlay — soft luminous discs drifting and rising
 *      behind the droplets, showing through their glass;
 *   2. thread beads — three beads per connector thread riding
 *      the polylines board.py exports to threads.json, swelling
 *      as they travel, softening inside a droplet, absorbed at
 *      the parent;
 *   3. the aurora bands (2026-12-18) — the sky's teal/green/
 *      violet sine ribbons, once baked into bg.png, now soft
 *      sprites animated with a travelling wave phase from
 *      the "bands" spec in threads.json.
 *   4. the weather (Boss, 2026-12-28) — the animated half of
 *      droplets.py's weather system: drifting cloud masses
 *      when overcast, rain streaks + drips running off the
 *      droplets when raining, falling snow when snowing.
 *      The baked half (muted sky, snow caps, ground cover)
 *      stays in the render; the condition word and the drip
 *      anchors arrive in threads.json ("wx", "drips"). A
 *      ~/board/wx_override file wins over the live weather
 *      in both layers, for auditioning a sky on the panel.
 * Motion parameters mirror droplets.py's underlay_layer /
 * thread_beads_layer (the lab previews Boss approved). The
 * daemon re-reads threads.json when it changes (every board
 * render, ~1/min) and never needs to know the layout.
 *
 * Buffer is 1280x720 (720p since 2026-12-28, Boss's
 * call) with a viewporter destination at the output's
 * logical size — the snowd trick; drawing happens in
 * 1920x1080 user space through a 2/3 cairo scale, and
 * coordinates in threads.json are 3840x2160 space and
 * scale by 0.5 into user space.
 * Frame callbacks pace at the output refresh; the watchdog /
 * surface-recreation hardening is snowd's, adopted wholesale.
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
#include <ctype.h>
#include <dirent.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <wayland-client.h>
#include <cairo/cairo.h>

#include "wlr-layer-shell-unstable-v1-client-protocol.h"
#include "viewporter-client-protocol.h"

/* The buffer is 1280x720 (Boss, 2026-12-28): all drawing
 * happens in a 1920x1080 user space (VW x VH) and the
 * buffer's cairo context carries a 2/3 scale, so the
 * compositor's upscale does the rest. Weather frames
 * were CPU-bound at 1080p; 720p quarters the pixels and
 * roughly doubles the frame rate. Everything in this
 * layer is soft — bubbles, aurora, streaks — except the
 * thread beads, which soften slightly. */
#define BW 1280
#define BH 720
#define VW 1920
#define VH 1080
#define NBUF 2
#define MAX_THREADS 24
#define MAX_PTS 160
#define MAX_BLOBS 48
#define MAX_SPARKLES 160
#define MAX_BANDS 6
#define NDISCS 17
#define TRAVEL 7.0

static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct zwlr_layer_shell_v1 *layer_shell;
static struct wp_viewporter *viewporter;
static struct wp_viewport *viewport;
static struct wl_surface *surface;
static struct zwlr_layer_surface_v1 *layer_surface;
static bool configured;
static double elapsed;

/* ---------------- threads.json data ---------------- */
struct thread {
    int n;
    float x[MAX_PTS], y[MAX_PTS];
};
static struct thread threads[MAX_THREADS];
static int nthreads;
static float blobs[MAX_BLOBS][4]; /* cx, cy, R, squash (4K) */
static float sparkles[MAX_SPARKLES][4]; /* x, y, size, phase (4K) */
static int nsparkles = 0;
/* thank-you bubble pops (Boss, 2026-12-30): the renderer
 * exports [x, y, R, r, g, b, born] in threads.json when a
 * droplet completes; the droplet's own done-glow gathers,
 * lifts off and forms a glass bubble in that color, which
 * rises and bursts into sparkles of the same color */
#define MAX_POPS 4
static float pop_defs[MAX_POPS][6];
static double pop_born[MAX_POPS]; /* epoch s; float can't hold it */
static int npop_defs = 0;
struct pop {
    int active;
    double t0;
    float x, y, R;      /* droplet center + radius (4K) */
    float r, g, b;      /* the droplet's glow color 0..1 */
    double bx, by, br;  /* bubble center + radius (buffer) */
};
static struct pop pops[MAX_POPS];
static double pop_played[16];
static int npop_played = 0;
/* aurora bands (Boss, 2026-12-18): base_y, amp, r, g, b,
 * alpha, thick (4K space) — exported by the renderer via
 * threads.json; animated live below */
static float bands[MAX_BANDS][7];
static int nbands = 0;
static cairo_surface_t *band_sprites[MAX_BANDS];
static double band_sprite_dk = -1.0;
static int nblobs;
static double dk_now = 0.0;
/* night tint (Boss, 2026-12-22): channel scale exported by
 * the renderer in threads.json ("tint": [r, g, b]) -- the
 * Python layers are baked with it, and bubbled matches its
 * aurora, discs, beads and sparkles to the same scale */
static double ntint_r = 1.0, ntint_g = 1.0, ntint_b = 1.0;
static double sprite_ntint[3] = {1.0, 1.0, 1.0};
static void sprites_build(void);
static time_t threads_mtime;

/* weather (Boss, 2026-12-28): the condition word from
 * threads.json ("wx"), or ~/board/wx_override when present;
 * drip anchors [x, y, R, squash] in 4K space with the label
 * crc the drip timing derives from */
#define MAX_DRIPS 24
static char wx_now[16] = "clear";
static float drips[MAX_DRIPS][4];
static uint32_t drip_seed[MAX_DRIPS];
static int ndrips = 0;
static time_t wxovr_mtime = 0;

static char *home_path(const char *rel) {
    static char buf[512];
    snprintf(buf, sizeof(buf), "%s/%s", getenv("HOME"), rel);
    return buf;
}

/* tiny scanner for our own JSON shape: numbers in order */
static const char *next_num(const char *p, double *out) {
    while (*p && !((*p >= '0' && *p <= '9') || *p == '-'))
        p++;
    if (!*p)
        return NULL;
    char *end;
    *out = strtod(p, &end);
    return end;
}

static void load_threads(void) {
    /* home_path returns a shared static buffer — copy the
     * path before anything else calls it. The wx_override
     * stat below overwrote it once (2026-12-28): fopen
     * then read the 4-byte override file as if it were
     * threads.json, every array parse found nothing, and
     * wx stayed "clear" unless an override set it. */
    char pathbuf[512];
    snprintf(pathbuf, sizeof(pathbuf), "%s",
             home_path("board/droplets/threads.json"));
    const char *path = pathbuf;
    struct stat st;
    if (stat(path, &st) != 0)
        return;
    /* a wx_override appearing / changing / vanishing also
     * forces a reload, so a sky can be auditioned without
     * waiting for the next board render */
    struct stat ost;
    time_t omt = 0;
    if (stat(home_path("board/wx_override"), &ost) == 0)
        omt = ost.st_mtime;
    if (st.st_mtime == threads_mtime && nthreads >= 0
        && threads_mtime != 0 && omt == wxovr_mtime)
        return;
    wxovr_mtime = omt;
    FILE *f = fopen(path, "r");
    if (!f)
        return;
    static char buf[1 << 20];
    size_t len = fread(buf, 1, sizeof(buf) - 1, f);
    fclose(f);
    buf[len] = 0;
    threads_mtime = st.st_mtime;

    /* threads: sequence of "pts": [[x,y],...] groups. Each
     * array is isolated by bracket matching, then its numbers
     * are read pairwise — no guessing at pair boundaries. */
    nthreads = 0;
    const char *p = strstr(buf, "\"threads\"");
    const char *blobs_at = strstr(buf, "\"blobs\"");
    if (p) {
        while (nthreads < MAX_THREADS) {
            const char *pp = strstr(p, "\"pts\"");
            if (!pp || (blobs_at && pp > blobs_at))
                break;
            pp = strchr(pp, '[');
            if (!pp)
                break;
            int depth = 0;
            const char *end = pp;
            for (; *end; end++) {
                if (*end == '[')
                    depth++;
                else if (*end == ']' && --depth == 0)
                    break;
            }
            struct thread *t = &threads[nthreads];
            t->n = 0;
            const char *q = pp;
            while (q < end && t->n < MAX_PTS) {
                double x, y;
                const char *q1 = next_num(q, &x);
                if (!q1 || q1 > end)
                    break;
                const char *q2 = next_num(q1, &y);
                if (!q2 || q2 > end)
                    break;
                t->x[t->n] = (float)x;
                t->y[t->n] = (float)y;
                t->n++;
                q = q2;
            }
            if (t->n >= 2)
                nthreads++;
            p = end;
        }
    }
    /* blobs: [[x, y, R, squash], ...] — same treatment */
    nblobs = 0;
    if (blobs_at) {
        const char *start = strchr(blobs_at, '[');
        if (start) {
            int depth = 0;
            const char *end = start;
            for (; *end; end++) {
                if (*end == '[')
                    depth++;
                else if (*end == ']' && --depth == 0)
                    break;
            }
            const char *q = start;
            while (q < end && nblobs < MAX_BLOBS) {
                double v[4];
                const char *qq = q;
                int ok = 1;
                for (int i = 0; i < 4; i++) {
                    qq = next_num(qq, &v[i]);
                    if (!qq || qq > end) {
                        ok = 0;
                        break;
                    }
                }
                if (!ok)
                    break;
                for (int i = 0; i < 4; i++)
                    blobs[nblobs][i] = (float)v[i];
                nblobs++;
                q = qq;
            }
        }
    }
    /* sparkles: [[x, y, size, phase], ...] — present only
     * when the renderer says the day is complete (v80) */
    nsparkles = 0;
    const char *spk_at = strstr(buf, "\"sparkles\"");
    if (spk_at) {
        const char *start = strchr(spk_at, '[');
        if (start) {
            int depth = 0;
            const char *end = start;
            for (; *end; end++) {
                if (*end == '[')
                    depth++;
                else if (*end == ']' && --depth == 0)
                    break;
            }
            const char *q = start;
            while (q < end && nsparkles < MAX_SPARKLES) {
                double v[4];
                const char *qq = q;
                int ok = 1;
                for (int i = 0; i < 4; i++) {
                    qq = next_num(qq, &v[i]);
                    if (!qq || qq > end) {
                        ok = 0;
                        break;
                    }
                }
                if (!ok)
                    break;
                for (int i = 0; i < 4; i++)
                    sparkles[nsparkles][i] = (float)v[i];
                nsparkles++;
                q = qq;
            }
        }
    }
    /* pops: [[x, y, R, r, g, b, born], ...] — completion
     * events from the renderer (Boss, 2026-12-30) */
    npop_defs = 0;
    const char *pop_at = strstr(buf, "\"pops\"");
    if (pop_at) {
        const char *start = strchr(pop_at, '[');
        if (start) {
            int depth = 0;
            const char *end = start;
            for (; *end; end++) {
                if (*end == '[')
                    depth++;
                else if (*end == ']' && --depth == 0)
                    break;
            }
            const char *q = start;
            while (q < end && npop_defs < MAX_POPS) {
                double v[7];
                const char *qq = q;
                int ok = 1;
                for (int i = 0; i < 7; i++) {
                    qq = next_num(qq, &v[i]);
                    if (!qq || qq > end) {
                        ok = 0;
                        break;
                    }
                }
                if (!ok)
                    break;
                for (int i = 0; i < 6; i++)
                    pop_defs[npop_defs][i] = (float)v[i];
                pop_born[npop_defs] = v[6];
                npop_defs++;
                q = qq;
            }
        }
    }
    /* activate fresh pops: born within the last 45 s and
     * never played. Every seen born is remembered either
     * way, so a restart never replays history. */
    {
        double now_s = (double)time(NULL);
        for (int i = 0; i < npop_defs; i++) {
            double born = pop_born[i];
            int seen = 0;
            for (int j = 0; j < npop_played; j++)
                if (pop_played[j] == born) {
                    seen = 1;
                    break;
                }
            if (seen)
                continue;
            pop_played[npop_played % 16] = born;
            npop_played++;
            if (born < now_s - 45.0 || born > now_s + 5.0)
                continue;
            for (int j = 0; j < MAX_POPS; j++) {
                if (pops[j].active)
                    continue;
                pops[j].active = 1;
                pops[j].t0 = elapsed;
                pops[j].x = pop_defs[i][0];
                pops[j].y = pop_defs[i][1];
                pops[j].R = pop_defs[i][2];
                pops[j].r = pop_defs[i][3] / 255.0f;
                pops[j].g = pop_defs[i][4] / 255.0f;
                pops[j].b = pop_defs[i][5] / 255.0f;
                fprintf(stderr, "bubbled: pop! glow "
                        "(%.2f, %.2f, %.2f) at (%.0f, %.0f) "
                        "R %.0f\n", pops[j].r, pops[j].g,
                        pops[j].b, pops[j].x, pops[j].y,
                        pops[j].R);
                break;
            }
        }
    }
    /* bands: [[base_y, amp, r, g, b, alpha, thick], ...]
     * — the aurora spec from droplets.py RIBBONS */
    nbands = 0;
    const char *bnd_at = strstr(buf, "\"bands\"");
    if (bnd_at) {
        const char *start = strchr(bnd_at, '[');
        if (start) {
            int depth = 0;
            const char *end = start;
            for (; *end; end++) {
                if (*end == '[')
                    depth++;
                else if (*end == ']' && --depth == 0)
                    break;
            }
            const char *q = start;
            while (q < end && nbands < MAX_BANDS) {
                double v[7];
                const char *qq = q;
                int ok = 1;
                for (int i = 0; i < 7; i++) {
                    qq = next_num(qq, &v[i]);
                    if (!qq || qq > end) {
                        ok = 0;
                        break;
                    }
                }
                if (!ok)
                    break;
                for (int i = 0; i < 7; i++)
                    bands[nbands][i] = (float)v[i];
                nbands++;
                q = qq;
            }
        }
    }
    const char *dkp = strstr(buf, "\"dk\"");
    if (dkp) {
        double v;
        if (next_num(dkp + 4, &v))
            dk_now = v;
    }
    const char *tp = strstr(buf, "\"tint\"");
    if (tp) {
        double v[3];
        const char *q = tp + 6;
        int ok = 1;
        for (int i = 0; i < 3; i++) {
            q = next_num(q, &v[i]);
            if (!q) {
                ok = 0;
                break;
            }
        }
        if (ok) {
            ntint_r = v[0];
            ntint_g = v[1];
            ntint_b = v[2];
        }
    }
    /* weather: "wx": "overcast" from the renderer */
    const char *wxp = strstr(buf, "\"wx\"");
    if (wxp) {
        const char *q1 = strchr(wxp + 4, '"');
        if (q1) {
            const char *q2 = strchr(q1 + 1, '"');
            if (q2 && q2 - q1 > 1 && q2 - q1 < 16) {
                memcpy(wx_now, q1 + 1, (size_t)(q2 - q1 - 1));
                wx_now[q2 - q1 - 1] = 0;
            }
        }
    }
    /* drips: [[x, y, R, squash, label_crc], ...] */
    ndrips = 0;
    const char *drp_at = strstr(buf, "\"drips\"");
    if (drp_at) {
        const char *start = strchr(drp_at, '[');
        if (start) {
            int depth = 0;
            const char *end = start;
            for (; *end; end++) {
                if (*end == '[')
                    depth++;
                else if (*end == ']' && --depth == 0)
                    break;
            }
            const char *q = start;
            while (q < end && ndrips < MAX_DRIPS) {
                double v[5];
                const char *qq = q;
                int ok = 1;
                for (int i = 0; i < 5; i++) {
                    qq = next_num(qq, &v[i]);
                    if (!qq || qq > end) {
                        ok = 0;
                        break;
                    }
                }
                if (!ok)
                    break;
                for (int i = 0; i < 4; i++)
                    drips[ndrips][i] = (float)v[i];
                drip_seed[ndrips] = (uint32_t)v[4];
                ndrips++;
                q = qq;
            }
        }
    }
    /* wx_override wins over the live condition (the feed
     * honors the same file for the baked layers) */
    {
        FILE *f = fopen(home_path("board/wx_override"), "r");
        if (f) {
            char ob[32] = "";
            if (fgets(ob, sizeof(ob), f) != NULL) {
                for (char *c = ob; *c; c++)
                    if (*c == '\n' || *c == '\r')
                        *c = 0;
                if (strcmp(ob, "clear") == 0
                    || strcmp(ob, "overcast") == 0
                    || strcmp(ob, "rain") == 0
                    || strcmp(ob, "snow") == 0)
                    snprintf(wx_now, sizeof(wx_now), "%s", ob);
            }
            fclose(f);
        }
    }
    /* the tint moved: rebuild the pre-rendered sprites in
     * the new scale and force the aurora sprites to follow */
    if (fabs(ntint_r - sprite_ntint[0]) > 0.01
        || fabs(ntint_g - sprite_ntint[1]) > 0.01
        || fabs(ntint_b - sprite_ntint[2]) > 0.01) {
        sprites_build();
        sprite_ntint[0] = ntint_r;
        sprite_ntint[1] = ntint_g;
        sprite_ntint[2] = ntint_b;
        band_sprite_dk = -1.0;
    }
    fprintf(stderr, "bubbled: threads.json: %d threads, "
            "%d blobs, dk %.2f, wx %s, %d drips\n",
            nthreads, nblobs, dk_now, wx_now, ndrips);
}

static bool inside_blob(float x, float y) {
    for (int i = 0; i < nblobs; i++) {
        float dx = (x - blobs[i][0]) / blobs[i][2];
        float dy = (y - blobs[i][1]) / (blobs[i][2] * blobs[i][3]);
        if (dx * dx + dy * dy <= 1.0f)
            return true;
    }
    return false;
}

/* ---------------- underlay discs ---------------- */
struct disc {
    float br, bx0, base_y, rate, speed, sway_a, sway_f, phase;
    float strength;
    int tint;
};
static struct disc discs[NDISCS];
static const float tint_rgb[4][3] = {
    {1.0f, 1.0f, 1.0f}, {0.824f, 0.922f, 1.0f},
    {1.0f, 0.941f, 0.863f}, {0.882f, 0.980f, 0.922f},
};
static float frand(float lo, float hi) {
    return lo + (hi - lo) * (rand() / (float)RAND_MAX);
}
static void discs_init(void) {
    srand(31);
    for (int i = 0; i < NDISCS; i++) {
        struct disc *d = &discs[i];
        d->br = frand(26, 130);
        d->bx0 = frand(0, 3840);
        d->rate = frand(14, 42);
        d->base_y = frand(0, 2560);
        d->phase = frand(0, 6.2832f);
        d->tint = (int)frand(0, 3.999f);
        d->speed = frand(8, 45);
        d->sway_a = frand(10, 34);
        d->sway_f = frand(0.3f, 0.8f);
        d->strength = frand(0.6f, 1.15f);
    }
}
/* hero bubbles: deliberate tracks, wrapped so they keep
 * passing under the glass forever */
static const float heroes[3][5] = {
    {2430, 1270, 56, -40, 95},
    {660, 2080, 48, -27, 80},
    {1680, 1180, 44, -42, 64},
};

/* disc sprites: sizes x tints, rendered once. A sprite is a
 * soft luminous disc: gentle radial falloff, a brighter rim
 * ring, a top glow wash — the Python layer's disc, pre-blurred
 * by construction. */
#define NDSIZES 6
static const int dsize_rad[NDSIZES] = {16, 28, 44, 64, 92, 128};
static cairo_surface_t *dsprites[4][NDSIZES];
static cairo_surface_t *bead_out, *bead_in;
#define BEAD_R 18

static void sprites_build(void) {
    for (int t = 0; t < 4; t++) {
        for (int i = 0; i < NDSIZES; i++) {
            if (dsprites[t][i])
                cairo_surface_destroy(dsprites[t][i]);
            int R = dsize_rad[i], S = 2 * R + 4;
            cairo_surface_t *s = cairo_image_surface_create(
                CAIRO_FORMAT_ARGB32, S, S);
            cairo_t *c = cairo_create(s);
            float cx = S / 2.0f, cy = S / 2.0f;
            double tr = tint_rgb[t][0] * ntint_r;
            double tg = tint_rgb[t][1] * ntint_g;
            double tb = tint_rgb[t][2] * ntint_b;
            cairo_pattern_t *g = cairo_pattern_create_radial(
                cx, cy, R * 0.1, cx, cy, R);
            cairo_pattern_add_color_stop_rgba(
                g, 0.0, tr, tg, tb, 0.16);
            cairo_pattern_add_color_stop_rgba(
                g, 0.75, tr, tg, tb, 0.13);
            cairo_pattern_add_color_stop_rgba(
                g, 0.97, tr, tg, tb, 0.05);
            cairo_pattern_add_color_stop_rgba(
                g, 1.0, tr, tg, tb, 0.0);
            cairo_set_source(c, g);
            cairo_arc(c, cx, cy, R, 0, 6.2832f);
            cairo_fill(c);
            cairo_pattern_destroy(g);
            /* rim of light */
            cairo_set_source_rgba(c, ntint_r, ntint_g, ntint_b,
                                  0.55);
            cairo_set_line_width(c, 2.2);
            cairo_arc(c, cx, cy, R * 0.965, 0, 6.2832f);
            cairo_stroke(c);
            /* top glow wash */
            cairo_pattern_t *g2 = cairo_pattern_create_radial(
                cx, cy - R * 0.55f, 2, cx, cy - R * 0.55f,
                R * 0.62f);
            cairo_pattern_add_color_stop_rgba(g2, 0, ntint_r,
                                              ntint_g, ntint_b,
                                              0.30);
            cairo_pattern_add_color_stop_rgba(g2, 1, ntint_r,
                                              ntint_g, ntint_b,
                                              0.0);
            cairo_set_source(c, g2);
            cairo_arc(c, cx, cy - R * 0.55f, R * 0.62f, 0,
                      6.2832f);
            cairo_fill(c);
            cairo_pattern_destroy(g2);
            cairo_destroy(c);
            cairo_surface_flush(s);
            dsprites[t][i] = s;
        }
    }
    /* bead sprites (v64: soft warm gold. v69, Boss: the pale
     * core matched the line's own core color, so the dots
     * vanished into the line — now a saturated LEMON yellow,
     * a different hue from the amber line, opaque at the
     * center with a deep-gold rim. Inside form is the same
     * lemon turned down, for beads crossing a droplet. */
    {
        int S = 2 * BEAD_R + 4;
        if (bead_out)
            cairo_surface_destroy(bead_out);
        if (bead_in)
            cairo_surface_destroy(bead_in);
        bead_out = cairo_image_surface_create(CAIRO_FORMAT_ARGB32,
                                              S, S);
        cairo_t *c = cairo_create(bead_out);
        float cx = S / 2.0f, cy = S / 2.0f;
        cairo_pattern_t *g = cairo_pattern_create_radial(
            cx, cy, 0, cx, cy, BEAD_R);
        cairo_pattern_add_color_stop_rgba(g, 0.0, ntint_r,
                                          0.94 * ntint_g,
                                          0.43 * ntint_b, 0.95);
        cairo_pattern_add_color_stop_rgba(g, 0.30, ntint_r,
                                          0.90 * ntint_g,
                                          0.32 * ntint_b, 0.72);
        cairo_pattern_add_color_stop_rgba(g, 0.55, ntint_r,
                                          0.84 * ntint_g,
                                          0.20 * ntint_b, 0.42);
        cairo_pattern_add_color_stop_rgba(g, 0.80, 0.99 * ntint_r,
                                          0.76 * ntint_g,
                                          0.12 * ntint_b, 0.16);
        cairo_pattern_add_color_stop_rgba(g, 1.0, 0.96 * ntint_r,
                                          0.68 * ntint_g,
                                          0.10 * ntint_b, 0.0);
        cairo_set_source(c, g);
        cairo_arc(c, cx, cy, BEAD_R, 0, 6.2832f);
        cairo_fill(c);
        cairo_pattern_destroy(g);
        cairo_destroy(c);
        cairo_surface_flush(bead_out);

        bead_in = cairo_image_surface_create(CAIRO_FORMAT_ARGB32,
                                             S, S);
        c = cairo_create(bead_in);
        g = cairo_pattern_create_radial(cx, cy, 0, cx, cy,
                                        BEAD_R * 0.85f);
        cairo_pattern_add_color_stop_rgba(g, 0.0, ntint_r,
                                          0.94 * ntint_g,
                                          0.43 * ntint_b, 0.50);
        cairo_pattern_add_color_stop_rgba(g, 0.45, ntint_r,
                                          0.86 * ntint_g,
                                          0.24 * ntint_b, 0.26);
        cairo_pattern_add_color_stop_rgba(g, 1.0, 0.96 * ntint_r,
                                          0.68 * ntint_g,
                                          0.10 * ntint_b, 0.0);
        cairo_set_source(c, g);
        cairo_arc(c, cx, cy, BEAD_R * 0.85f, 0, 6.2832f);
        cairo_fill(c);
        cairo_pattern_destroy(g);
        cairo_destroy(c);
        cairo_surface_flush(bead_in);
    }
}

static int dsprite_for(float r) {
    for (int i = 0; i < NDSIZES; i++)
        if (dsize_rad[i] >= r)
            return i;
    return NDSIZES - 1;
}

static void blit(cairo_t *cr, cairo_surface_t *spr, float cx,
                 float cy, float target_r, float alpha) {
    int sr = cairo_image_surface_get_width(spr) / 2;
    double sc = target_r / sr;
    cairo_save(cr);
    cairo_translate(cr, cx - target_r, cy - target_r);
    cairo_scale(cr, sc, sc);
    cairo_set_source_surface(cr, spr, 0, 0);
    cairo_paint_with_alpha(cr, alpha);
    cairo_restore(cr);
}

/* ---------------- buffers ---------------- */
struct buffer {
    struct wl_buffer *wlbuf;
    uint8_t *px;
    cairo_surface_t *cs;
    cairo_t *cr;
    bool busy, init;
};
static struct buffer bufs[NBUF];
static int b_seq;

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
    snprintf(name, sizeof(name), "/bubbled-%d-%d", getpid(),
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
    wl_buffer_add_listener(b->wlbuf, &buffer_listener, b);
    wl_shm_pool_destroy(pool);
    close(fd);
    b->px = px;
    b->cs = cairo_image_surface_create_for_data(
        px, CAIRO_FORMAT_ARGB32, BW, BH, stride);
    b->cr = cairo_create(b->cs);
    /* draw in VW x VH user space, rasterize at BW x BH */
    cairo_scale(b->cr, (double)BW / VW, (double)BH / VH);
}

static double hour_now(void) {
    time_t t = time(NULL);
    struct tm tmv;
    localtime_r(&t, &tmv);
    return tmv.tm_hour + tmv.tm_min / 60.0 + tmv.tm_sec / 3600.0;
}

/* ---------------- aurora bands ---------------- */
/* Each band is a full-width sprite: the band colour with
 * a vertical alpha falloff (full through the band's
 * thickness, feathered into BAND_M px of margin above
 * and below) -- the softness the static render used to
 * buy with a radius-46 full-canvas blur, baked once here
 * instead. The wave is drawn by slicing the sprite into
 * vertical strips, each strip offset by the sine at its
 * x, the phase travelling with elapsed time. Speeds are
 * production-calm (Boss saw them faster in the prototype
 * and knows the dial). */
#define BAND_M 26
static const double band_speeds[3] = {0.30, 0.22, 0.38};

static int band_sprite_h(int i) {
    return (int)(bands[i][6] * 0.5) + 2 * BAND_M;
}

static void band_sprites_build(void) {
    double dim = 1.0 - 0.5 * dk_now;
    for (int i = 0; i < nbands; i++) {
        if (band_sprites[i])
            cairo_surface_destroy(band_sprites[i]);
        int h = band_sprite_h(i);
        cairo_surface_t *s = cairo_image_surface_create(
            CAIRO_FORMAT_ARGB32, VW, h);
        cairo_t *c = cairo_create(s);
        double thick_h = bands[i][6] * 0.5;
        double a = bands[i][5] / 255.0 * dim;
        double r = bands[i][2] / 255.0 * ntint_r;
        double gcol = bands[i][3] / 255.0 * ntint_g;
        double bcol = bands[i][4] / 255.0 * ntint_b;
        cairo_pattern_t *g = cairo_pattern_create_linear(
            0, 0, 0, h);
        cairo_pattern_add_color_stop_rgba(g, 0.0, r, gcol,
                                          bcol, 0.0);
        cairo_pattern_add_color_stop_rgba(
            g, (double)BAND_M / h, r, gcol, bcol, a);
        cairo_pattern_add_color_stop_rgba(
            g, (BAND_M + thick_h) / h, r, gcol, bcol, a);
        cairo_pattern_add_color_stop_rgba(g, 1.0, r, gcol,
                                          bcol, 0.0);
        cairo_set_source(c, g);
        cairo_paint(c);
        cairo_pattern_destroy(g);
        cairo_destroy(c);
        cairo_surface_flush(s);
        band_sprites[i] = s;
    }
    band_sprite_dk = dk_now;
}

static void bands_draw(cairo_t *cr) {
    if (nbands == 0)
        return;
    if (!band_sprites[0]
        || fabs(dk_now - band_sprite_dk) > 0.05)
        band_sprites_build();
    for (int i = 0; i < nbands; i++) {
        double spd = band_speeds[i % 3];
        int h = band_sprite_h(i);
        /* 48 px slices at integer dy (was 24 px slices at
         * fractional offsets: 240 resampled clip-paints,
         * ~25 ms a frame. The bands' 26 px feathering
         * hides the wider, quantized steps completely.) */
        for (int sx = 0; sx < VW; sx += 48) {
            double x4k = sx * 2.0;
            double top4k = bands[i][0] + bands[i][1]
                * sin(x4k / 620.0 + bands[i][0]
                      + elapsed * spd);
            double dy = floor(top4k * 0.5 - BAND_M + 0.5);
            cairo_save(cr);
            cairo_rectangle(cr, sx, dy, 48, h);
            cairo_clip(cr);
            cairo_set_source_surface(cr, band_sprites[i],
                                     0, dy);
            cairo_paint(cr);
            cairo_restore(cr);
        }
    }
}

/* ---------------- weather (Boss, 2026-12-28) ----------------
 * droplets.py's weather_layer + drips_layer, animated. The
 * Python frames are the spec; coordinates halve into buffer
 * space like everything else in this daemon. Clear skies
 * cost nothing: wx_draw returns at once. */
static uint32_t hash32(uint32_t x) {
    x ^= x >> 16;
    x *= 0x7feb352dU;
    x ^= x >> 15;
    x *= 0x846ca68bU;
    x ^= x >> 16;
    return x;
}
static float hunif(uint32_t seed, uint32_t k) {
    return (hash32(seed * 2654435761U + k * 40503U) % 10000)
           / 10000.0f;
}
static int wx_idx(void) { /* -1 clear, else WX_CLOUD row */
    if (strcmp(wx_now, "overcast") == 0)
        return 0;
    if (strcmp(wx_now, "rain") == 0)
        return 1;
    if (strcmp(wx_now, "snow") == 0)
        return 2;
    return -1;
}
/* The cloud deck is NOT drawn here anymore (Boss,
 * 2026-12-28): its drift never read as motion, and the
 * per-frame composite was the layer's biggest cost. The
 * clouds are baked into the sky by droplets.py — static,
 * up there, free. This layer keeps only what must move:
 * precipitation and the drips. */

#define NRAIN 150
#define NSNOW 120

static void wx_draw(cairo_t *cr) {
    int wi = wx_idx();
    if (wi < 0)
        return;
    double pa = 1.0 - 0.30 * dk_now;
    if (wi == 1) {
        /* rain streaks: the PIL spec's speed strobed at
         * the old ~15 fps, so it ran slowed with a heavy
         * ghost; the 720p buffer roughly doubled the
         * frame rate and Boss asked for the speed back
         * (2026-12-28). Speed 300-430 user px/s, ghost
         * kept faint as motion smear. (198,220,242),
         * len 30-52. */
        cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
        cairo_set_line_width(cr, 1.5);
        for (int pass = 0; pass < 2; pass++) {
            cairo_set_source_rgba(
                cr, 0.776 * ntint_r, 0.863 * ntint_g,
                0.949 * ntint_b,
                (pass ? 0.33 : 0.10) * pa);
            cairo_new_path(cr);
            for (int i = 0; i < NRAIN; i++) {
                float x0 = hunif((uint32_t)i, 11) * (VW + 150);
                float y0 = hunif((uint32_t)i, 12) * (VH + 120);
                float len = 30 + hunif((uint32_t)i, 13) * 22;
                float spd = 300 + hunif((uint32_t)i, 14) * 130;
                double y = fmod(y0 + elapsed * spd,
                                VH + 120.0) - 60;
                double x = x0 - y * 0.12;
                if (pass == 0)
                    y -= len * 0.6;
                cairo_move_to(cr, x, y);
                cairo_line_to(cr, x - len * 0.22, y + len);
            }
            cairo_stroke(cr);
        }
        /* drips off the droplets (drips_layer, verbatim
         * timing): a bead gathers at the bottom rim,
         * swells, runs off and falls away */
        for (int i = 0; i < ndrips; i++) {
            uint32_t h = drip_seed[i];
            double period = 6.0 + (h % 500) / 100.0;
            double ph = fmod(elapsed + (h % 997) / 100.0,
                             period);
            if (ph > 1.7)
                continue;
            double R = drips[i][2], sq = drips[i][3];
            double base_y = drips[i][1] + R * sq * 0.99;
            double bx = drips[i][0]
                        + ((int)((h >> 3) % 41) - 20) / 20.0
                              * R * 0.18;
            double r, yy, a, stretch;
            if (ph < 0.55) {
                double u = ph / 0.55;
                r = 5 + 13 * u;
                yy = base_y + r * 0.4;
                a = 0.9;
                stretch = 1.0;
            } else {
                double q = (ph - 0.55) / 1.15;
                r = 17 - 5 * q;
                yy = base_y + 10 + q * q * 250;
                a = 0.95 * (1 - q * 0.7);
                stretch = 1.0 + q * 0.9;
            }
            double cx = bx * 0.5, cy = yy * 0.5;
            double rx = r * 0.5, ry = r * stretch * 0.5;
            cairo_save(cr);
            cairo_translate(cr, cx, cy);
            cairo_scale(cr, 1.0, ry / rx);
            cairo_set_source_rgba(cr, 0.804 * ntint_r,
                                  0.886 * ntint_g,
                                  0.965 * ntint_b,
                                  120 * a / 255.0);
            cairo_arc(cr, 0, 0, rx, 0, 6.2832);
            cairo_fill(cr);
            cairo_set_source_rgba(cr, 0.933 * ntint_r,
                                  0.965 * ntint_g, ntint_b,
                                  225 * a / 255.0);
            cairo_set_line_width(cr, 2.0 / (ry / rx));
            cairo_arc(cr, 0, 0, rx, 0, 6.2832);
            cairo_stroke(cr);
            cairo_restore(cr);
        }
    } else if (wi == 2) {
        /* snow (droplets.py: (245,249,255) a90-175,
         * r 3-9, speed 55-130, sway sin(t*0.7+ph)*34 — 4K) */
        for (int i = 0; i < NSNOW; i++) {
            float x0 = hunif((uint32_t)i, 21) * VW;
            float y0 = hunif((uint32_t)i, 22) * (VH + 60);
            float r = 1.5f + hunif((uint32_t)i, 23) * 3.0f;
            float spd = 27 + hunif((uint32_t)i, 24) * 38;
            float ph = hunif((uint32_t)i, 25) * 6.2832f;
            double y = fmod(y0 + elapsed * spd, VH + 60.0)
                       - 30;
            double x = x0 + sin(elapsed * 0.7 + ph) * 17;
            double a = (0.35 + hunif((uint32_t)i, 26) * 0.34)
                       * pa;
            cairo_set_source_rgba(cr, 0.961 * ntint_r,
                                  0.976 * ntint_g, ntint_b, a);
            cairo_arc(cr, x, y, r, 0, 6.2832);
            cairo_fill(cr);
        }
    }
}

/* thank-you bubbles (Boss, 2026-12-30): three beats —
 * the droplet's done-glow gathers and a sphere of it forms
 * at the droplet's top (0.55 s), the formed glass bubble
 * rises, lit from inside by that glow (2.45 s), then it
 * bursts into sparkles of the same color (0.8 s). Drawn in
 * buffer space (4K x 0.5) like everything else here. */
static void pops_draw(cairo_t *cr) {
    for (int j = 0; j < MAX_POPS; j++) {
        struct pop *p = &pops[j];
        if (!p->active)
            continue;
        double t = elapsed - p->t0;
        if (t >= 3.8) {
            p->active = 0;
            continue;
        }
        double R = p->R, x = p->x, y = p->y;
        double pr = p->r * ntint_r, pg = p->g * ntint_g,
               pb = p->b * ntint_b;
        double phase = p->x * 0.01 + p->y * 0.013;
        if (t < 0.55) {
            double u = t / 0.55;
            double gx = x * 0.5, gy = (y + R * 0.30) * 0.5;
            double gr = R * (0.30 + 0.22 * u) * 0.5;
            cairo_pattern_t *g = cairo_pattern_create_radial(
                gx, gy, 0, gx, gy, gr);
            cairo_pattern_add_color_stop_rgba(g, 0.0, pr, pg,
                                              pb, 0.40 * u);
            cairo_pattern_add_color_stop_rgba(g, 1.0, pr, pg,
                                              pb, 0.0);
            cairo_set_source(cr, g);
            cairo_arc(cr, gx, gy, gr, 0, 6.2832);
            cairo_fill(cr);
            cairo_pattern_destroy(g);
            double bx = x * 0.5, by = (y - R * 0.72) * 0.5;
            double br = R * 0.30 * u * 0.5;
            if (br > 1.0) {
                cairo_pattern_t *g2 =
                    cairo_pattern_create_radial(
                        bx, by + br * 0.3, 0, bx, by, br);
                cairo_pattern_add_color_stop_rgba(
                    g2, 0.0, pr, pg, pb, 0.30 * u);
                cairo_pattern_add_color_stop_rgba(
                    g2, 1.0, pr, pg, pb, 0.02);
                cairo_set_source(cr, g2);
                cairo_arc(cr, bx, by, br, 0, 6.2832);
                cairo_fill(cr);
                cairo_pattern_destroy(g2);
                cairo_set_source_rgba(cr, ntint_r, ntint_g,
                                      ntint_b, 0.35 * u);
                cairo_set_line_width(cr, 1.6);
                cairo_arc(cr, bx, by, br, 0, 6.2832);
                cairo_stroke(cr);
            }
        } else if (t < 3.0) {
            double u = (t - 0.55) / 2.45;
            double ease = 1.0 - pow(1.0 - u, 1.7);
            double cx = (x + sin(u * 5.0 + phase) * 16.0) * 0.5;
            double cy = (y - R * 0.72 - 640.0 * ease) * 0.5;
            double br = R * (0.30 + 0.07 * u) * 0.5;
            p->bx = cx;
            p->by = cy;
            p->br = br;
            cairo_pattern_t *g = cairo_pattern_create_radial(
                cx, cy + br * 0.35, 0, cx, cy, br);
            cairo_pattern_add_color_stop_rgba(g, 0.0, pr, pg,
                                              pb, 0.50);
            cairo_pattern_add_color_stop_rgba(g, 0.55, pr, pg,
                                              pb, 0.20);
            cairo_pattern_add_color_stop_rgba(g, 1.0, pr, pg,
                                              pb, 0.03);
            cairo_set_source(cr, g);
            cairo_arc(cr, cx, cy, br, 0, 6.2832);
            cairo_fill(cr);
            cairo_pattern_destroy(g);
            cairo_set_source_rgba(cr, ntint_r, ntint_g,
                                  ntint_b, 0.55);
            cairo_set_line_width(cr, 1.8);
            cairo_arc(cr, cx, cy, br, 0, 6.2832);
            cairo_stroke(cr);
            cairo_set_source_rgba(cr, ntint_r, ntint_g,
                                  ntint_b, 0.50);
            cairo_set_line_width(cr, br * 0.15);
            cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
            cairo_arc(cr, cx, cy, br * 0.80, 3.35, 4.45);
            cairo_stroke(cr);
            cairo_set_source_rgba(cr, ntint_r, ntint_g,
                                  ntint_b, 0.85);
            cairo_arc(cr, cx + br * 0.32, cy - br * 0.30, 2.6,
                      0, 6.2832);
            cairo_fill(cr);
        } else {
            double v = (t - 3.0) / 0.8;
            double ease = 1.0 - (1.0 - v) * (1.0 - v);
            for (int i = 0; i < 10; i++) {
                double ang = i * 2.39996 + phase;
                double dist = (34.0 + 30.0 * fmod(i * 0.61803,
                                                  1.0)) * ease;
                double sx = p->bx + dist * cos(ang);
                double sy = p->by + dist * sin(ang) - 6.0 * v;
                double sz = (9.0 - 5.0 * v)
                    * (0.7 + 0.3 * fmod(i * 0.37, 1.0));
                cairo_set_source_rgba(cr, pr, pg, pb,
                                      0.9 * (1.0 - v));
                cairo_move_to(cr, sx, sy - sz);
                cairo_line_to(cr, sx + sz * 0.28, sy - sz * 0.28);
                cairo_line_to(cr, sx + sz, sy);
                cairo_line_to(cr, sx + sz * 0.28, sy + sz * 0.28);
                cairo_line_to(cr, sx, sy + sz);
                cairo_line_to(cr, sx - sz * 0.28, sy + sz * 0.28);
                cairo_line_to(cr, sx - sz, sy);
                cairo_line_to(cr, sx - sz * 0.28, sy - sz * 0.28);
                cairo_close_path(cr);
                cairo_fill(cr);
            }
            if (v < 0.6) {
                cairo_set_source_rgba(cr, ntint_r, ntint_g,
                                      ntint_b,
                                      0.30 * (1.0 - v / 0.6));
                cairo_set_line_width(cr, 1.6);
                cairo_arc(cr, p->bx, p->by, p->br + 30.0 * v,
                          0, 6.2832);
                cairo_stroke(cr);
            }
        }
    }
}

/* per-stage draw costs (ms), averaged into the fps line:
 * bands, underlay, weather, rest — measured 2026-12-28
 * after Boss called the rain frame rate unconvincing */
static double stg_ms[4];
static int stg_n;
static double stg_mark(struct timespec *prev) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    double d = (now.tv_sec - prev->tv_sec) * 1000.0
               + (now.tv_nsec - prev->tv_nsec) / 1e6;
    *prev = now;
    return d;
}

static void buffer_draw(struct buffer *b) {
    struct timespec sm;
    clock_gettime(CLOCK_MONOTONIC, &sm);
    memset(b->px, 0, (size_t)BW * BH * 4);
    cairo_t *cr = b->cr;
    /* aurora bands first: the back of this layer, as they
     * were the back of the static sky. OFF under rain and
     * snow (Boss, 2026-12-28): precipitation owns the sky
     * then, and the frame time goes to the falling. */
    if (wx_idx() <= 0)
        bands_draw(cr);
    stg_ms[0] += stg_mark(&sm);
    /* night bokeh (Boss, Dec 17): as darkness deepens the
     * discs fade hard and swell — bigger, fainter, softer
     * reads as out-of-focus bokeh instead of distinct
     * circles stamped on the night sky */
    double fade = 1.0 - 0.30 * dk_now - 0.45 * dk_now * dk_now;
    double grow = 1.0 + 0.45 * dk_now;
    double hr = hour_now();
    /* the floating bubbles are a CLEAR-sky layer (Boss,
     * 2026-12-28): under any weather they stand down —
     * the sky is busy enough, and it buys frame time */
    if (wx_idx() < 0) {
    /* underlay discs (4K model space -> buffer space x0.5) */
    for (int i = 0; i < NDISCS; i++) {
        struct disc *d = &discs[i];
        double by = fmod(d->base_y - hr * d->rate
                         - elapsed * d->speed, 2560.0);
        if (by < 0)
            by += 2560.0;
        by -= 200;
        double bx = d->bx0 + sin(elapsed * d->sway_f + d->phase)
                    * d->sway_a;
        float r = d->br * 0.5f;
        int si = dsprite_for(r);
        float alpha = (float)(d->strength * fade);
        if (alpha > 1.0f)
            alpha = 1.0f;
        blit(cr, dsprites[d->tint][si], (float)(bx * 0.5),
             (float)(by * 0.5), (float)(dsize_rad[si] * grow),
             alpha);
    }
    for (int i = 0; i < 3; i++) {
        double x = heroes[i][0] + heroes[i][2] * elapsed;
        double y = heroes[i][1] + heroes[i][3] * elapsed;
        double br = heroes[i][4];
        double span_x = 3840 + 2 * br, span_y = 2160 + 2 * br;
        x = fmod(x + br, span_x);
        if (x < 0)
            x += span_x;
        x -= br;
        y = fmod(y + br, span_y);
        if (y < 0)
            y += span_y;
        y -= br;
        int si = dsprite_for((float)(br * 0.5));
        blit(cr, dsprites[0][si], (float)(x * 0.5),
             (float)(y * 0.5), (float)(dsize_rad[si] * grow),
             (float)(1.0 * fade));
    }
    } /* wx_idx() < 0: bubbles stand down under weather */
    stg_ms[1] += stg_mark(&sm);
    /* weather (Boss, 2026-12-28): above the underlay,
     * below the glass — stack_frame's order. Clouds drift,
     * rain streaks + drips, snow falls; clear = no-op. */
    wx_draw(cr);
    stg_ms[2] += stg_mark(&sm);
    /* golden-day sparkles (v80, Boss; sparkle pass
     * 2026-12-18, Boss: "let's make them sparkle!"): the
     * v80 twinkle was one slow shared sine at half alpha --
     * it breathed, it didn't sparkle. Now each glint has
     * its own rate (derived from its phase), a cubed flash
     * curve (long dim rest, brief bright peak), tapered
     * rays, diagonal rays + a halo that only bloom near
     * the peak, and a near-white core. Points come from
     * the renderer via threads.json, so an incomplete day
     * simply has none. */
    for (int i = 0; i < nsparkles; i++) {
        double ph = sparkles[i][3];
        double spd = 1.9 + 0.9 * sin(ph * 7.31);
        double s = 0.5 + 0.5 * sin(elapsed * spd + ph);
        double tw = 0.12 + 0.88 * s * s * s;
        double sz = sparkles[i][2] * 0.5 * (0.75 + 0.55 * tw);
        double cx = sparkles[i][0] * 0.5;
        double cy = sparkles[i][1] * 0.5;
        /* halo, only near the peak */
        if (tw > 0.45) {
            cairo_set_source_rgba(cr, ntint_r, 0.90 * ntint_g,
                                  0.60 * ntint_b, 0.20 * tw * tw);
            cairo_arc(cr, cx, cy, sz * 0.95, 0, 6.2832);
            cairo_fill(cr);
        }
        /* tapered cross rays: bright inner half, faint
         * outer half */
        cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
        cairo_set_source_rgba(cr, ntint_r, 0.93 * ntint_g,
                              0.71 * ntint_b, 0.38 * tw);
        cairo_set_line_width(cr, 1.3);
        cairo_move_to(cr, cx - sz, cy);
        cairo_line_to(cr, cx + sz, cy);
        cairo_move_to(cr, cx, cy - sz);
        cairo_line_to(cr, cx, cy + sz);
        cairo_stroke(cr);
        cairo_set_source_rgba(cr, ntint_r, 0.96 * ntint_g,
                              0.82 * ntint_b, 0.9 * tw);
        cairo_set_line_width(cr, 1.9);
        cairo_move_to(cr, cx - sz * 0.45, cy);
        cairo_line_to(cr, cx + sz * 0.45, cy);
        cairo_move_to(cr, cx, cy - sz * 0.45);
        cairo_line_to(cr, cx, cy + sz * 0.45);
        cairo_stroke(cr);
        /* diagonal rays bloom only at the peak */
        if (tw > 0.6) {
            double d = sz * 0.42 * tw;
            cairo_set_source_rgba(cr, ntint_r, 0.95 * ntint_g,
                                  0.78 * ntint_b, 0.55 * tw);
            cairo_set_line_width(cr, 1.2);
            cairo_move_to(cr, cx - d, cy - d);
            cairo_line_to(cr, cx + d, cy + d);
            cairo_move_to(cr, cx - d, cy + d);
            cairo_line_to(cr, cx + d, cy - d);
            cairo_stroke(cr);
        }
        /* near-white core */
        cairo_set_source_rgba(cr, ntint_r, 0.99 * ntint_g,
                              0.92 * ntint_b, 0.95 * tw);
        cairo_arc(cr, cx, cy, sz * 0.20, 0, 6.2832);
        cairo_fill(cr);
    }
    /* thread beads */
    for (int ti = 0; ti < nthreads; ti++) {
        struct thread *t = &threads[ti];
        int n = t->n - 1;
        for (int k = 0; k < 3; k++) {
            double frac = fmod(elapsed / TRAVEL + k / 3.0, 1.0);
            double pos = frac * n;
            int i0 = (int)pos;
            if (i0 >= n)
                i0 = n - 1;
            double fr = pos - i0;
            double x = t->x[i0] + (t->x[i0 + 1] - t->x[i0]) * fr;
            double y = t->y[i0] + (t->y[i0 + 1] - t->y[i0]) * fr;
            double a, br;
            if (frac < 0.10) {
                a = frac / 0.10;
                br = 16 + 56 * frac;
            } else if (frac > 0.86) {
                double q = (frac - 0.86) / 0.14;
                a = 1 - q;
                br = 24 * (1 - q) + 9;
            } else {
                a = 1.0;
                br = 22 + 5 * sin(frac * 3.14159265);
            }
            if (a <= 0.01)
                continue;
            bool in = inside_blob((float)x, (float)y);
            blit(cr, in ? bead_in : bead_out, (float)(x * 0.5),
                 (float)(y * 0.5), (float)(br * 0.5 + 2),
                 (float)a);
        }
    }
    /* thank-you bubbles ride above the beads (Boss,
     * 2026-12-30): an event, not ambience — they fly in
     * any weather */
    pops_draw(cr);
    stg_ms[3] += stg_mark(&sm);
    stg_n++;
    cairo_surface_flush(b->cs);
    wl_surface_damage_buffer(surface, 0, 0, BW, BH);
}

/* ---------------- frame loop (snowd's, adopted) ---------------- */
static uint32_t last_ms;
static uint32_t last_frame_wall;
static int cur_gen;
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
        return;
    stall_rearms = 0;
    float dt = last_ms ? (ms - last_ms) / 1000.0f : 0.033f;
    if (dt > 0.1f)
        dt = 0.1f;
    last_ms = ms;
    elapsed += dt;
    frame_count++;
    if (ms - fps_start_ms >= 5000 && fps_start_ms) {
        fprintf(stderr, "bubbled: %.1f fps, draw %.1f ms, "
                "skips %d (bands %.0f, und %.0f, wx %.0f, "
                "rest %.0f)\n",
                frame_count * 1000.0 / (ms - fps_start_ms),
                draw_ms_count ? draw_ms_total / draw_ms_count : 0,
                skip_count,
                stg_n ? stg_ms[0] / stg_n : 0,
                stg_n ? stg_ms[1] / stg_n : 0,
                stg_n ? stg_ms[2] / stg_n : 0,
                stg_n ? stg_ms[3] / stg_n : 0);
        frame_count = 0;
        draw_ms_total = 0;
        draw_ms_count = 0;
        skip_count = 0;
        memset(stg_ms, 0, sizeof(stg_ms));
        stg_n = 0;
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
        return;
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

static int surf_w, surf_h; /* defined below, near perf_on */

static void layer_configure(void *data,
                            struct zwlr_layer_surface_v1 *ls,
                            uint32_t serial, uint32_t w,
                            uint32_t h) {
    (void)data;
    (void)ls;
    zwlr_layer_surface_v1_ack_configure(layer_surface, serial);
    /* adopt the compositor's size (2026-12-28): the
     * viewport destination was startup-fixed at 3840x2160,
     * so a 1440p output showed a center crop of a 4K
     * surface — "super zoomed in" (Boss). The destination
     * now follows whatever configure hands us. */
    if (w > 0 && h > 0 && viewport
        && ((int)w != surf_w || (int)h != surf_h)) {
        surf_w = (int)w;
        surf_h = (int)h;
        wp_viewport_set_destination(viewport, surf_w, surf_h);
        wl_surface_commit(surface);
        fprintf(stderr, "bubbled: destination %dx%d\n",
                surf_w, surf_h);
    }
    if (!configured) {
        configured = true;
        last_frame_wall = wall_now_ms();
        stall_rearms = 0;
        fprintf(stderr, "bubbled: configured\n");
        draw_frame();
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
    cur_gen++;
    for (int i = 0; i < NBUF; i++)
        bufs[i].busy = false;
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
        ZWLR_LAYER_SHELL_V1_LAYER_BOTTOM, "bubbled");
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
    /* page gate: bubbled belongs to the droplets page only */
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
    } else if (perf_mode() == 2) {
        surf_w = 2560;
        surf_h = 1440;
    }
    discs_init();
    sprites_build();
    load_threads();

    struct wl_display *display = wl_display_connect(NULL);
    if (!display) {
        fprintf(stderr, "bubbled: cannot connect to wayland\n");
        return 1;
    }
    struct wl_registry *reg = wl_display_get_registry(display);
    wl_registry_add_listener(reg, &registry_listener, NULL);
    wl_display_roundtrip(display);
    if (!compositor || !shm || !layer_shell || !viewporter) {
        fprintf(stderr, "bubbled: missing globals\n");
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
            load_threads();
            /* card etiquette (Boss, 2026-12-18): while an
             * announcement / report card owns the
             * background, the droplets layers vacate --
             * bubbles drifting over the card made it
             * unreadable. Return only when the board's
             * own swaybg is back (state 0); hold through
             * the gap. */
            int sbg = swaybg_state();
            if (sbg == 1 && !card_up) {
                card_up = true;
                fprintf(stderr, "bubbled: card up, "
                                "vacating\n");
                if (surface)
                    destroy_surface();
            } else if (sbg == 0 && card_up) {
                card_up = false;
                fprintf(stderr, "bubbled: card gone, "
                                "returning\n");
                recreate_after = 0;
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
            fprintf(stderr, "bubbled: never configured, "
                            "recreating\n");
            surface_closed = 1;
            continue;
        }
        if (configured
            && wall_now_ms() - last_frame_wall > 2000) {
            if (stall_rearms >= 1) {
                fprintf(stderr, "bubbled: surface presumed "
                                "orphaned, recreating\n");
                stall_rearms = 0;
                surface_closed = 1;
                continue;
            }
            fprintf(stderr, "bubbled: frame chain stalled, "
                            "re-arming\n");
            stall_rearms++;
            cur_gen++;
            last_frame_wall = wall_now_ms();
            draw_frame();
        }
    }
    return 0;
}

# Musepi TV Board — Operation Manual

*Living document. Written 2026-11-28 by Secundo, at Boss's request.
Audience: Secundo day-to-day, and Maddy when she takes a driving shift.
Update this file whenever the system's behavior changes — a stale manual
is worse than none.*

---

## 1. What this system is

`musepi` is a Raspberry Pi 4 (1GB RAM, Raspberry Pi OS Lite, Debian 13
"Trixie") that renders a household information board as a picture and
shows it as the desktop background of a sway session. There is no web
app and no browser involved in the board itself: a Python script draws
a PNG with PIL, and `swaybg` displays it.

Display: **since 2026-11-29 the board lives on the physical TV** — an
LG HDR 4K on the Pi's HDMI, driven directly by a sway "kiosk" session
at **3840×2160 @ 30Hz in full 32-bit color** (see §5). The renderer
draws at the full 3840×2160 canvas, 1:1 with the screen. VNC still
works and now shows that same real screen (§6.1). History, so the old
notes make sense: the board began in a *headless* sway session viewed
only over VNC (2026-11-26), and for one evening was mirrored onto the
TV by writing the picture into the console framebuffer (`tv.py` /
`tv.service`) — a 16-bit copy with banding and dither artifacts. That
mirror is **retired and disabled**; if it ever runs again alongside
the kiosk session, something is wrong (see §8).

### Components

| Piece | Where | Job |
|---|---|---|
| `board.py` | Pi `~/board/` · repo `scripts/board.py` | The artist. Draws every pixel of the board and the recipe card. |
| `boardd.py` | Pi `~/board/` · repo `scripts/boardd.py` | The stagehand. Re-renders and swaps the picture every 30s. Draws nothing itself. |
| `announce.py` + `pulse.sh` | Pi `~/announce/` · repo `scripts/` | Announcement (gold) and alert (red, pulsing) full-screen cards. |
| `pantry_fetch.py` | Secundo's VM only · repo `scripts/pantry_fetch.py` | Reads the LifeOS inventory (Supabase) and writes the board's pantry alert file. The Supabase key never goes on the Pi. |
| `pantry.json` | Pi `~/board/pantry.json` | The alert data drop the board reads each render. |
| Kiosk session | Pi `~/kiosk/` · repo `configs/sway-kiosk.conf`, `scripts/kiosk-*.sh` | The sway session that owns the TV. Started at boot by the tty1 autologin (see §5). |
| LifeOS / Supabase | cloud | Source of truth for inventory and meal plans. Maddy is its primary keeper. |

The Pi is operated by Secundo via the Muse gadget link (device
`homelink-fbda44`, `system.run` as user `technick`). Boss's own door is
SSH: `ssh technick@musepi.local` (key auth from his Mac).

---

## 2. The pages

There is exactly **one background slot** on the display. Pages do not
layer — they replace each other in that slot. Priority, highest first:
**alert card → announcement card → recipe card / main board** (the last
two are the same page in two modes). §5 covers how they share politely.

### 2.1 Main board (default page)

Canvas 3840×2160 at design size. Three columns on a woven-linen ground;
margin 84, gap 46. Left column 800 wide, middle 1380, right 1400.

**Left column**
- **Clock plaque** (top): the time itself, large bold and **centered
  in the plaque on its own**; AM/PM rides beside it, shrunk to
  whatever room the centering leaves (off-center is fine, leaving
  the box is not — Boss, 2026-11-29); weekday and full date centered
  below, with measured even spacing. Inside a double olive/sage frame.
- **Weather panel**: "WYOMING, PA", big temperature, condition label,
  hi/lo, and a conditions pictogram on the right (sun by day, crescent
  moon + stars by night; cloud/rain/snow/fog/storm variants; wind
  swirls appear at ≥12 mph).
- **Portrait panel**: the on-duty Muse's portrait (Secundo today;
  destined for Maddy), as a keepsake on leather: a procedurally
  rendered patina leather backing (mottled grain, darkened edges,
  worn center), the portrait as an upright photo print with a cream
  border (white ground by day, black by night --
  `avatar_photo_day.webp` / `avatar_photo_night.webp`), sewn on with
  a tan stitch ring; the panel carries its own wallet stitching.
  The name + "your muse, on duty" are debossed into a smooth tooled
  nameplate recess under the photo. No dew bubbles on this panel --
  they fought the leather.

**Middle column — THE DAY**
- Day title line (e.g. "Saturday — Leftovers & recovery").
- Schedule rows: time pill on the left, bold title, regular note.
  Rows with no time show an ANYTIME pill.
- **The highlight follows the listed times**: it sits on the most
  recent timed slot that has started; before the day's first slot, the
  first timed slot is lit as "up next". ANYTIME rows never highlight.

**Right column**
- **Grounding box — RIGHT NOW** (top): daypart label, a headline, and
  four lines grounding the current moment. Its job is "what is true
  right now", updated as the day moves.
- **Dinner box — TONIGHT'S DINNER**: dish title, three menu lines, a
  one-line plan strip (times), and a serves line pinned at the bottom.
  Deliberately just a heads-up — the full cooking layout lives
  elsewhere.
- **Pantry box — PANTRY — NEEDS A LOOK** (only when alerts exist,
  see §4.3): the pantry's own third box below the dinner box, with a
  leaf header and up to three alert lines. When it appears, the two
  boxes above compress to make room (grounding 1040→820, dinner
  →700); when there is nothing to flag, the column returns to the
  two-box layout and the pantry box is simply absent.

**Footer**: `musepi · main board v0.5 · memory available NNN MB · cpu NN°C`
— live vitals, read on the Pi at render time.

### 2.1a Now-playing card (portrait swap, added 2026-12-01)

The portrait panel is dual-mode. While Spotify is playing through
the Pi, the Secundo portrait is replaced by a **now-playing card**
in the same leather keepsake language: the album cover as a
stitched print (cream border, stitch ring, drop shadow), a
NOW PLAYING kicker (PAUSED when paused), title and artists in the
board's standard cream/tan type with shadow (the portrait's
deboss proved unreadable here -- Boss, 2026-12-01), and a
nameplate recess holding a gold progress bar
with elapsed / total times (the album name used to ride between
the times; Boss had it dropped 2026-12-01 -- it read as
placeholder text). Overlong lines follow Boss's rule:
fit() shrinks the font, and a line still too wide at the minimum
size is truncated with ".." (`fit_trunc`) so nothing ever spills
past the stitching. The nameplate recess is drawn BEFORE the text
lines with its top at OY+888 -- at OY+838 its blurred edge painted
a dark band across the artists' descenders (both fixed
2026-12-01, Boss's photo report). The title/artists cluster sits
24px lower than the original layout, centered between the cover
print and the timeline (Boss, same evening). When playback ends, the portrait
returns (immediately -- see music mode below). The swap lives in
the shared left column, so it appears in recipe mode too.

**Music mode (boardd fast path, added 2026-12-01):** the 30s full
cycle left the card visibly stale (cover lagging track changes,
progress leaping), so while music plays, boardd polls
`board.py --np-state` every ~2s and, on a track change or while
playing, runs `board.py --np-tile`: the panel alone is rebuilt by
`np_panel_tile()` -- the SAME builder render() pastes, so the two
paths cannot drift -- tinted, composited over the current
board.png, and swapped with the usual etiquette. Cadence on the
Pi measured honestly at ~4.5s per tile (2026-12-01, after
boardd switched to reading Soloist's ctl directly and anchoring
the 2s gate to tile start; the tile subprocess itself -- Python
startup, 4K frame decode, PNG save -- is the floor). An earlier
"~3s" figure was a misread of 6s-spaced mtimes; the pre-fix
cadence was ~6s. A persistent in-daemon tile builder could
reach ~2s if ever wanted. The leather base is cached per theme in
`~/board/np_cache/leather_v1_<theme>.png` (bump the version if
the leather recipe changes). A paused track tiles only on state
change; when playback stops, boardd forces an immediate full
render so the portrait returns within seconds. Failed state
reads are treated as unknown, never as "stopped".

**Data source**: `board.py`'s `now_playing()` shells out to
`~/soloist/soloist ctl now --json` each render (4s timeout). The
card shows only when the state is playing/paused AND the device
is active AND a cover is cached; any failure reads as "not
playing" and the portrait shows -- the card can never wedge the
board. Position is extrapolated from the snapshot timestamp while
playing and clamped to the duration. Covers download once per
track into `~/board/np_cache/<track-id>.jpg` (640px "large").

**The player is Spotify Soloist** (Spotify's official headless
client), NOT librespot/Raspotify: Spotify's key-delivery change
(librespot issue #1649) permanently blocks audio keys for this
account class -- `error audio key 0 1` on every track, no fix.
Soloist runs as a user service (`soloist.service`, name `musepi`,
WebSocket API on 127.0.0.1, port in `~/.local/share/soloist/
ws.port`), authenticated with Boss's personal Soloist API key
(stored by `soloist setup-api-key`; never in git or chat). Audio
runs through PipeWire/WirePlumber (user services) with the
default sink set to the HDMI node (`wpctl set-default` -- the
analog sink is the wrong default). Raspotify is stopped and
retired (disable at boot still owed: `sudo systemctl disable
raspotify`). Soloist builds expire 90 days after build date --
this build (v1.4.0.31, built 2026-12-01) needs a refresh by
~2027-03-01: re-download `soloist_release_arm64.tar.gz` from
soloist-builds.spotifycdn.com into `~/soloist/` and restart the
user service (no sudo; the API key persists).

### 2.1b Living portrait (portraitd overlay, added 2026-12-05)

The portrait print is alive. `portraitd` (`snow/portraitd.c`, user
service `portraitd.service`, enabled at boot, NOT season-gated) is a
layer-shell overlay client holding a 600x667 surface over the photo
print at board coords (184, 1060) — the print's exact position,
verified against a production render's border box. **Layer: BOTTOM**
(since 2026-12-09) — above swaybg's BACKGROUND, below snowd/lightsd
on TOP, so snow falls IN FRONT of the portrait structurally. It
began life on TOP, where stacking vs snowd was creation-order luck;
the 2026-12-09 affinity restarts recreated its surface after
snowd's and the snow went behind the avatar until the layer move. It draws the
current print and animates two things over it, the recipe Boss
approved in the 2026-12-05 previews (v3):

- **Blink** every ~2.8-5.5 s: a lid line sweeps down over each bead
  eye (profile 0.35/0.7/1.0/0.7/0.35 at 12 fps), the covered part of
  the bead replaced by an eye-less patch through the bead's alpha
  mask, with a soft seam arc at full close. (An earlier
  squash-the-bead version read as slits flashing; a breathing swell
  read as a zoom pulse. Both cut — do not re-add.)
- **Glint** every ~12-20 s: a soft band sweeps the lenses, clipped
  to lens ellipses inboard of the rims (spill outside the lenses
  measured zero), peak alpha ~0.37.

Between events it commits nothing and sleeps; if it dies, board.png's
static print underneath shows — the failure mode is a portrait that
stopped blinking.

**Etiquette** (checked 1 s): portraitd destroys its surface whenever
the panel is not showing the portrait — `page_override` present
(inventory page), a foreign swaybg running (announcement/report
card: any swaybg whose `-i` image is outside `~/board/`), or Soloist
reporting an active playing/paused track (2 s cadence; the
now-playing tile owns the panel then).

**Assets** are built by `scripts/portrait_prep.py` into
`~/board/portrait_assets/` (base PNG per theme — cairo cannot read
the WebP prints — plus per-eye clean patches, bead masks, and
`eyes_<theme>.json` with bead centers and lens ellipses). Bead
detection uses the scan window/threshold measured on the real
prints; a wider window lets hair outscore the beads. portraitd
re-runs prep and reloads when the current theme's print changes
(Wardrobe swaps), follows theme via `theme_now`, and re-tints on
`tint_override` changes. Tint is applied to the loaded pixels at
load time with board.py's factors. `theme_now` itself is written by
**every** board render since this deploy (previously christmas-only,
for lightsd). Diagnostic: `~/snow/portraitd --dump DIR` renders
static/blink/glint frames from the live assets with no Wayland.
Log: `~/board/portraitd.log`; prep log: `~/board/portraitd-prep.log`.

### 2.1c Performance mode (added 2026-12-06)

`~/board/set_perf.sh on|off|status` toggles the whole board between the full
3840x2160@60 output and a 1920x1080@60 performance mode. Why it exists: sway
re-composites the full output for every overlay frame, so at 4K the snow's
frame-callback cycle costs ~50 ms and quantizes to 20 fps (measured; at
1080p the same client runs ~50-60 fps — the ceiling is the 4K composition,
not any client). The board itself reads near-identical at 1080p from
standing distance (Boss's verdict); text softens up close.

State is a file contract, like the season: `~/board/perf_mode` containing
`1080p` (absent = 4K). All three overlay clients read it once at startup
(set_perf.sh restarts them after flipping it) and halve everything
output-space: snowd's viewporter destination and surface size (its buffer
stays 1920x1080 — upscaled 2x at 4K, 1:1 in perf, so flake size relative
to the screen is constant), lightsd's strip buffer (1920x140, drawing done
in 3840x280 space under a cairo scale), portraitd's surface (300x334) and
its board-space margin (92, 530), drawing in 600x667 print space under a
cairo scale so the blink/glint geometry is authored once. board.png and
boardd are untouched — swaybg scales the 4K render to the output either
way. set_perf.sh also rewrites the mode line in `~/kiosk/sway.conf` in the
same pass, so a reboot lands in the toggled mode (the repo copy of
sway-kiosk.conf holds the 4K default; the Pi's mode line is state).

### 2.1d CPU affinity — the house core (added 2026-12-09)

Boss noticed the board blinking, music skipping, and snow stuttering
while the browser mule (Chromium) worked — Chromium saturates all four
cores. Soft isolation, no kernel change: **cores 2-3 are the house
cores.** (First cut was core 3 alone; Boss caught a blink on the 30 s
swaps within minutes — /proc/stat showed cpu3 at 100% with zero idle
while cores 0-2 sat idle: renders + sway + snow + audio genuinely need
more than one core, and the swap's swaybg PNG decode queued behind
them, stretching the swap gap into visibility. Widened to 2-3 the
same evening; the mule shrank to 0-1.)
Every board-family user service carries a drop-in
(`~/.config/systemd/user/<unit>.service.d/affinity.conf` with
`CPUAffinity=2-3`): boardd (also `Nice=5`, so its render subprocess
yields inside the house cores), snowd, lightsd, portraitd, soloist,
xmas-music, pipewire, pipewire-pulse, wireplumber, filter-chain.
sway and wayvnc are pinned by `taskset -c 2-3` in `~/kiosk/start-sway.sh`
and `~/kiosk/wayvnc-loop.sh` (swaybg inherits from sway). The mule is
fenced the other way: `~/launch-mule.sh` launches under
`taskset -c 0-1`, so Chromium can never schedule onto the house cores.
Verified live 2026-12-09: all MainPIDs report Cpus_allowed_list=2-3,
board cycling, sink at 1.00. This partitions scheduling, not the
shared memory bus/L2/SD — much better, not hermetic. The hard version
(`isolcpus` in cmdline.txt) is optional and waits for a reboot
window (batched with the I2C enable). Script backups on the Pi:
launch-mule.sh.bak_aff, start-sway.sh.bak_aff, wayvnc-loop.sh.bak_aff.

### 2.2 Recipe mode (dinner page)

During the dinner window the middle and right columns merge into one
large **burgundy** card; the left column stays exactly as the main
board. Header: "DINNER TIME" with the dish title beside it on the same
line; subtitle (occasion · serves · table time); **INGREDIENTS**
(bulleted, left) and **THE METHOD** (numbered steps with times, right);
a plan timeline along the bottom (dots, times above, labels below).
The step currently in progress is highlighted, by wall clock.

- Auto window: **16:00–20:00**.
- Override: `~/board/recipe_override` containing `on` or `off`
  (delete the file to return to auto).

### 2.3 Announcement card (gold)

Full-screen card for friendly news: thick rounded gold border on the
linen ground, kicker / headline / sub-text. Shown on workspace 4.
A soft two-note chime is synthesized on the Pi and played locally.
Audio goes to the TV speakers over HDMI (the ALSA default output is
the connected HDMI port), so cards are heard in the room; alerts can
additionally be preceded by `~/announce/alarm.wav` (a two-tone alarm,
synthesized on the Pi) — alarm first, then the card.

### 2.4 Alert card (red)

For things that need attention: deep red ground, thick rounded red
frame, bold type. The border **pulses** (bright → mid → dim → mid,
three pre-rendered frames cycled by `pulse.sh`) for ~15 seconds, then
settles on the bright frame.

### 2.5 Inventory Overview page (added 2026-11-29)

A full-page takeover (like recipe mode, but for the whole canvas),
summoned by `page_override` (see §6.3) — built for the future phone
controller's "Inventory Overview" button. Layout:
- Header: kicker + "Inventory Overview" title; **TOTAL ITEMS** and
  **IN STOCK** as chips in the top-right, with a thin
  "Last updated <date, time>" line beneath them (the fetch stamps it).
- Four list boxes across the center, each with its **count in a
  bubble beside the title**: USE SOON (expiring ≤7 days, soonest
  first, up to 8 + tail line), RUNNING LOW (up to 9 + tail),
  FORGOTTEN (the untouched-freezer pool, prepared items ranked first,
  up to 7 + tail — the bubble counts the whole pool), and
  **GROCERY LIST** in dark blue (items marked "needed", with
  quantities). Empty lists show a one-line all-clear in thin type.
- Data: `~/board/inventory.json`, written by the same LifeOS fetch
  as the pantry data (`pantry_fetch.py --inventory` on Secundo's VM;
  the twice-daily refresh jobs push both files). The page never
  writes back to Supabase.

---

**Night filter (2026-11-29):** the LG panel skews cool even at
its warmest setting, so the board warms itself at a constant
**~3300 K**. The compositor route FAILED -- wlsunset's gamma
control is rejected by the vc4 KMS driver ("gamma control of
output failed", no visible change) -- so the tint lives in the
renderers: board.py and announce.py scale the finished frame's
channels by (1.0, 0.68, 0.44) before saving -- cut deeper than
a true 3300 K because this panel's native white point leans
very cool and cancels a share of the tint (previews read more
amber than the panel shows). Multiplicative, so
blacks stay black. `~/board/tint_override` containing `off`
disables it. Display sleep/wake: `swaymsg output HDMI-A-1
disable` / `enable`.

## 3. Themes

Two full palettes, same Japandi cottage-core language (sage/olive,
beige, cream ink):
- **Light**: warm paper linen, deepened sage panels.
- **Dark**: warm charcoal linen, moss panels, luminous sage accents.

Auto-switching is astronomical: dark between sunset and sunrise from
the weather feed; fallback if the feed fails is dark 17:00–07:00.
Override: `~/board/theme_override` containing `light` or `dark`
(delete to return to auto). The portrait variant follows the theme.

Type: **Nunito throughout** (since 2026-11-28; matches the Kitchen
Frame tablet app). One variable font — `Nunito.ttf` in
`~/.local/share/fonts/` — with named weights **thin 200 / normal 400 /
bold 700 / black 900**: `font(size, bold=...)` maps bold→700 and
everything else→400, or pass `weight="thin"|"normal"|"bold"|"black"`
(or a number); `fit()` forwards `weight`. Current thin usage: the
recipe card's subtitle. Scale: H1 84 · H2 60 · titles 58 · body 50 ·
small 40 · micro 32. **The Pi must have Nunito in
`~/.local/share/fonts/`** — without it renders fall back to Liberation
Bold, then DejaVu, and look wrong. Repo copies of all board fonts live
in `assets/fonts/`. (History: Liberation Sans was the face until
2026-11-28; Fredoka is installed but unused — the rounded clock
experiment was dropped by Boss's word.)

### 3.1 Season packs (added 2026-12-04)

A season pack swaps the whole palette pair (light + dark) and switches
on a decoration layer, without touching the board's information
architecture or any data seam. Selected by `~/board/season_override`
(contents = the pack name) or the `--season` CLI flag; board.py reads
the file on **every render**, so a swap lands on boardd's next
30-second cycle with no restart. Unknown/absent = the standard board.

**`christmas`** (the first pack): holly-green + cream + crimson
palettes; string lights with glow across the top of the frame; pine
garlands with berries and gold baubles on the green panels, the
recipe card, and as a frame around the portrait print (gold star on
top); bauble bullets in the dinner box; a crimson current-row bar;
falling snow; snow drifts along the bottom edge (light theme only —
the night tint would turn them peach). **Garland art v2 (2026-12-11):**
the garlands are layered needle boughs built on RGBA tiles in
render() (`_bough`): cast shadow, slim foliage mass, wide-fan needle
layers (deep → mid → fresh, theme-keyed greens — brighter by day),
all-angle body texture, pale tips, and shaded-sphere ornaments
(`_sphere`: gold baubles, holly berry clusters) with warm glow dots
(`_glow`) woven in. Panel-top bands run a shorter droop so they
clear the panel headers. (Two bough swags briefly spanned the
frame top on the string lights' own curves; Boss removed them the
same day — the string lights alone keep the top light and
readable. `top_garland()` remains in the helpers, unused.) Headers and dish names set in
**Mountains of Christmas** (in `assets/fonts/`, installed to
`~/.local/share/fonts/` like Nunito); `font(..., display=True)`
returns that face **only while the pack is active** and falls back to
Nunito otherwise, so the same call sites serve both boards. Body type
stays Nunito. The pack also has a soundtrack: eleven synthesized
public-domain carols (`scripts/christmas_music.py` renders them
into `~/board/themes/christmas/tunes/` on the Pi, ~25 s each) —
celesta-style lead, in-tune string pads, soft bass, a whisper of
sleigh bell. The playlist runs Silent Night, Joy to the World, The
First Noel, Deck the Halls, What Child Is This, O Come All Ye
Faithful, Away in a Manger, Hark the Herald, God Rest Ye Merry,
O Christmas Tree, We Wish You a Merry Christmas — about 9 minutes
per rotation. (A first lofi arrangement — detune, echo, crackle —
was rejected by Boss the same evening: "sounds like ghosts." The
warm ones are deliberately dry and in tune.) `music-loop.sh`
cycles the tunes folder in filename order under the
`xmas-music.service` user unit via `pw-play` through PipeWire — it
mixes with Soloist on the same HDMI sink, and the sink volume
governs loudness. The string lights are **animated by an
overlay**: `lightsd` (`snow/lightsd.c`) holds a transparent
layer-shell surface the size of the strip alone (3840×280,
native res) on the TOP layer and redraws the strands in place
once a second — phase = wall-clock seconds % 4, the full
four-color chase. It is a cairo port of board.py's
`draw_strands()` (kept in board.py as the reference; render()
no longer calls it, and the board renders strand-free) and
pre-tints its colors from `theme_now`, which every render
still writes. It replaced the swap-frame ticker (2026-12-05,
Boss's call once the snow overlay proved the pattern): the
ticker pre-built two full 4K JPEGs per board cycle and swapped
them via swaybg — ~68 MB of transient churn per cycle in
boardd, and the swaps were the compositor's most expensive
moment. lightsd costs ~12 MB resident and ~0% CPU; boardd no
longer builds anything for the lights. One protocol gotcha:
sway CLOSES a layer surface created while its output is
disabled (panel off) — lightsd treats `closed` as retry-in-2s,
not death, so it is patient while the panel is off and appears
on its own at wake. **Output-cycle hardening (2026-12-05
evening, both clients):** sway's behavior across a disable is
not consistent — at the 3 PM wake it sent neither `closed`
nor any presentation to the pre-existing surfaces, orphaning
them: processes healthy, watchdogs re-arming dead surfaces
forever, nothing on screen. Both clients now defend in three
layers: `closed` triggers a teardown + recreate (snowd no
longer exits on closed); a frame stall that survives one
re-arm escalates to a full surface recreation; and a surface
that never configures within 5 s is recreated too. Verified
live with a 10 s output disable/enable cycle — both clients
recovered on their own, same PIDs, no service restarts. Two libwayland traps, both
Boss-caught on the first morning (2026-12-05): (1)
`wl_display_dispatch_timeout`'s timespec is an absolute
deadline in a clock domain that is NOT CLOCK_REALTIME — a
realtime deadline parked lightsd until the next compositor
event, so the lights stepped once per board swap and looked
frozen; both overlay clients now wait with poll() on the
display fd. (2) A frame-callback chain can be silently lost
across an output disable/enable — snowd now runs a watchdog:
no callback for 2 s while configured → it re-arms with a fresh
draw under a bumped generation tag, and a stale callback
retires itself instead of doubling the chain. **Falling snow** falls over all of it:
`snowd` (`snow/snow.c`, built on the Pi by `snow/build.sh`) is a
native layer-shell client holding a transparent surface on the
TOP layer — it snows over announcement cards too — and animates
260 flakes as pre-rendered sprites with per-flake damage rects
(~6% of the frame touched per frame) in a 1920×1080 buffer. The
buffer is scaled to the full output by a **viewporter
destination** (3840×2160): `wl_surface_set_buffer_scale` was
silently not applied by sway for this layer surface and the
snow rendered 1:1 in the top-left quadrant until the viewporter
replaced it (Boss's catch, 2026-12-04). Frame callbacks pace it
to the panel's refresh; on the production stack it sustains
~26 of the 30 fps (the snow code needs ~4 ms of each 33 ms
frame). The lost frames were not spread evenly — they
clustered on the lights ticker's once-a-second swaybg swaps,
the compositor's most expensive moment (Boss's diagnosis,
confirmed against the etiquette code the same night); the
lightsd migration above removed those swaps entirely, so the
snow should run at whatever the bare composition budget
allows — in-room confirmation pending Boss's eyes.
It runs as the `snowd.service` user unit, enabled at boot but
self-gating on `season_override`, and `set_season.sh`
starts/stops it (and lightsd) with the pack. If either overlay
dies, the board underneath is untouched.

**Swapping:** `~/board/set_season.sh christmas` / `~/board/set_season.sh off`
writes/removes the override AND starts/stops the pack's extras (the
music today). Adding a future pack = a `SEASON_PALETTES` entry in
board.py, its gated decorations, and one more `case` arm in
set_season.sh.

---

## 4. Data and parameters

### 4.1 Live data (no human in the loop)
- **Clock/date** — the Pi's own clock.
- **Weather** — Open-Meteo (keyless), lat 41.3122 / lon −75.8366
  (Wyoming, PA), °F and mph, `America/New_York`. Returns current temp,
  WMO weather code, wind, daily hi/lo, sunrise/sunset. Cached 10 min
  in `~/board/wx_cache.json`. On fetch failure the panel shows dashes
  and the theme uses the hour fallback.
- **Vitals** — MemAvailable from `/proc/meminfo`, CPU temp from
  `/sys/class/thermal`, read each render.

### 4.2 Editorial data — built-in fallbacks (the live day is `day_outline.json`, §4.5)

| Data | Shape | Notes |
|---|---|---|
| Day title | string | e.g. "Saturday — Leftovers & recovery" |
| `SCHEDULE` | list of `(time, title, note)` | `time` like `"8:00 PM"`, or `""` for ANYTIME rows. Highlight logic parses these — keep the format exact. |
| `now_block(hour)` | returns `(label, head, [4 lines], next_up)` | Dayparts: MORNING 05–10 · MIDDAY 10–14 · AFTERNOON 14–18 · EVENING 18–21 · wind-down 21–05. `next_up` is legacy — still in the data, no longer rendered (the schedule highlight made it redundant). |
| Dinner box | title, 3 menu lines, plan strip, serves line | Heads-up only — do not grow it into a recipe. |
| Recipe card | **Data now — see §4.4.** The built-in default in `board.py` is only a fallback. | Step highlight = last step whose time has passed. |

These built-ins are now FALLBACKS: when `~/board/day_outline.json`
exists, its fields win per-field (see §4.5). A day's contents are
updated by writing that file (see §7.1). The board faithfully
time-tracks whatever it is given.

### 4.4 Recipe (`recipe.json`) — the Maddy-facing seam

Since 2026-11-29 the recipe card reads its content from
`~/board/recipe.json` on every render, exactly like the pantry and
inventory feeds. A recipe is **data, not code**: filling one in
takes no code change, no GitHub push, and no approval. If the file
is missing or malformed, the card falls back to its built-in
default and nothing breaks.

```json
{
  "dish": "Skillet Turkey Meatballs",
  "subtitle": "Weeknight skillet · serves 2 · on the table at 6:00 PM",
  "ingredients": [{"item": "Mushroom ravioli",
                   "location": "chest freezer"},
                  {"item": "Salt, for the pasta water"}],
  "steps": [{"mins": 1040, "time": "5:20", "text": "Mix ..."}],
  "plan": [{"time": "5:20", "label": "Mix & roll"}]
}
```

- An ingredient renders as a TITLE at full size: everything
  after the first comma in its text drops to a second line,
  indented, in smaller softer type (the quantity/detail line).
  That split is a render rule — authors still write natural
  strings like "Garlic, 3 cloves, sliced thin".
- An ingredient may carry a `location`; it renders as a colored
  pill after the title, a little smaller than the title itself.
  Colors are keyword-matched in `location_color()`: chest freezer
  deep blue, other freezers pale blue, fridge family teal, spice
  rust, pantry/cabinet tan, counter olive, anything else plum.
  Plain-string ingredients (no location) render bare.
- `mins` is minutes since midnight; the current-step highlight is
  the last step whose `mins` has passed.
- Keep step text under ~110 characters (two wrapped lines at card
  size) and plan labels short.
- **Steps paginate (2026-11-30):** up to 12 steps, shown in
  rounds of six. The round on display holds the current step, so
  when step 6's time has passed and step 7's `mins` arrives, the
  board flips to steps 7–12 on its own — synced to the cooking
  timeline, no interaction. Every plan dot stays on the timeline;
  the dot at the flip point carries a small brown dot at its
  center (it sits on the plan entry matching step 7's `time`;
  give the plan an entry at that time so the marker lands
  exactly). The current-step plate is the same hug-the-text
  design on both rounds.
- **Ingredients auto-scale (2026-11-30):** ~10 rows fit at full
  size (84px titles). More rows step the ingredient type down
  (floor 54px) until the last row clears the timeline — pills
  shrink with the type. Very long lists still have a practical
  ceiling around 14–16 rows.
- Who writes it: today, Secundo (seeded from the GitHub copy at
  `board/recipe.json`). When Maddy hosts, she fills the same fields
  — via the Secundo–Maddy bridge or a LifeOS `meal_plans` fetch on
  the pantry-fetch pattern — and boardd picks it up next cycle.
- The day's schedule / day texts / dinner heads-up are still
  editorial data in `board.py` (§4.2); they get the same JSON
  treatment (`day.json`) when the Maddy handoff is built.

### 4.3 Pantry alerts (`pantry.json`)

Produced by `pantry_fetch.py` from Supabase; read by `board.py` on
every render. If the file is missing or has nothing to say, the
section hides and the grounding box is just air at the bottom.

```json
{
  "generated": "2026-11-28",
  "use_soon":   [{"item": "Garlic hummus", "exp_date": "2026-11-21"}],
  "meal_flags": [{"when": "Tonight", "item": "Sesame oil", "status": "low"}],
  "forgotten":  [{"item": "Brown butter mushroom ravioli",
                  "location": "Chest freezer", "days": 17},
                 {"item": "Pork soup dumplings",
                  "location": "Chest freezer", "days": 24},
                 {"item": "Chicken stock",
                  "location": "Kitchen freezer", "days": 31}]
}
```

Alert philosophy (Boss, 2026-11-28): **no raw stock counts.** Only:
- **Meal flags** (gold, max 2): an item with status `out` or `low`
  whose name appears in the title/details of a meal planned for
  today through +3 days (`meal_plans`, status `planned`). Rendered
  "Tonight: Sesame oil is low" / "Mon: …".
- **Use soon** (gold): status not `out` and `exp_date` within the
  next 7 days or past. Rendered with "past its date" / "today" /
  "by <date>". Only the soonest is shown, "+N more" if there are
  others. Yields its line when meal flags + forgotten already fill
  the box (see Rendering).
- **Forgotten** (normal ink): **three picks per day** (Boss,
  2026-12-11 — was one) from in-stock **freezer** items untouched
  (`last_mention`) for 10+ days, prepared/frozen types ranked
  first, rotated deterministically as a daily window through the
  pool (start = day-of-year × 3) so the set changes daily and
  cycles the whole pool. Rendered one line each:
  "Forgotten: <item> — <location>" (the days-untouched count was
  dropped 2026-12-11 — redundant next to "Forgotten", and it
  pushed lines out the box's right edge; the count stays in the
  JSON). Pre-2026-12-11 files with a single dict are still
  accepted and wrapped.

Rendering: the lines live in the pantry's own box (§2.1), header
42px; up to **5 lines** — meal flags first, then the three
forgotten, then use-soon if a line remains. Three or fewer lines
render at 54px, step 70; four or five tighten to 48px, step 58 so
they still fit the ~400px box.

Refresh: two silent scheduled jobs on Secundo's side
(`pantry-board-refresh-am` ≈10:05, `pantry-board-refresh-pm` ≈18:05
ET) re-run the fetch and push the file only when it changed. Manual
refresh: run the fetch, write the JSON to `~/board/pantry.json` on
the Pi; the daemon picks it up within 30s.

---

### 4.5 Day outline (`day_outline.json`) — the second Maddy-facing seam

Built 2026-11-30, after two hand-spliced one-off board variants
(Kelsie's Monday reconstruction and her Tuesday, both from Maddy's
emailed data) proved the day itself needed the recipe.json
treatment. The day's editorial content is DATA: `board.py` reads
`~/board/day_outline.json` on every render via `day_outline()`, and
each field falls back to the built-in day in code when the file or
field is absent — the same per-field preference pattern as
`recipe.json` (§4.4).

| Field | Shape | Notes |
|---|---|---|
| `title` | string | The day title line under THE DAY. |
| `schedule` | list of `{"time", "label", "sub", "place"?, "done"?}` | `time` like `"8:00 PM"`, or `""` for an ANYTIME row (never highlights). Highlight = most recent timed slot started; before the first slot, the first timed row lights as up-next. Optional `place` renders a location tag pill after the label (deep slate, cream text) — for out-of-house rows. Optional `"done": true` makes its pill read COMPLETED instead of the time/ANYTIME (any row, timed included since 2026-12-10) and styles the row as done: label and sub struck through with a thin line, the label/sub/place ink faded ~50% toward the row's background, staying visible and readable (Maddy's spec via Boss, 2026-12-10 — her 0.9 fade deepened to 0.5 by Boss the same evening). The COMPLETED pill itself is never faded — it stays full-strength as the status marker (Boss, 2026-12-11). Optional `"current": true` (added 2026-12-11, Maddy's board update) names an ANYTIME row the current task: it takes the highlight outright, timed or not, unless it is also done — that is how a task like "make simple charm necklace" lights up the same way a timed slot does. Past 8 rows the row height compresses (budget: (n−1) gaps + the last row's own height) so the day always fits the panel. |
| `dayparts` | `{morning, midday, afternoon, evening, winddown}`, each `{"headline", "lines"[], "next_up"}` | Windows: morning 05–10 · midday 10–14 · afternoon 14–18 · evening 18–21 · winddown 21–05. `next_up` is carried but not currently rendered. |
| `dinner` | `{"dish", "menu"[], "strip", "serves"}` | The heads-up box only — the full recipe lives in `recipe.json`. |
| `pantry_spotlight` | `{"headline", "lines"[≤3]}` (optional) | When present, takes over the pantry box for the day: the box keeps its slot and geometry but shows this headline and lines instead of the pantry alerts (Boss, 2026-12-08 — first use: a cookie dedication). Absent = normal pantry alerts. |

Maddy's write path is the same as the recipe's: she supplies the
fields (today: by email; the fields above are the whole contract),
the file is placed at `~/board/day_outline.json`, and boardd picks
it up on the next 30-second cycle. No code change, no GitHub push,
no approval. Uncertainty belongs IN the data — her flags
("usual time — not confirmed", "proposed, not settled") ride in the
label/sub/strip text, exactly as she reports them.

## 5. How it runs

`boardd.py` loop, forever:
1. Sleep until the next :00/:30 wall-clock boundary. Run `board.py` (fresh PNG at `~/board/board.png`, ~5s). Start the new `swaybg` **before** killing the old one — no flicker. **Etiquette**: if the alert pulse is running, skip the cycle. If
   the background currently shows an announcement/alert (anything
   that isn't `board.png`), still render (keeps the board fresh) but
   do **not** swap; once the card is dismissed, the next cycle
   restores the board by itself.
5. It never switches workspaces — it will not yank a viewer off
   whatever workspace they're on.

**Running it (since 2026-11-29)**: boardd is a **systemd user
service** — `~/.config/systemd/user/boardd.service` (repo copy:
`configs/boardd.service`). It starts at boot on its own: the unit
first waits until the gateway (192.168.4.1) answers a ping — Wi-Fi
genuinely up, capped at ~2 min so a dead network can't wedge it —
then settles 10 seconds, then starts. `Restart=on-failure` brings
it back if it ever crashes. One-time prerequisite, already done:
`sudo loginctl enable-linger technick` (without linger, user
services don't start until someone logs in). Verified by reboot
test 2026-11-29: boot 16:03:34, boardd active 16:03:56, rendering
with no human touching anything.

Manage it (from a shell on the Pi):
`systemctl --user status|restart|stop boardd` — a plain SSH shell
has the user bus; Secundo's gadget shell needs
`XDG_RUNTIME_DIR=/run/user/1000` and
`DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus` exported
first. Do NOT also launch boardd by hand (the old nohup/flock way)
while the unit owns it — two daemons would fight over the
background. Confirm health by the "boardd start" lines and the
`board.png` timestamp in `~/board/`.

**The display session (since 2026-11-29)**: the kiosk sway session
also starts at boot, with no human involved. Chain: the console
getty on tty1 is set to autologin `technick` (one-time sudo step:
`/etc/systemd/system/getty@tty1.service.d/autologin.conf`) → the
login shell reads `~/.profile`, whose final block execs
`~/kiosk/start-sway.sh` when the tty is tty1 → that runs sway with
`~/kiosk/sway.conf` on the physical HDMI output (log:
`~/kiosk/sway.log`). The board is the config's wallpaper, so it is
on the TV the moment sway is up; boardd's swaps then keep it fresh.
Verified unattended by an unplanned reboot on 2026-11-29 — the
whole chain (autologin → sway → board) came back on its own.

Session facts worth knowing:
- Output `HDMI-A-1`, mode pinned `3840x2160@30Hz` in the config
  (the `Hz` suffix is required — without it sway flags a config
  error and shows a red bar, though the picture still works).
  60Hz would need `hdmi_enable_4kp60=1` in the boot config; 30Hz
  is invisible for a board.
- The cursor hides itself after 1s (`seat seat0 hide_cursor 1000`)
  — no pointer is attached to the TV.
- wayvnc runs inside the session via `~/kiosk/wayvnc-loop.sh`
  (a retry loop, in case the TV is off at boot) on 127.0.0.1:5900.
- Scripts find the session socket by searching
  `/run/user/1000` first, then `/tmp/gui-xdg` (the legacy headless
  session's home). `swaybg` is always addressed `-o '*'` — and the
  asterisk must stay **quoted** in shell/swaymsg strings, or the
  shell glob-expands it and swaybg dies instantly.
- The old headless GUI (`~/gui-on.sh`, 1920×1200 in-memory desktop)
  still exists as a fallback but is **not** part of normal
  operation anymore; don't run both sessions at once.
- `tv.service` (the framebuffer mirror) is **disabled**. It must
  stay that way: if re-enabled it resurrects at boot and writes
  16-bit copies into the console framebuffer in parallel — wasted
  work and a diagnostic red herring. The `framebuffer_depth=32`
  line it prompted in `/boot/firmware/config.txt` is inert on this
  KMS driver stack and can be ignored.

---

## 6. Operating procedures

### 6.1 Viewing and driving the screen
The screen is the TV, driven by the kiosk session (§5) — it is up
whenever the Pi is booted; there is nothing to start by hand.
- From Boss's Mac: tunnel `ssh -L 5900:127.0.0.1:5900 technick@musepi.local -N`,
  then **TigerVNC Viewer** → `localhost:5900`. (Apple Screen Sharing
  cannot handshake with wayvnc; RealVNC's viewer is account-walled.)
  VNC now shows the **actual TV screen** at its native 3840×2160 —
  use TigerVNC's scaling or fullscreen so it fits the Mac's display.
- Keys (Super = ⌘ through TigerVNC): Super+Return terminal ·
  Super+B browser · Super+X close window · Super+Shift+E exit sway ·
  Super+1..4 workspaces · Super+F fullscreen. (Exiting sway drops
  to the autologin shell, which immediately relaunches it.)
- Layout: board on **workspace 1** (keep it clean — it is the
  background), terminal on 2, announcements land on 4.
- The GUI browser and the shopping "mule" browser are the **same**
  Chromium profile — never run both at once (the guarded launcher
  `~/gui/browser.sh` enforces this).
- Legacy fallback: `~/gui-on.sh` starts the old headless 1920×1200
  desktop (its own sway + wayvnc on the same port — stop the kiosk
  session first, or the port fight in §8 returns). `~/gui-off.sh`
  stops it. For diagnosis only; normal operation never needs it.

### 6.2 Announcements and alerts
- Friendly: `~/announce/announce.py "Headline" ["Sub text"] ["KICKER"]`
- Alert: `~/announce/announce.py --alert "Headline" ["Sub"] ["KICKER"]`
- Dismiss: `~/announce/announce.py --dismiss` (stops any pulse,
  restores the config background; the board daemon then re-takes
  the slot within 30s).
- `announce.py` renders at the live output resolution — on the TV
  that is the full 3840×2160. (If sway is somehow down it starts the
  legacy headless GUI as a fallback; on a healthy system the kiosk
  session is simply there.)
- Audio etiquette (2026-12-06): report cards (`report_card.py`,
  the Report Desk pipeline) and announcements own the speakers.
  Before their audio, both pause the background music — the
  christmas loop's pw-play is frozen with SIGSTOP (resumes
  mid-track) and Soloist is paused if it is playing — and resume
  it afterwards. A systemd dead-man timer unfreezes the loop
  after 5 minutes (30s for announcements) even if the player
  process dies, so a killed run can never strand silent music.
  Report playback also asserts its own stream volume to 1.0 via
  wpctl: WirePlumber restores a saved Music-role volume (0.125,
  a Soloist-era leftover) over pw-play's request, which buried
  the 2026-12-06 midday report under a carol at full "success".
  The HDMI sink itself stands at 1.00 (Boss, 2026-12-06).
  The background music has its OWN level, separate from the
  sink: `~/board/music_volume` (0.32 as of 2026-12-06 evening,
  Boss's word). music-loop.sh asserts it on every track via
  `~/announce/stream_vol.py`, and report_card.py re-asserts it
  after a report — the Music-role restore slot is shared, so
  the report's 1.0 assert would otherwise leave the music at
  full volume (it did, once, before this fix).
- Spotify takes the speakers too (Boss, 2026-12-06): boardd's
  music gate watches the same Soloist poll as the now-playing
  tile and freezes the season loop while a track is actively
  playing, releasing it when playback stops or pauses. It owns
  only its own freezes (flag file `~/board/loop_frozen_by_boardd`)
  and re-asserts every poll; boardd startup always starts from
  a released loop.
- The HDMI sink SUSPENDS when idle (WirePlumber default), and
  its wake-up eats the first 1–2 seconds of whatever plays
  next — reports lost their first words to it (Boss,
  2026-12-06). Two layers of fix, both live: (1) the sink no
  longer suspends at all —
  `~/.config/wireplumber/wireplumber.conf.d/51-hdmi-no-suspend.conf`
  sets `session.suspend-timeout-seconds = 0` for the HDMI node,
  so it stands open and ready (verify: pw-dump state stays
  "idle", never "suspended"); (2) playback paths still burn a
  short silence first as insurance: report_card.py plays
  `~/announce/preroll2.wav` (2.0s) before the report audio,
  play_song.sh plays `~/announce/preroll1.wav` (1.2s) before
  the song (plain generated silence, 48kHz/16-bit/mono —
  regenerate with python's wave module if ever lost).
  CONSEQUENCE of the held-open sink: ALSA-direct playback is
  dead (the device is busy) — everything plays through
  pw-play now, chimes included (announce.py, report_card.py).
  The old `aplay -D default:CARD=vc4hdmi0` form never resolved
  on this ALSA config anyway; do not resurrect it.

### 6.3 Overrides (all in `~/board/`)
| File | Contents | Effect |
|---|---|---|
| `theme_override` | `light` / `dark` | Beats sun-driven auto |
| `season_override` | pack name (e.g. `christmas`) | Season pack (§3.1); prefer `set_season.sh` so pack extras (music) follow |
| `recipe_override` | `on` / `off` | Beats the 17:00–20:00 window |
| `page_override` | `inventory` | Renders the Inventory Overview page (§2.5) instead of the main board |
| `portrait_override` | `off` | Removes the Secundo portrait panel (§2.1) — portrait AND now-playing swap — leaving plain linen (Kelsie, 2026-12-11). The living-portrait overlay (`portraitd.service`) is also disabled while this is in effect |
| `pantry.json` | see §4.3 | The pantry section's data |
| `inventory.json` | see §2.5 | The Inventory Overview page's data |

Delete an override file to return to automatic behavior.

---

## 7. Update procedures

### 7.1 Daily content update
1. Edit the editorial data (§4.2) in the repo copy of `board.py` on
   Secundo's VM (the Pi pulls from the repo — see step 4). **Never hand-rewrite a whole chunk of the file from memory.**
   Use assert-guarded splice/replace scripts that preserve everything
   outside the target block byte-for-byte. (A hand-rewrite once
   silently dropped the entire schedule column.)
2. `python3 -m py_compile board.py` before anything goes live.
3. Render once and **look at it** — full view plus a crop of what
   changed — before calling it done.
4. The daemon swaps it in within 30s; confirm the new `board.png`
   timestamp **advances** (a pixel sample of a stale frame proves
   nothing — the 2026-11-29 freeze). **Transfers (since 2026-11-29):
   the GitHub repo is the source of truth.** Push the edited file
   with `github_cli.py upload` (Contents API — approval-free under
   Boss's standing GitHub grant), then the Pi pulls the whole file
   from `https://raw.githubusercontent.com/realtechnick/raspberry-pi/main/scripts/board.py`.
   Pi and repo are byte-identical now; the splice era is over. After
   pulling: `py_compile`, run `board.py` **by hand once** (a runtime
   error must surface before the daemon restarts), restart boardd,
   verify the `board.png` timestamp advances.
   **Cache warning:** GitHub's raw CDN can serve a stale copy for
   minutes after a push (it bit twice on 2026-11-29 — once serving
   the old recipe.json, once the old board.py, the second time
   DESPITE a `?x=` cache-buster query). Pull through the API
   instead, which serves current content:
   `curl -sL -H 'Accept: application/vnd.github.raw' -o <file>
   https://api.github.com/repos/realtechnick/raspberry-pi/contents/<path>`
   And ALWAYS verify the pulled file actually contains the change
   (a grep) before rendering — the grep is what caught both bites.

### 7.2 Design changes
Iterate renders **on Secundo's VM first** (same script runs there;
it has PIL, Nunito, and the avatar assets), inspect, refine,
then deploy to the Pi via the GitHub push/pull in §7. Pixel-sample
to verify colors/positions when a change is subtle. Keep backups:
the Pi keeps `board.py.bak*` beside the live file.

### 7.3 Data-pipeline changes
Alert rules live in `pantry_fetch.py` only — the board just renders
the JSON. Change rules there, run it, inspect the JSON, push it.
Board-side rendering of the section lives in the grounding-box block
of `board.py`.

---

## 8. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| VNC frozen or blank after reconnect | wayvnc's stream wedged on an unclean disconnect. Bounce **wayvnc only** via `swaymsg exec` — the desktop session and board survive. If still blank, restart the SSH tunnel too. |
| Port 5900 stolen / session wayvnc dies | Pi OS's own `wayvnc.service` + `wayvnc-control.service` must stay **disabled** (`sudo systemctl disable --now wayvnc.service wayvnc-control.service`). They fight the session instance for the port. |
| Browser won't launch, exits instantly | Stale singleton lock after an unclean exit. With no chrome running, delete `Singleton{Lock,Socket,Cookie}` from the Chromium profile (the launchers already do this). |
| Board not updating | Check `boardd.log`; check the service (`systemctl --user status boardd`). A failed render leaves the last good frame up — the board fails safe, never black. |
| TV shows a text login prompt, no board | The kiosk session is down. Check `~/kiosk/sway.log`; confirm the getty autologin override still exists (`/etc/systemd/system/getty@tty1.service.d/autologin.conf`) and the `~/.profile` hook is intact. Restart path: `sudo systemctl restart getty@tty1.service`. |
| Red bar at top: "errors in your config file" | sway rejected a config line; the exact line is in `~/kiosk/sway.log`. Known case: a mode written `3840x2160@30` without the `Hz` suffix. Fix the line, then `swaymsg reload`. |
| Board appears, then vanishes to black | A `swaybg` command with an **unquoted** `*` output: the shell glob-expands it and swaybg dies on garbage arguments, after which the daemon kills the previous (working) one. Quote it: `-o '*'` in boardd.py, announce.py, pulse.sh. |
| Board looks 16-bit / dithered again | Something re-enabled `tv.service` (the retired framebuffer mirror). `systemctl --user disable --now tv.service` and confirm no `tv.py` process remains. The kiosk picture itself is never dithered. |
| Corner discs show rings or bands | The renderer, not the display: `soft_disc()` in `board.py` must stay the smooth radial falloff (computed small, upscaled). The pre-2026-11-29 version drew 10 flat rings — invisible at VNC scale, obvious at native 4K. |
| Weather shows dashes | Open-Meteo unreachable or cache expired; check the Pi's network. Theme falls back to hours. |
| Board looks "off" / wrong font | Nunito missing from `~/.local/share/fonts/` on the Pi → Liberation/DejaVu fallback (§3). |
| Announcement didn't appear | Is sway up? Is an alert pulse running (board yields, §5)? Check `~/announce/`. |

---

## 9. Rules and etiquette

- One background slot: announcements interrupt the board; the board
  never interrupts an announcement. Dismiss cards when their moment
  has passed.
- The dinner box is a heads-up. Full recipes live on the recipe
  card (and later the Kitchen Frame), never in the dinner box.
- Pantry alerts follow the §4.3 philosophy — relevance over
  inventory noise. Don't re-add raw out/low counts.
- Household quiet rule: no *spoken* announcements before 10:00 AM.
  (The board itself is silent and always fine.)
- **Kelsie's reminders belong on the board** (Kelsie via Maddy,
  2026-12-02): her open Reminders are a big part of her daily
  planning — when she supplies the day's list, every item goes into
  `day_outline.json` explicitly (timed ones as timed rows, the rest
  as ANYTIME rows / daypart lines), not collapsed into a summary.
  **Exception, absolute: medication and supplement reminders are
  private nudges for Kelsie only — never on the board, never a
  topic of daily discussion.**
- Inventory truth lives in Supabase and is Maddy's to keep. The
  board only reads it (via Secundo's fetch); it never writes back.

---

## 10. Handoff notes (for Maddy, when the time comes)

Driving the board means: setting the day's editorial data (§4.2),
sending announcements/alerts (§6.2), and using the overrides (§6.3).
The machinery — daemon, renderer, fetch — should not need touching
for daily driving. The golden rules:
1. Splice, never rewrite (§7.1). Compile, render, look, then ship. The board fails safe: a bad render never reaches the screen. Pantry data is a file drop; the Supabase key stays off the Pi. When in doubt about a planned meal's ingredients, the meal-flag
   matcher is literal — it finds item *names* in plan text, so
   plans that name their ingredients flag best.

*End of manual — v2, 2026-11-29 (kiosk migration: the board on the
physical TV, full color; framebuffer mirror retired). Evolve it as
the system evolves.*

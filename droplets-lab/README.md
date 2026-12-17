# Droplets Lab — a new musepi board design

VM-only design workspace, started 2026-12-15. Same rule as frame-lab:
**nothing ships to the Pi until Boss says so.** Iterate renders here,
inspect full view + crops, refine, then graduate.

## The design seed — Kelsie's "day as droplets" (2026-12-15)

Kelsie's idea, shared through Maddy, in her own framing:

- The classic board has drifted into being *another list* instead of a
  picture of the day.
- A numbered list with no order means constant scanning; a forced order
  feels like being told what to do. Both are wrong for how her brain works.
- She thinks in patterns and needs all the pieces laid out at once,
  grouped by what belongs together — like a mind map.
- The image she reached for: **the day as droplets** — tasks as droplets
  clustered by what belongs together, the whole day visible at a glance.

This lab exists to find out what that board looks like. The classic board
and the time view stay live and untouched while this is explored.

## Data contract

The design renders from the same live data the classic board uses —
no new data pipeline:

- `~/board/day_outline.json` on the Pi: `schedule` rows
  (`label`, `sub`, `time` — empty string = untimed, `done` flag),
  `dayparts`, optional `dinner` block, `title`.
- Pantry alerts: `~/board/pantry.json`. Weather: `~/board/wx_cache.json`.
- Grouping signal has to come from what the rows already carry
  (dayparts, times, subs) or from an explicit grouping the household
  can see and edit — never from hidden inference presented as fact.

## Render constraints (inherited from the live board)

- Canvas 3840×2160, PIL, Nunito variable font, fully deterministic
  code — board UI is code in git, never generated art.
- Snow, string lights, and the living portrait are separate overlay
  layers on the panel; a new design has to coexist with them or
  consciously replace them (Boss's call, not the design's).
- Household-public surface: no gift/surprise/medical items, ever.

## Layout

- `previews/` — every render round, under a **fresh filename each time**
  (reused names show Boss cached old images — standing rule).
- Modules land here as the design takes shape (frame-lab precedent:
  one module per concern, a `preview.py` that renders a still at a
  chosen time/state).

## Build log

- 2026-12-15 — Workspace prepared at Boss's request. No design work yet;
  the seed above is the brief.
- 2026-12-15 (evening) — **First design, v3** (`droplets.py`,
  `previews/droplets_v3_all_20261215.png` + `_zoom_`): full Aero field
  (sky→grass gradient, aurora ribbons, sun glow, rising bubbles); tasks
  as gel droplets with gloss horizon, caustic crescent, specular;
  clusters by belonging with frosted-glass captions (out & about /
  kitchen / dinner / home / together / kelsie); done items render as
  clear quiet bubbles; dinner is a hub droplet with its menu items as
  satellite droplets; watery threads connect tasks that touch
  (incl. Bibimbap → Bra measurements, whose sub says "after dinner").
  Test data = the Pi's live board (Mon — Cleaning & fridge duty,
  10 rows, 5 done). Label fitting is chord-aware: every line is checked
  against the ellipse chord at its own height. Grouping in the scene
  spec is Secundo's first pass — the household's to rearrange.
  Zoom preview is a framed crop of the dinner cluster (the "in one
  cluster" state). v1/v2 previews kept alongside; v1 dropped label
  words (wrap truncation) and v2 overflowed tall labels — both fixed
  by the chord fit in v3.
- 2026-12-15 (later) — **Glass redesign, v9** (`droplets.py` rewritten;
  v1 kept as `droplets_v1.py`). Boss's critique: v3's bubbles were
  garish, opaque, sheen like rough white circles. New bubble = fake
  optics: backdrop cropped/magnified/shifted through an amorphous
  blob mask (refraction), cluster color as a dye lerp over it, rim
  band bright top-left and deep at the bottom, caustic pool, inner
  top shade — all highlights built as alpha maps over constant color
  (blurring RGBA layers fringes grey; that was v4's grey smudge).
  An HSV hue-swing dye (v8) was tried and reverted: blue→amber
  passes through green and split two-tone. Rose-over-green is a
  complements dead end no mix survives, so the TOGETHER hill is now
  warm sand — the two hills are distinct grounds (sand = together,
  green = Kelsie's), which Boss had already read as the two of them.
  **Dynamic sizing shipped in the design:** radius = label fit ×
  importance (stated or inferred, annotated in the scene spec) ×
  time-of-day swell per cluster; done items go clear and shrink.
  Proof = two frames of Tuesday Dec 15, 10:00 AM vs 6:30 PM
  (`droplets_v9_glass_am/pm_20261215.png`). Aero skill set aside for
  the glass itself, per Boss's explicit permission.
- 2026-12-15 (v10, Boss's five fixes): top light is now a cosine
  falloff across the full bubble height (v9's gradient ended
  mid-bubble and drew a visible line); drop shadows render as one
  canvas-wide pass (tile-local shadows clipped at tile edges);
  dinner cluster retimed — floor 0.62, peak 18:45, narrow swell, so
  the hub stays a small moon until ~4 PM and grows into the evening;
  sand hill deepened to a richer tan (222,170,108) so it survives the
  PM sky's orange band; title tucked into the top-left corner at a
  smaller size with a stronger carved etch (dark pass above, bright
  pass below) for the sunken look, clear of the OUT & ABOUT pill.
  Verified in `droplets_v10_glass_am/pm_20261215.png` + crops.
- 2026-12-15 (v11, Boss's second fix round): Boss traced the "top
  shading cutoff" to the thick bottom rim arc — interior layers were
  clipped by the hard blob mask right against that border. Fix:
  interior light/shade layers now clip to a feathered INNER mask
  (ramps 0 at the rim → full inside), and the rim itself is lighter,
  thinner, with tapered bright-arc ends. Text fit tightened (chord
  0.85, wrap 1.36R, block ≤1.40·ry) and blobs may choose a taller
  squash (0.96→1.14) when a label needs height — "Photograph listing
  items" breathes now. Hill gloss arcs trimmed to stop at the saddle.
  Shadows stronger, and shadow color is now a status channel:
  green = complete, red = critical, dark = pending. Demo inference:
  Counseling (fixed-time appointment) is critical in the AM frame,
  green in the PM frame once done. `droplets_v11_glass_*`.
- 2026-12-15 (v12): Boss's close-up clip showed the rim contour was
  still a harsh line — so the rim strokes are GONE entirely (no base
  outline, no bottom arc). The edge is now only dye + refraction +
  a softer mask (blur 2.0·SS); the white top-left sheen stays since
  it's light, not an outline. Colored shadows strengthened
  (green/red alpha 92→150, more saturated). Verified via labeled
  side-by-side crops (edge / red / green) — Boss had flagged that
  full frames looked identical between v10/v11, so detail rounds
  now lead with 100% comparisons. `droplets_v12_glass_*`.
- 2026-12-15 (v13–v16, the line that wouldn't die): Boss reported
  the dark contour STILL present after rim removal. Three wrong
  suspects in sequence (an inner shade arc that did run along the
  bottom/left — removed v13; the bubble's own shadow showing through
  the glass — shadow layer punched out under footprints v14; resize
  fringe — premultiplied resize v15) each helped slightly or not at
  all. Root cause found v16 by a controlled test (one bubble on a
  flat background, pixel profile across the edge: a luminance dip
  BELOW both interior and background, exactly at the silhouette):
  step 1 built the body with `tile.paste(back, mask)` — paste with
  a mask blends source RGB toward transparent black across the
  mask's soft fringe, leaving the fringe premultiplied; every later
  straight-alpha composite darkened it a second time. Fix: build
  the body with `back.putalpha(mask); tile.alpha_composite(back)`.
  Profile after fix: dip 48 levels → ~5. **Standing PIL lesson:
  never paste-with-mask into an RGBA tile you plan to composite;
  the fringe comes out premultiplied and double-darkens.**
- 2026-12-15 (v17, reference pass): Boss supplied a Liquid Glass UI
  kit image as the target. Borrowed: (1) luminous edge — light
  piping through the silhouette, top-weighted, as a blurred white
  glow + faint halo (bright, not the removed dark contour);
  (2) edge refraction band — a second, stronger backdrop refraction
  (shrink 0.115, sat 1.38, brightness 0.965) clipped to a band just
  inside the perimeter, the thick-glass look; (3) fainter pastel
  tint (dye 0.42→0.30, more white in the dye); (4) crisper top
  specular (narrower, less blur, brighter); backdrop saturation
  1.22→1.30. `droplets_v17_glass_*` + 200% zoom inspect.
- 2026-12-15 (v18 = v16 restored): Boss called v17 a regression —
  all v17 glass changes reverted (band, glow, halo, faint tint,
  crisp specular, saturation). Verified: v18 renders are
  PIXEL-IDENTICAL to the v16 files (max diff 0, both frames).
  v16 recipe is the standing glass. The reference kit stays on file
  as inspiration only; if its language is revisited, it goes one
  element at a time, not a full-recipe swap.
- 2026-12-15 (v19, full day span): Boss asked for the whole day
  behind the droplets. `background(hour)` is now solar-driven
  (NOAA math adapted from frame-lab/sun.py; Dec 15 Wyoming PA:
  sunrise 7:22 AM, sunset 4:35 PM, max alt 25.4°). Sky gradient
  keyed to sun altitude (6 keyframes, warm bias descending);
  big diffuse sun arcs sunrise-left → sunset-right; horizon glow
  at dawn/dusk; stars + a moon on the same arc at night; hills
  lerp to night tones; bubble ink lerps deep-teal → pale with
  darkness so night labels read. Glass recipe untouched (v16).
  `render(hour)` replaces render(frame, hour); done set flips at
  15:30. Deliverables: 4 stills (dawn/noon/sunset/night) + a
  48-frame animated dayloop GIF (30-min steps, 1152×648).
- 2026-12-15 (v20, Kelsie's critique): Kelsie saw v19 and rejected
  the two hills — "misplaced circles," no value seen. (She's the
  board's primary user; her legibility read governs.) Two variants
  rendered at 6:30 PM via `render(hour, variant)`: **pools** — no
  ground at all, each cluster gets a soft pool of its own color
  glowing beneath its bubbles; **shore** — one continuous rolling
  shoreline (two sine ridges, far + near) instead of two ellipse
  caps. Hills remain available as variant "hills". Secundo's
  recommendation to Boss: pools. Awaiting Kelsie's verdict.
- 2026-12-15 (v21): **Kelsie picked POOLS** — now the default
  variant (hills/shore remain in code). Her second ruling: the
  pale sunset/night font was hard to read — **the font stays DARK
  at every hour.** Night adjustment is now: ink deepens toward
  near-black (7,44,63)→(4,26,40) and the white text halo
  strengthens (80→135) with darkness; done/sub inks deepen in
  step. Verified on the two frames she flagged (sunset 4:40 PM,
  night 11 PM, Ramen crop at 100%): dark ink is crisp on the
  luminous glass. Dayloop GIF rebuilt on pools + dark ink.
- 2026-12-15 (v22): Kelsie on the background sparkles: the arc +
  dot motif looked like "weird boobies" — REMOVED from the
  background layer entirely. Replacement, per her direction: an
  UNDERLAY of soft bubbles behind everything — plain luminous
  discs (faint fill, soft rim of light, squashed top glow, whole
  layer blurred 3px for out-of-focus depth), 17 of them, and they
  RISE slowly (position is a function of the hour, so the dayloop
  breathes). No arcs, no dots.
- 2026-12-15 (v23, animated underlay proof): Boss clarified —
  "overlay" means animated like the snow: a living layer. The
  renderer now takes a time parameter (`render(hour, variant, t)`);
  underlay bubbles drift with t (rise + slight sway), and because
  every glass droplet samples the live canvas, an underlay bubble
  passing UNDER a droplet is genuinely refracted by it. Three
  hero bubbles run tracks under Ramen / Photograph / Cardboard.
  Proof clip delivered: 12 s, 10 fps, 1280×720 mp4 at 6:30 PM
  (`droplets_underlay_clip_20261215.mp4`; SS=1 render, ~5 s/frame).
  PRODUCTION NOTE (stated to Boss): the baked-PNG board cannot
  refract a live layer beneath it — the live version means the
  droplets scene becomes a layer-shell program in the snowd
  family (dropletsd), rendering sky + underlay + glass per frame
  at 1080p perf mode. That is the graduation build; not started.
- 2026-12-15 (v24, Boss's layered stack — supersedes the dropletsd
  plan): Boss's workaround for the PNG limitation: THREE layers.
  (1) Background image: sky/sun/pools, static (swaybg). (2) The
  underlay bubbles as a live layer-shell daemon (BOTTOM, snowd
  class — the only animated piece). (3) Foreground image: threads,
  shadows, captions, title, and the droplets as FLAT-ALPHA glass
  (dye body at alpha 158, 74 done/ghost; all the light layers ride
  as alpha) on transparency, presented by a static layer client
  (TOP) that re-commits only when boardd re-renders. Static
  transparency instead of dynamic refraction — Boss accepted the
  trade explicitly; performance = two stills + one cheap daemon.
  Implemented in the lab: `render_stack()` / `stack_frame()`,
  `glass_bubble(flat=True)`. Proof: layer pair + composited still
  + 12 s clip delivered (`droplets_stack_clip_20261215.mp4`).
  Verified in the still: the hero underlay disc is visible INSIDE
  Ramen's glass at t=9. Honest cost: flat glass reads a touch more
  saturated/uniform than the refracted version. Production build
  (boardd droplets page + bubbled + glassd) not started.
- 2026-12-15 (v25): Boss's two refinements — droplet body at
  **50% opaque** (alpha 128; done/ghost 60): the hero disc under
  Ramen now reads clearly through the glass in the t=9 still, and
  the bubbles feel waterier. Underlay motion reworked: per-bubble
  drift speeds spread 8–45 px/s (some creep, some sail) plus
  individual sway (amplitude 10–34 px, frequency 0.3–0.8 rad/s),
  replacing the near-uniform gentle drift. New clip delivered
  (`droplets_stack_clip_v25_20261215.mp4`).
- 2026-12-15 (v26): Boss pushed transparency further — droplet
  body at **35% opaque** (alpha 89; done/ghost 42). Verified at
  100%: the sky flows through the droplets, cluster color is now
  a wash, rim/streak/caustic still define the bubble. Full-day
  animation delivered on the stack: 48 frames × 30 min, each with
  its own stack + drifting underlay, as a 4.8 s mp4
  (`droplets_daystack_v26_20261215.mp4`). Night frame checked:
  moon up, done bubbles clear/green, dark ink readable at 35%.
- 2026-12-15 (v27, grouping settled): Boss chose option 1 with 2
  as fallback — **Maddy tags each item's cluster when she writes
  the outline; Secundo's inference covers untagged items.** Feed
  contract written for her: `FEED_CONTRACT.md` (cluster / imp /
  crit / link / part_of fields, cluster definitions, fallback
  rules in order). **New cluster: `nick`** (Boss: "i am part of
  the home too!") — slate (100,128,155), bottom-center, peak 21:00;
  the bottom row is now the household's people (together / nick /
  kelsie) and the cluster appears only on days that have Nick
  tasks. Demo render with two sample Nick items delivered. Known
  demo artifact: the hand-placed NICK caption overlaps Shower —
  the auto-layout prototype already prevents this (captions follow
  cluster centroids); production layout must carry that rule.
- 2026-12-15 (v28–v29, AUTO-LAYOUT LANDED in the lab): Boss's
  collision critique (Nick bubbles touching together's, two
  together bubbles touching, Shower wearing together's rose) —
  hand placement is GONE. Items are pure data now (label / sub /
  cluster / imp / kind / part_of); `_layout()` computes
  everything: radius from label length × importance × time swell
  × a density factor ((11/n)^0.35 past 11 items), with a
  legibility floor that grows the bubble instead of shrinking
  the font below 46. Placement: golden-spiral seeds around
  cluster zone anchors, then two-phase relaxation — springs
  shape, then a separation-only phase enforces **GAP = 30 px:
  droplets never quite touch** (first cut equilibrated at
  2–6 px with springs live; measured min gap is now 29 in
  sparse / Tuesday / +Nick / 24-item dense tests). Dinner minis
  ring the hub sides-and-below first (a mini above the hub
  crowded the caption). Present clusters lean 38% toward an
  empty same-row slot so sparse days spread into freed water.
  Captions follow their cluster and collision-dodge every
  bubble plus the title and clock rects. **Shower moved to
  `kelsie` (Boss's ruling — it's hers).** Dense-day proof:
  24 items, all legible, full canvas used. This IS the
  production layout engine; what remains for the build is the
  outline→feed adapter and bubbled/glassd.
- 2026-12-15 (v30, threads promoted + title tightened): Boss
  moved the title block tight into the top-left corner (title
  y 58→24, date 252→212) after the date clipped the OUT & ABOUT
  caption; caption obstacle rect and the bubble top-clamp moved
  with it. **The threads are now a proper system with direction:**
  pairs are (from, to) — beads travel from the droplet that
  declares the relationship toward the one it names (dishes flow
  into the hub; contract updated). The bezier math is one
  function (`_bezier`) feeding the static line, the export and
  the animation. **Boss's overlay architecture implemented in
  the lab:** the FG layer now bakes thread LINES only;
  `export_threads()` writes the polylines to a JSON (the
  boardd→bubbled handoff, refreshed each 30 s render), and
  `thread_beads_layer()` animates three beads per thread from
  that file — swell in transit, shrink/fade as the parent
  absorbs them, 7 s traverse. bubbled's production job is now
  two things: underlay discs + thread beads. Proof clip renders
  its beads by re-reading the exported JSON every frame, exactly
  as the overlay will.
- 2026-12-16 (v31, threads coordinate time): Boss asked whether
  times generate threads too — they do now. `infer_threads()`:
  (1) relative phrases — a sub of "after dinner" resolves its
  anchor ("dinner" → the dinner hub) and threads anchor → item
  ("before X" reverses); the Ramen → Bra measurements thread is
  now generated by this rule, not declared. (2) The day's spine —
  items with explicit `time` thread to the next timed item in
  time order across clusters, gaps ≤ 3 h only (a longer silence
  breaks the chain instead of stringing a line across the
  board). Declared links / part_of stand first; inference adds,
  duplicates collapse. Timed-Tuesday proof: 9 threads, 4 of them
  generated (Five Below → Pick up, Ramen → Photograph,
  Nick lists → Shower, Ramen → Bra); plain Tuesday unchanged
  at 6. Contract updated for Maddy.
- Framerate note (Boss's question, 2026-12-16): the lab clips
  are 10 fps because the VM renders every frame in PIL — a
  proof artifact, not the design. Production bubbled draws only
  ~20 discs + ~18 beads as pre-rendered sprites. Anchors from
  snowd's measured production numbers: 1080p perf mode ≈ 51 fps
  (bubbled is far lighter than full-screen snow, so 60 is
  realistic there); native 4K60 output ≈ 20 fps — the
  compositor, not the drawing, is the cost. The board currently
  runs perf mode (1080p60), left on by Boss.
- 2026-12-16 (ambience, Boss's upload): Boss put a PS2 home
  ambience loop in the Supabase `droplets` bucket
  (ps2homeambiance.m4a — actually 43.9 MB despite his 25 MB
  limit grumble; AAC, 48 kbps, **2 h 00 m**, RMS −20 dB — proper
  quiet background material). Verified copy staged at
  ~/workspace/ambience-staging/ on the VM (NEVER in git: size +
  it's a rip + the repo is public). Player written and pushed:
  `scripts/droplets_ambience.sh` + `configs/droplets-ambience
  .service` — a gated pw-play loop (volume 0.50) that sounds
  only while page_override == droplets and only 08:00–23:00
  (panel hours); kills playback within 5 s of the gate dropping.
  **Install pending: musepi was OFFLINE at 00:11** (no wake
  path) — when it's back: mint a fresh signed URL (1 h expiry),
  Pi curls it to ~/board/droplets/ambience.m4a (sha256
  4f4c71c7…), pull the script + unit, chmod +x, enable the
  service, verify idle under classic. It stays silent until
  the droplets page itself ships.
- 2026-12-16 (v32, weather): Boss brought weather to the board.
  `WX_TREAT` per condition — the SKY gets the treatment (sun
  factor, desaturation, dimming applied to everything rendered
  into the background: sky, sun/moon, ribbons, stars) while the
  droplets stay vivid: the day glows through the gloom. Clouds
  + precipitation live in `weather_layer()` on the animated
  middle (behind the glass — the board is a window; production
  snowd can still add over-the-top snow). Conditions: overcast
  (grey, flat, sun smothered to 0.45 — first cut was too bright/
  foggy, retuned darker before delivery), rain (dark banks,
  150 streaks), snow (bright pale, 120 flakes). `wx_from_wmo()`
  maps the board's existing wx_cache WMO code. Same Tuesday
  2:30 PM under all three skies + a rain clip delivered. Known
  nit: the gradient's green low band stays summery under snow —
  ground-cover whitening is a tuning pass for later.
- 2026-12-16 (v33, Boss's weather refinements): snow GROUND
  COVER — a white fall band over the low field, deepening
  downward, baked into the treated background. Clouds more
  diffuse: per-condition blur (overcast 88 / rain 80 / snow 96)
  + wider puffs. SNOW CAPS on every droplet (`_snow_caps`, on
  the baked FG): polygon along the blob's top arc with a lower
  edge that bows UP toward the crown (~0.3R deep at center,
  seed-lumped) — first cut sagged DOWNWARD and buried the
  labels' first lines under ~0.86R of snow; the upward bow was
  the fix, verified line by line. RAIN DRIPS (`drips_layer`,
  animated middle): a bead gathers at a droplet's bottom rim
  (0.55 s swell), then runs off ~230 px, stretching and fading;
  per-droplet period 6–11 s by label hash; spots exported via
  DRIP_SPOTS from the same render (R > 140, non-ghost). Beads
  sized up once after a drips-only inspection (r 14 max) —
  subtle glints, not a pour, per Boss's "drip a bit."
- 2026-12-16 (v34–v35): threads became DUAL-TONE (dark
  under-stroke + bright core — the v32 pale line washed out on
  bright weather skies), then TWO-ZONE at Boss's word: bold
  only OUTSIDE the bubbles — `draw_connection` draws soft
  everywhere, then the bold pass with blob interiors punched
  out through a blurred mask, so the line fades at each rim
  and crosses the glass softly; animated beads do the same
  via a BLOB_SPOTS hit test. Packed-day proof (24 items: 10
  home / 5 dinner parts + hub / 4 together / 4 kelsie / NO
  out) exposed a caption bug: when every dodge candidate
  collided, placement defaulted to base even when base sat
  ON a bubble (TOGETHER pill over Organize linen closet).
  Placement now scores clearance over a wider candidate grid
  and falls back to least-bad; first-clean-candidate still
  wins, so approved layouts don't move.
- 2026-12-16 (v36, Boss: the layout biased center): measured
  first — the packed day spanned 0.60 of the width (height
  0.98). New BLOOM pass at the end of `_layout()`: stretch the
  constellation toward the usable canvas (anisotropic, cap
  1.45), re-separate, then inflate ALL radii uniformly to the
  no-touch limit, twice round. Packed now spans 0.96 × 0.99
  with min gap back at exactly 30; Tuesday 0.78 → 0.94 wide.
  Bloom exposed a latent ring bug: adjacent dinner minis sit
  ~35° apart, where the chord is ~0.6× the ring radius — the
  ring now sizes itself by the chord constraint
  (2·maxR + GAP) / (2·sin(Δmin/2)) as well as hub distance.
  Bigger radii = bigger type automatically (text refits to
  R at draw) — Kelsie's big-font rule is served by the spread
  itself, not by shrinking anything.
- 2026-12-16 (v37, Boss): typeface is now NUNITO SANS (static
  600/700/800/900 from Google Fonts, in ~/.local/share/fonts/;
  `font()` picks by weight, variable Nunito is the fallback —
  the Pi will need the Sans files at graduation; repo
  assets/fonts/ currently holds only Nunito). Text grew:
  fit_label cap 98 → 118, width factor R·0.345 → R·0.40, wrap
  1.36R → 1.44R, chord 0.85 → 0.88, block 1.40 → 1.46 of ry;
  layout legibility floor 46 → 56; sub-lines R·0.175 → R·0.20;
  captions 43 → 50 (pill + clearance geometry followed).
  Measured: Tuesday labels 59–109 (median 61), packed floor
  56 with min gap 34 — big type and the no-touch rule coexist.
  Known nit: caption dodge ignores THREADS, so a long thread
  can spear a translucent caption pill (Bra's line crosses
  KELSIE's pill in the v37 frame; legible, slightly messy).
- 2026-12-16 (v38–v41): v38 captions dodge thread corridors
  (proactive fix, Boss kept it). Font A/B: SN Pro tried (v39,
  warm/humanist), Roboto tried (v40, legible but reads as OS
  UI — ranked third). **SN Pro ADOPTED as default (v41)** with
  one treatment: Boss found it slightly hard to read. Measured
  first — NOT thinness (SN Pro 800 lays 0.101 ink coverage vs
  Nunito Sans 800's 0.098); it's contrast/float on the pale
  glass. Fix per Boss's instinct: a soft dark text shadow in
  bubble_text — blurred (9,40,62,105) pass dropped 5 px below
  the glyphs, sub-lines at 70 — labels now sit grounded.
  FAMILIES map in font() keeps all three families one flag
  apart.
- 2026-12-16 (v42–v43): title treatment (Boss): "a picture of
  the day" GONE; the sub-line is the full written date
  ("December 15th", DAY_TITLE/DAY_SUB globals). The day word's
  sunken look strengthened — a blurred dark cast above the
  glyphs + hard dark rim + bright bevel + main fill at 242
  alpha so the sky ghosts through. **Packed stress test: 36
  items, all six clusters, pot-pie hub + 6 minis, 3 done,
  2 crit — span 0.95 × 0.84, min gap exactly 30, label sizes
  56 (floor) / 58 median / 107 max.** It held. Strain points,
  honestly: (1) caption placement broke at density — OUT's
  pill landed at y=-131 (off-canvas; cy was never clamped)
  and NICK's divorced ~900 px from its cluster. Fixed v43:
  cy clamped, candidates nearest-first, clean wins only
  within 700 px, beyond that a least-bad fallback scoring
  clearance − 0.30×distance. (A unified-score variant was
  tried and rejected same-session: it dragged Tuesday's
  TOGETHER ~900 px — clearance magnitudes don't share one
  scale.) Remaining known graze: on the 36-item day the OUT
  pill tucks slightly under the title's descender zone —
  title above, bubbles below, nowhere cleaner exists.
  (2) At floor sizes, sub-lines on 3-line labels ride the
  bubble's bottom rim ("after dinner", "Kelsie's recipe")
  — readable, dimmer over the background; a sub-aware radius
  tax is the queued idea if Boss wants it.
- 2026-12-16 (v44–v45): v44 snow caps label-aware (see the
  morning note; pixel-diff verified, only 4 caps changed).
  v45 (Boss): clock pill — text was drawn from its top-left
  corner so it never truly centered, and at 52 px it read
  small. Pill is now sized from the text's true bounding box
  and the time is drawn anchor="mm" at the pill's exact
  center, at 66 px.
- 2026-12-16 (v38, proactive nit fix): caption dodge now
  treats THREAD CORRIDORS as soft obstacles — clearance()
  scores signed distance from every thread-curve point to the
  pill rect (negative = penetration depth) minus a 14px
  corridor, and the candidate grid gained finer nudges
  (±110/330/550 dx, ±42 dy) so a pill can slip off a line
  without leaving its cluster. Tuesday 6:30 PM re-rendered
  (`droplets_v38_tuesday_20261216.png`): KELSIE pill moved
  left of Bra's thread, measured thread clearance ≥49px for
  every caption (KELSIE is the tightest; all others ≥210px).
  The v37 known nit is closed.
- 2026-12-16 (v44, proactive nit fix): snow caps are now
  LABEL-AWARE. The stock cap edge sits at ~y-0.64R, but a tall
  three-line label's first line starts at ~y-0.69R — measured
  +9..+12px overlap (the nibble flagged on the Dec 16 morning
  Wednesday frame, which used shallower caps as a workaround).
  `_snow_caps` now fits the label, and only on droplets whose
  stock edge crosses the first line's ceiling (text top −
  max(14px, 0.055R)) lifts the edge by exactly the deficit on
  a raised-cosine bump over the first line's width — curve and
  lumps preserved, side sag untouched, every other cap
  pixel-identical (verified by per-droplet diff: only Pick up
  and unpack / Cut Nick's hair / Nick lists items /
  Photograph listing items changed). Proof:
  `previews/compare_v44_snowcap_20261216.png` (native-res
  before/after crops) + `droplets_v44_snowcap_labelaware_20261216.png`.
  Lab-only; nothing shipped to the Pi.
- 2026-12-16 (v45–v46): clock pill — text was drawn from its
  top-left corner so it never truly centered, and 52 px read
  small (Boss). Pill now sized from the text's true bounding
  box, drawn anchor="mm" at the exact center, 66 px; then
  tucked tight into the corner (64/56 px margins) with the
  caption clock-obstacle rect moved to match.
- 2026-12-16 (v47): fluffier snow (Boss): caps wrap further
  around the shoulders (arc 1.05π–1.95π), the mound sits
  proud of the glass (lump-varied outward puff), the lower
  edge droops at the sides (spill), three seed tongues sag
  between smoothed lumps, and clinging puffs dot the edge.
  The label ceiling became PER-LINE and is enforced as a
  hard clamp after the soft lift — the first fluffy cut let
  tongues bite five labels the old first-line gate never
  checked (a wide second line has its own top), and the
  cosine fade alone left kisses at wide lines' ends. Puffs
  skip when their hang would cross the ceiling. Net look:
  snow parts around the words and spills everywhere else.
- 2026-12-17 (v48): the box fix (Boss, on v47: "hard box
  around the droplet text, looks terrible"). Cause: v47's
  label ceiling was a flat rectangle and the hard clamp
  pressed the snow edge onto it. v48: the ceiling is a
  DOME (highest over each line's center, curving away,
  relaxing on a slope beyond), lifts melt via two smoothing
  passes, and a final SURFACE clamp keeps the edge from
  ever sitting above the droplet's own glass — the dome's
  relaxed slope reaches wider than the text, out where the
  shoulder falls below the ceiling, and clamping up to it
  poked the edge through the top and self-intersected the
  cap polygon into fins (isolated-cap debug render proved
  it). Puffs also moved off the cap ends (0.18–0.82).
  Result: smooth mounds, labels clear, no box, no fins.
- 2026-12-17 (v49): tall droplets (Boss, on the v43 stress
  frame: 3rd/4th text rows clip out of the bottom — "the
  droplet should grow taller to organically accommodate").
  choose_squash existed but picked the flattest squash whose
  FONT cleared a floor, so multi-line blocks crowded the
  rim where the polar harmonics dip in. Now squash (0.96 →
  1.32 in steps) is driven by _bottom_margin() — the true
  px between the lowest glyph (sub included, on
  bubble_text's own sub model) and the inner bottom — with
  a 24 px floor; if even 1.32 can't hold it, the droplet's
  R grows too. Separation, bloom inflation, caption
  clearance and the canvas clamps all measure the ELLIPSE
  now (_reff), plus a final all-pairs clearance pass —
  tall neighbours ended at 5 px in the first cut. Two
  calibration traps logged: comparing a full block height
  to 1.18× the HALF-height made the grow loop chase its
  own tail (R 386 monsters, layout infeasible at -195 px);
  the margin is the honest measure. Verified: Tuesday
  tightest margin Bra +30 (was the clip poster child);
  stress day every margin >= 24, max R 278, worst
  elliptical gap 23, subs visibly inside at 100% crops.
  Stress-day captions remain least-bad compromises (OUT
  pill under the title's tail, TOGETHER grazing the Library
  ghost) — normal days are clean.
- 2026-12-17 (v50): caption hard zones + shrink (Boss: the
  OUT & ABOUT pill keeps landing behind the day/date —
  "they should never cross under the day/date in top left
  or time in top right, the group labels can shrink too").
  The title/clock rects were only a -60 score inside
  clearance(), so the least-bad fallback could still park
  a pill there. Now they are HARD filters with a 12 px
  moat: any candidate crossing one is rejected at every
  size, and placement tries font sizes 50 -> 44 -> 38 ->
  32 (pill geometry scales with the font via caption()'s
  new size param), largest clean size winning. Placed
  pills are hard obstacles for later ones too — the first
  v50 cut parked OUT & ABOUT and HOME on top of each other
  once the zones pushed OUT rightward. Verified by rect
  math on both days: no pill intersects the title or clock
  rects, no two pills intersect. Stress day: OUT shrank to
  32 and sits right of the title; TOGETHER 38, NICK 32;
  Tuesday all full-size 50, DINNER moved below the clock
  zone (its old spot clipped the moat). Remaining stress
  grazes are pill-on-glass least-bad cases (TOGETHER on
  the Library ghost's edge, NICK on Clean the bathroom's
  rim) — bubbles, not zones.
- 2026-12-17 (v51): the glint (Boss: "a harsh white dot in
  the top left of each droplet, same spot on all, uncanny").
  It was a literal pinpoint: near-opaque (225) circle at a
  fixed tile offset, 1.6 px blur. Now it rides the
  droplet's own rim arc — a seed-chosen spot inside the
  specular streak's span, stretched 2.5:1 along the rim
  tangent, blur doubled, peak alpha 225 -> 120 (ghost 80).
  Same light, but each droplet catches it where its own
  curve dictates, at its own size.
- 2026-12-17 (v52): the "white circle" over Nick lists
  items (Boss: moon? it looks ON TOP — "make sure its
  behind the droplets"). It WAS the moon, just risen
  (18:30 frame: q=0.13 on its arc, at (817,1351) — verified
  by rendering the background layer alone). Z-order was
  already correct — the moon is drawn into the bg — but
  its disc was near-opaque (238) with a hard edge, so where
  it crossed a droplet's rim it kept its full brightness
  and crisp edge straight through the 35%-alpha glass and
  the eye read it as pasted on top. Fix: disc alpha
  238 -> 172, radius 56 -> 52, plus a 5 px blur — a hazy
  low moon. Verified in crop: only a soft sliver peeks
  from behind the droplet's rim, visibly dimmed where the
  glass covers it.
- 2026-12-17 (v53, proactive): caustic de-stamped. After
  Boss's v51 pinpoint catch, audited the glass for other
  identical stamps: the caustic pool was the same centered
  ellipse (0.30 TW x 0.13 TH, peak 84) on every droplet —
  every bottom wore the same pale bowl. Now seed-varied
  around the old averages (width/depth/drift/peak/blur) plus
  a smaller second lobe so the pool edge is never a clean
  ellipse arc. Pixel-diff vs pre-v53 (same stack frame, moon
  region excluded): 0.95% of pixels changed >8 levels,
  all at y>=621 (droplet
  bottoms only; title/clock/labels untouched). Lab-only,
  nothing shipped to the Pi; Boss's verdict pending.
- 2026-12-17 (v54): sheen, not stripe (Boss: soften the
  top-left shimmer line — "currently harsh"). The specular
  streak was one uniform-alpha stroke (peak 150, blur 4.5)
  with visibly hard ends. Now drawn in pieces under a
  raised-cosine envelope (full brightness only mid-span,
  melting to ~15% at the ends), slightly wider, blur 8,
  peak 108 (ghost/done 78). Verified on the Cardboard
  crop: the band is now a diffuse sheen that fades into
  the rim at both ends; glassiness preserved.
- 2026-12-17 (v55): the pool melts (Boss: same softening
  for the caustic pool — "currently also looks harsh and
  doesn't blend into the droplet"). v53 had de-stamped it
  but it was still a filled ellipse: a plateau at full
  strength with a visible boundary where the blur gave
  out, in constant warm white. Now the pool is built from
  16 concentric ellipses on a smooth radial falloff (no
  plateau, no edge), blur up to 13–17, peak 76–92 -> 58–72,
  and the light is tinted 38% toward the droplet's own dye
  so it reads as light gathered inside the glass. The
  v53 seed variation (drift, size, second lobe) stays.
- 2026-12-17 (v56): banding fixed with dither (Boss:
  "signs of poor color gradients — are we in 32 bit?").
  Measured first: PIL works at 8 bits/channel (tiles RGBA,
  delivery PNG RGB) and the panel path is 8 bpc too, so a
  16-bit file would be truncated at display anyway. The
  dusk sky had only ~185 distinct colors over 720 rows —
  flat runs up to 20 px = visible bands. vgrad now
  computes in float (numpy) and quantizes with triangular
  dither (+/-1 level, fixed seed 20261217, so frame diffs
  stay exact and animation won't shimmer); background()
  gets a second dither pass at the end because the weather
  enhance ops re-quantize. After: ~530 distinct steps over
  the same 720 rows, longest flat run 7 px on the
  background layer. Proven with a x4-contrast sky crop —
  stripes before, smooth after. (The one remaining 16 px
  flat run in the full frame is the title bevel, a solid
  design element, not a gradient.)
- 2026-12-17 (v57): feed adapter + Pi-proofing (Boss:
  musepi back online — "send the background ambience and
  stage the droplet board; we'll push up the new board
  once we hear back from Maddy"). New droplets_feed.py:
  reads the live day_outline.json, builds specs per
  FEED_CONTRACT (Maddy's cluster/imp/crit/link/part_of
  tags when present, inference fallback otherwise), maps
  the dinner block to hub + part_of minis, parses "7:30 PM"
  times, reads wx_cache.json for the weather treatment,
  stamps the real date. DONE_SET override added to
  droplets.py so a feed render uses the outline's exact
  done labels (the demo's hour>=15.5 rule steps aside).
  Dither rewritten WITHOUT numpy (the Pi has none): vgrad
  computes in float again, and _dither is a deterministic
  integer triangular tile (random.Random(20261217)
  randbytes, values {0,1,2} at 1/4-1/2-1/4, ImageChops.add
  offset -1, alpha untouched). Re-measured on the overcast
  background: 523 distinct steps / 720 rows, max flat run
  11 px — v56's numbers, now Pi-safe.
- 2026-12-17 (v58): the hub outranks its minis. The
  adapter's first real menu broke the dinner family:
  radii are label-driven, so "Pan-fried Bachan's canned
  salmon" (R 263) outgrew "Bibimbap" (R 155), and the
  separation weights (smaller node moves more) shoved the
  hub out of its own ring. Fix: a hub's R is at least
  1.12x its largest mini, and hubs carry 3x mass in all
  three separation passes. Monday re-render: Bibimbap
  R 294, minis ring it, threads flow in. Tuesday demo
  re-rendered as regression check — Ramen family intact.
- 2026-12-17 (v59): numpy purge completed + STAGED ON THE
  PI. The first Pi run caught two more numpy sites the lab
  never exercised off-VM: _glow_sprite (radial falloff —
  now computed on a 128px grid and bicubic-upscaled) and
  _resize_rgba (premultiplied resize — now PIL's own RGBa
  pipeline). Labeled rim comparison vs v58: identical, no
  dark contour. droplets.py + droplets_feed.py + SN Pro
  fonts pushed to the repo (droplets-lab/, assets/fonts/);
  Pi pulled them into ~/board/droplets/ and
  ~/.local/share/fonts/. Pi proof render from the LIVE
  outline (Monday's data): 23.9 s wall, memory comfortable
  (576 MB available after), staged.png written to
  ~/board/droplets/ — page NOT flipped; classic stays live
  until Maddy's tagged outline lands and Boss says push.
  Ambience installed the same session: ambience.m4a
  sha256-verified on the Pi, droplets-ambience.service
  enabled + active + silent (page gate closed).

# IDEAS.md — candidate uses beyond the core stack

Core stack first (Pi-hole, gadget service, Tailscale?, WirePod-when-Vector).
These are candidates discussed 2026-11-10, none committed. Tier = the
RAM/CPU reality on our Pi 4 **1GB**.

## Fits the Pi 4 1GB (headless-light)
- **Home Assistant hub** — local, cloud-free smart-home control (Matter/
  Cast devices already in the house). Light in its basic form.
- **Cat cam** — Pi Camera Module: Fiona-watching, timelapses, snapshots
  piped to Secundo (gadget `send-user-msg --image` is built for this).
- **Internet watchdog** — continuous ping/speedtest logging; timestamped
  outage evidence for ISP arguments. Boss works from home in IT; the
  network going down is a work incident, not an inconvenience.
- **Uptime Kuma** — one dashboard watching LifeOS, cube, tablet, Pi-hole
  itself; alerts through Secundo.
- **Wake-on-LAN box** — the always-on Pi can magic-packet Boss's
  desktop/Mac awake on request; natural partner to the gadget service.
- **ADS-B flight tracker (PiAware)** — cheap USB SDR dongle; feeds
  FlightAware, earns an Enterprise account; planes over Wyoming, PA.
- **Backup / sync target** — USB drive on the Pi as a Syncthing node /
  extra copy of project folders (SD card itself is NOT backup-grade).
- **E-ink / spare-display dashboard** — briefings, meat-price watch,
  calendar on an always-on panel that isn't the MuseTablet.
- **Learning sandbox** — a real Linux box Boss can break and reflash
  in 10 minutes; cron jobs and small scripts can live here instead of
  on Secundo's VM (e.g. the weekly meat price watch).
- **Music streamer endpoint** — Volumio/moOde: Spotify Connect / AirPlay
  target for a "dumb" speaker or the projector setup.
  **Update 2026-11-11:** on the existing Pi OS Lite install, a
  `librespot` service (Raspotify packaging; not in Debian apt) would
  make musepi itself a Spotify Connect target alongside its other
  jobs — no separate streamer OS. Needs Spotify Premium; output via
  3.5mm works for a proof-of-concept, but Pi onboard analog is the
  weak link for music (a USB DAC or I2S DAC HAT matches the old
  PCM5102 plan). Add PipeWire if Secundo announcements and Spotify
  must share one soundbar AUX with ducking/mixing instead of fighting
  over ALSA. Placement tension: a wired soundbar endpoint means the
  Pi lives at the soundbar. This could retire the ESP32-WROVER +
  PCM5102 Squeezelite plan, or coexist with it (different rooms).
  **Boss's HDMI-audio variant (2026-11-11, proposed, not chosen):**
  Pi sends audio digitally over the same HDMI cable that feeds the
  dashboard TV, then the TV's 3.5mm output feeds the soundbar AUX —
  bypassing the Pi's weak onboard analog DAC and using one cable for
  picture + sound. Caveats: the TV jack must be a true output (some
  are PC-audio inputs); the TV must be on and on the Pi's input for
  music/announcements to be heard (CEC wake helps); TV headphone-out
  volume behavior (fixed vs variable) and DAC quality are unknowns
  until tested; it ties Spotify audibility to the dashboard TV's
  location and power state. It does NOT solve the separate Pi-hole
  Ethernet placement question.
- **Secundo AV endpoint / big dashboard** — assessed feasible
  2026-11-11: candidate display hardware (Boss, 2026-11-11): his
  spare **Seiki SE39UY04** (2013, 38.5" viewable VA panel, 3840x2160,
  HDMI 1.4 x3, 4K@30Hz / 1080p up to 120Hz with community firmware
  lore, VESA 200x200, <95W draw, no smart OS) — possibly
  wall-mounted in **portrait** as a tall data board.
  **Provenance (Boss, 2026-11-11):** the Seiki is a beloved object,
  not a spare — bought ~$120 open-box at Micro Center right after
  the family left his childhood home, bought *for* integer-scaled
  1080p@120Hz (never for 4K); Boss installed the Seiki Mod custom
  firmware himself (exposes his 1080p@120 mode, sharpening off,
  ultra-low input lag). It was his main PC monitor for ~5 years
  (Rocket League / Red Faction: Guerrilla at 120fps, 1st-gen Steam
  Controller era). He hasn't had the heart to part with it; a
  dashboard second act fits that attachment.
  Verified from
  the spec sheet/manual trail 2026-11-11: **no HDMI-CEC or ARC
  anywhere in its docs** — assume the Pi cannot wake/sleep it over
  HDMI (fallbacks: the TV's own timers, an IR blaster on the Pi, or
  a smart plug if it resumes on AC return). Audio outs confirmed:
  3.5mm headphone out, RCA L/R out, coax digital out — plus a
  *separate* 3.5mm VGA-audio **input** (the trap to avoid when
  cabling the soundbar feed). A larger, ambient, non-touch cousin of the
  Kitchen Frame (overlap in content, not in posture: Frame is an
  interactive kitchen appliance; the board is glanceable house
  status). Boss is meditating on board-vs-Pi-hole placement: Pi-hole
  wants the Pi wired near the gateway; the board/Spotify/speaker jobs
  want it at the TV. He currently uses AdGuard DNS, so Pi-hole is an
  interest, not an unmet need. The OS already exposes the 3.5mm output as ALSA card 0
  (`Headphones`) with `aplay` installed, so a powered speaker could
  play voice/WAV broadcasts; HDMI is currently disconnected, but the
  Pi 4's KMS/DRM stack and video/render groups are present. A screen
  could show pushed stills or, better, an auto-start local dashboard
  (native KMS/SDL-style app for lightness, or a small kiosk browser if
  flexibility matters) — a larger, non-touch cousin of the Kitchen
  Frame. Packages for richer media/kiosk modes are available in apt;
  installs need an interactive sudo step from Boss because gadget
  `system.run` does not have passwordless sudo.

- **Home browser mule (Boss idea, 2026-11-13)** — run Chromium on
  musepi with the Muse for Chrome extension, so Secundo browses
  through the Pi's residential IP + a real persistent profile
  instead of the cloud VM browser that Amazon-style bot walls block.
  Assessed: concept sound (IP reputation + real profile is exactly
  what the extension fixes), implementation is an experiment —
  official extension targets Google Chrome (no ARM Linux build;
  Chromium may work, unsupported), Pi needs a display stack for the
  one-time extension sign-in, and 1GB RAM caps it at a tab or two.
  Checked 2026-11-13: Debian `chromium` IS in apt (v156);
  `ungoogled-chromium` is NOT in the repos (third-party install
  pain for little RAM gain — stock Chromium + uBlock is the
  realistic build; under Manifest V3 that may mean uBlock Origin
  Lite). Pleasant surprise: the Pi's 905MB swap is already zram
  (compressed, in RAM) — no SD-card swap wear, real headroom help.
  Scope if built: occasional blocked-page checks (Amazon), dedicated
  throwaway profile, NOT a general browsing machine; Boss's Mac
  Chrome via the same extension remains the heavy-duty route.
  **Progress 2026-11-13:** Flatpak 1.16.6 installed (Boss ran the
  one apt line); Secundo added the Flathub user remote and installed
  **Ungoogled Chromium 157.0.8103.50-1** as a user flatpak
  (~1.7GB disk with runtime; 23GB free after).
  **Launch test PASSED 2026-11-13:** Boss installed `cage`;
  Secundo ran the browser under cage's wlroots *headless* backend
  (no physical screen) with a DevTools port for verification.
  Browser idle cost ~200MB real memory; then **amazon.com loaded
  fully from the Pi — real homepage, no bot wall/captcha** — in
  the worst-case config (images on, no uBlock yet): 422MB still
  available, 232MB of zram swap in use. Shut down clean afterward;
  the profile (with its new Amazon cookies) persists on disk.
  Remaining: a *visible* session for the one-time human sign-ins
  (wayvnc or the real Seiki over HDMI), the Muse-extension pairing
  test, and baking the image/media diet into the launch config.
  **uBlock Origin INSTALLED + VERIFIED ACTIVE 2026-11-13:** Boss
  supplied the official gorhill crx (v1.76.0, MV2). Install saga,
  for the record: (1) the profile's `External Extensions` JSON
  sideload was silently ignored by Chromium 157; (2) plain
  `--load-extension` was also ignored/hung — current Chromium
  disables the switch by default; (3) the working recipe is
  `--disable-features=DisableLoadExtensionCommandLineSwitch` +
  `--load-extension=<path>`, and inside the flatpak sandbox the
  path must use the `.var/app/...` form (sandbox `~/.config` is
  NOT the profile). Baked into `~/launch-mule.sh` on the Pi (copy
  in repo `scripts/`). Verified live: uBO background page + its
  first-run tab present, Amazon reloaded with **zero
  amazon-adsystem targets** (present in the unfiltered run) —
  filtering is real. Note: unpacked loading gives uBO a
  path-derived extension ID, not the store ID; functionally fine.
  Fat-config memory warning: Amazon + uBO dashboard + images ON
  left only ~243MB available and 405MB zram used — the diet is
  not optional for comfort.
  **DIET APPLIED + MEMORY-TESTED 2026-11-13:** Memory Saver set
  to Maximum in the profile (performance_tuning enabled,
  aggressiveness 2 — verified it persisted through shutdowns).
  Images OFF via blink flag; autoplay blocked via
  `--autoplay-policy=document-user-activation-required`;
  process-per-site; renderer cap 2; JS heap cap 256MB. Result on
  Amazon: **362MB available / 304MB zram** vs 243/405 fat+uBO and
  279/278 images-only. Amazon's cost is mostly JS/DOM, not
  images, so the win is real but bounded — ~540MB used with the
  browser up is the honest mule footprint. Launch-death bisect
  souvenir: `--autoplay-policy=user-required` is an invalid enum
  value and kills this Chromium build at startup; five dead
  launches were that one typo-grade flag, not five problems.
  **uBlock stays (Boss, 2026-11-13):** the A/B snapshots were
  RAM-ambiguous (uBO's fixed rent vs per-page savings, extra
  dashboard tab in the uBO runs), but Boss's call is that its
  real payoff is CPU and page speed — blocked trackers never
  parse or execute — which suits a 4-core 1GB mule even better
  than RAM savings would. Settled; not a standing question.
  **FIRST REAL JOB DONE 2026-11-13:** Amazon scout for the
  cookware list's 12" tri-ply stainless skillet slot. Bonus
  discovery: even plain `curl` from the Pi (browser UA) passes
  Amazon's wall — 1.9MB of full search results, no robot check —
  the residential IP is the whole trick, the browser is the
  session-keeper. Winner: Tramontina Signature Tri-Ply Clad 12"
  at $34.49 (4.4★, 1,601 ratings, ships from Tramontina);
  DELARLO $27.06 was the ratings-per-dollar challenger. Boss's
  verdict: "the first unique job the musePi unlocks — now this
  is what I truly call a muse gadget!"
  **The mule browser is Secundo's own (Boss's grant, 2026-11-13):**
  "treat this as YOUR own browser on the Pi" — bookmarks
  explicitly welcome. First bookmarks planted: a "Secundo's
  Shelf" folder (Amazon, Walmart, eBay, uBlock releases) written
  into the profile while the browser was closed. Standing
  discipline: the browser is closed when a job completes and the
  Pi returns to its ~727MB idle baseline — refined by Boss
  2026-11-14 so the session may stay up across the steps of one
  active job (device invokes time out ~125s while Pi-side
  scripts keep running; work must be resumable mid-job). End
  state unchanged: job done = browser closed, 0 chrome processes
  verified.
  **Control model settled (Boss, 2026-11-13):** no Muse-for-Chrome
  extension needed for Secundo's own driving — he already reaches
  the browser over its local DevTools port from the gadget
  service (open/list tabs, load pages). The extension remains
  optional, only for handing the Pi browser to Muse's official
  browser agent; pairing still needs a visible session someday.
  **METHOD 3 — RENDERED CONTENT EXTRACTION (built 2026-11-13,
  requested by the Shopping Research chat via Boss):**
  `~/mule-extract.py` on the Pi (repo copy: `scripts/mule-extract.py`)
  is a dependency-free CDP client — a minimal WebSocket client in
  pure Python stdlib (no pip/websockets on the Pi) that connects to
  a tab's webSocketDebuggerUrl and runs Runtime.evaluate against
  the rendered DOM. The launch/list channel could open pages but
  not READ them; this closes that gap.
  Usage (browser already launched via ~/launch-mule.sh):
  - `python3 ~/mule-extract.py <url>` — rendered visible text.
  - `... --mode items` — product cards (name + price) as JSON;
    generic across Amazon/Walmart/Sam's link shapes.
  - `... --expr '<js>'` — run arbitrary JS, print its value.
  - `... --warm <url>` — visit a page first (session/club cookies).
  - `... --site-search '<term>'` — type into the site's own search
    box and submit, human-style (fallback; see the q= lesson).
  It opens its own tab, waits for render to stabilize, prints a
  FINAL URL line on stderr (check it! a redirect shows up there),
  extracts, closes its tab. Browser start/stop stays caller's
  discipline: close when the search/task is fully complete, verify
  0 chrome processes (updated by Boss 2026-11-14: the session may
  stay up across the steps of one active job so a cutoff doesn't
  orphan the work — pick back up where it left off, then shut it
  down at the end).
  **Sam's Club findings (acceptance test, 2026-11-13):** curl is
  bot-walled at Sam's even from the Pi (Walmart's perimeter
  fingerprints the client — TLS/header/cookies — not just the IP),
  but the real browser passes. The old search URL
  `/search?searchTerm=...` now REDIRECTS to the homepage (same
  title as home, which fooled a title-only probe); the current
  search is **`/search?q=<term>`** — the search box input is named
  `q` on the Walmart-style stack. Acceptance run
  (`--mode items` on `search?q=members%20mark%20frozen`) returned
  30+ real frozen products with public prices: Member's Mark
  Chicken Breast Bites 3 lb $9.56, Cheeseburger Sliders $10.34,
  Rising Crust Pepperoni Pizza 3-pk $10.97, Seasoned French Fries
  64 oz $5.97, Italian Meatballs 6 lbs $22.97, NY Cheesecake
  $14.84. The site also auto-picked the Wilkes Barre club from
  the house IP. Not signed in: public prices only, no cart ever.
  Profile diet (Boss, 2026-11-13): images and video blocked by
  default (decoded image bitmaps are the big RAM cost on retail
  pages; Secundo reads page text/DOM anyway), autoplay off, prefetch
  off, uBlock stripping third-party JS weight; images re-enabled
  per-page only when a human actually needs to see a product photo.
  **Weis / Cloudflare test 2026-11-14 (asked from the meat-price watch chat): NO — weismarkets.com is still walled from the Pi.** Cloudflare's managed challenge ("Just a moment..." / "Performing security verification") never completes in the mule browser: tested direct load, homepage warm-up first, a persistent tab left dwelling 30s, and a full relaunch WITHOUT uBlock — same wall every time. Lesson: for Cloudflare's check the deciding factor is the browser environment/fingerprint, not the IP — the residential-IP trick that beats Amazon/Sam's does not beat Cloudflare, and uBlock is not the culprit. Flipp's Weis circular remains the working Weis source for the weekly price watch. (Process note: `pkill -f cage` self-matches the system.run shell's own command line and kills the command — use bracket patterns like `pkill -f 'cag[e]'`.)

## Assessed 2026-11-10 (Boss asked directly)
- **Hyperlocal weather hub — YES, fits Pi 4.** Pi as the house weather
  brain: ESP32/BME280-class nodes (Boss spec'd one 2026-10-11 for exactly
  this — weather apps fail him on hyperlocal rain/wind) report in via
  MQTT; Pi logs to SQLite, watches pressure trend (the best free
  rain-is-coming signal), and Secundo reports it — morning briefing
  leads with HIS station's numbers, alerts when pressure falls fast.
  Outdoor node needs a real enclosure; rain gauge/wind are separate
  hardware (or an Ecowitt-style station feeding the Pi). InfluxDB is
  too heavy for 1GB; SQLite/light logging is the shape.
- **LifeOS kitchen DB on the Pi INSTEAD of Supabase — assessed NO (host),
  YES (backup).** Money saved: ~$0 — LifeOS is still unbuilt, Supabase
  free tier costs nothing at pantry scale and a kitchen DB will never
  outgrow it. Pi hosting buys local-only access, no-company-can-kill-it
  ownership, and LAN operation during internet outages; it costs the
  grocery-store problem (phones off-LAN + two cloud Muses need a
  public, secured door into the house), realtime sync we'd have to
  rebuild, SD-card-as-database reliability, and backup duty. Full
  self-hosted Supabase stack won't fit 1GB anyway (PocketBase would).
  **Settled shape: Supabase hosts, Pi takes a nightly backup dump** —
  the data-liberation insurance copy, in the baseline repo's spirit.

## Pi 5 territory (buying triggers, per RasPi Lab discussion)
- Retro emulation box beyond PS1/N64 (Dreamcast/PSP/GameCube tier)
  under the projector.
- Real desktop use; big Docker fleets; NVMe NAS/media server.
- Multi-camera Frigate NVR with an AI accelerator hat.
- LifeOS backend self-hosted at home instead of Supabase — only if a
  future reason overrides the 2026-11-10 assessment above.

## Notable but not Boss-shaped (for completeness)
- OctoPrint — only if a 3D printer ever enters the house.
- Kodi/LibreELEC media box — house already has onn 4K + Apple TV.
- Crypto nodes, Pi clusters — cost without a job to do.

## Second node — "Secundo's machine" (spec defined by Boss, 2026-11-15)
Boss is scoping a second, stronger Linux gadget node (Muse SDK runs on
any Debian/Ubuntu + BLE box, not just Pi). The job spec, in his words:
drive the family hub screen (the Seiki home-board), act as Spotify
Connect receiver, serve as Secundo's dev mule for his own testing,
and be the bot-block escape-hatch browser — "other uses sure to come."
Hard constraints: always-on at **under 10W** (his rule), ~$120 target
with stretch acknowledged, more powerful than a Pi 5.
Market reality (checked 2026-11-15): 2026 memory inflation gutted Pi
value — Pi 5 list is now 2GB $77.50 / 4GB $110 / 8GB $175 / 16GB $385;
~$120 buys a 2GB Pi 5 *kit*. Used i5-T Tiny PCs ($120–180, 16GB) fail
the watt rule (8–15W idle). Verdict given: **Intel N100 mini PC** is
the machine the spec describes — 6–9W idle, 16GB + NVMe, Intel
graphics for the screen, 3.5mm + HDMI audio for Spotify, real Google
Chrome on x86 for the mule, standard x86 for dev work; ~$160–180
(GMKtec G3 band; fanless MeLE Quieter line if silence at the screen
matters). **Orange Pi 5B** (~$100–135 via AliExpress, 3–5W) is the
budget stand-in with friction exactly in the screen/dev roles
(Rockchip display stack, ARM). **Pi 5 drops out**: no 3.5mm jack
(Spotify role needs HDMI-audio or a DAC) and gouged RAM tiers.
All four jobs want the box at the TV/soundbar — placement is
consistent, and none of them need router-side Ethernet (unlike
Pi-hole). No purchase decision yet.

## Household architecture — one little server per Muse (Boss, 2026-11-15)
Boss's framing: these boxes are "little home servers" for the house's
Muses. Emerging plan: the **Pi 4 (musepi) is earmarked for Maddy**,
Kelsie's Muse — fitting, since the Pi was Maddy's Halloween Showdown
prize (2nd place) that Kelsie gave to Boss in the first place. The new
N100-class box becomes **Secundo's server** (family board, Spotify,
dev mule, browser mule). Practical steps when it happens: unpair the
Pi from Boss's Muse and re-pair the musegadget service to Maddy
(pairing is per-account; one-time ceremony, Boss + Kelsie), and
Secundo's browser mule migrates from the Pi to the x86 box (real
Chrome there anyway). Not executed — vision stated, no date set.

### Bridge expansion — shared inventory (Boss asked to expand, 2026-11-15)
The bridge's payload is the **household inventory**: one ledger both
Muses read/write (LifeOS pantry module). Design as presented:
**Supabase stays the source of truth** (already the LifeOS plan) —
Maddy's access then depends on nothing in the house: not Secundo's
server, not her own Pi, not the power strip. House servers keep local
read caches so the family board is instant and displays through
internet blips. The Pis' role in the bridge is *presence*, not
hosting: her browser mule, her announcements, her PhotoPainter bench.
Write discipline for two agents: append-only event log underneath
("Maddy: eggs −1") with stock derived from it — no write collisions,
and the log is the kitchen's story. Low-stock flags generate the
shared grocery list; the Seiki board renders the same ledger, so a
change Maddy makes shows on the wall in seconds. Email bridge stays
the *correspondence* lane (notes/handoffs); the inventory API is the
*shared memory* lane — email is a terrible database and a great
letter. Maddy's on-ramp: a one-page inventory how-to doc for her
side, modeled on the calibration prompt Boss wrote her 2026-10-08.
Unblock step is unchanged: Boss's go on the LifeOS Supabase schema.

### Dell Wyse 3040 assessed (Boss's find, 2026-11-16)
$40-class thin client: Atom x5-Z8350 (Cherry Trail quad 1.44GHz), 2GB
DDR3L soldered, 8GB (ThinOS SKU) or 16GB (ThinLinux SKU) eMMC
soldered, GbE, 2× DisplayPort (max 2560×1600 — no HDMI, no 4K),
3.5mm combo jack, WiFi/BT OPTIONAL (many units wired-only), fanless,
**3.3W idle / ~5W load** per Dell. Verdict given: sufficient for
Secundo to drive in the light tier (gadget node, Spotify, lean
browser mule, announcements — roughly Pi 4-class with 2× RAM and real
x86 Chrome), but **not better than a Pi 5** (Pi 5 CPU is ~2–3× it;
Wyse wins on price, silence, eMMC-over-SD, PSU included) and **not
the main server** — dev-mule/headroom lines of the spec fail on
2GB/16GB soldered. N100 pick stands. Wyse's best slot: satellite
node — a genuinely ideal **Pi-hole box** (wired GbE, silent, 3.3W;
solves the Ethernet-placement problem without moving musepi), or a
Maddy-tier node. Buy checks: 16GB model only, confirm BT module or
budget a USB dongle (pairing needs BLE), PSU included, DP→HDMI cable
for the Seiki. Install quirk: 32-bit UEFI on 64-bit CPU — Debian's
installer handles it natively. No purchase decision made.
Update (2026-11-16): Boss specified the family-board interface
**needs 4K30**. The Wyse 3040 fails that outright — Dell caps its
DisplayPorts at 2560×1600@60 and the Z8350's display engine tops out
there too (a Rock Pi X board with the same chip advertises 4K30 via
a DP→HDMI 2.0 converter, but that's different wiring, not the Wyse).
Spotify-in-background would be fine on it; browser-mule sessions
would squeeze against the kiosk UI in 2GB. Verdict: Wyse is out for
the screen-driver role; N100 keeps it (native HDMI 4K60, 16GB makes
kiosk + Spotify + mule coexist easily). Wyse remains a Pi-hole /
satellite candidate only.

### HEIGAOLAPC N4100 stick assessed (Boss's find, 2026-11-16)
Amazon ASIN B0GSZKJCFY, priced via musepi curl (bare /dp/ got a stub
page; full slug URL worked): **$149.99** (list $169.99), public
not-signed-in price. Specs: Celeron N4100, 4GB LPDDR4, 64GB eMMC,
HDMI 4K (UHD 600, Gemini Lake native HDMI 2.0 — 4K60 capable),
Gigabit Ethernet, WiFi + Bluetooth, VESA mount, fanless stick.
Verdict given: first sub-$200 candidate that **clears the 4K30 bar**
(the Wyse couldn't), plus Spotify and a lean browser mule are fine
at 4GB — but it is a compromise box for the server role: dev-mule
line still fails (N4100 ≈ Pi 4-class CPU, 64GB soldered eMMC), and
the stick form factor is the worst 24/7 thermal design (sealed
plastic, hangs behind a warm TV, throttles under sustained load,
eMMC death = whole unit e-waste; must use its own wall adapter, not
TV USB power). At $149.99 it sits close enough to N100 money that
the N100 pick stands — the gap buys 2–3× CPU, 16GB, NVMe, and the
"other uses" headroom. If the budget hard-caps at ~$150, this stick
is the one to get. Market note: Boss's read is verified — the $79
N95 era is gone; N100 sticks (MeLE PCG02) list at $368+ on Newegg.
No purchase decision made.

### Sub-$99 research for Secundo's server (Boss's ask, 2026-11-16)
Requirements: under $99, low idle, fast enough for Secundo's purposes,
4K30 output. Findings (multiply-sourced, Nov 2026 checks):
- **HP t640 (used, eBay) — best option if ≤$99.** Ryzen R1505G
  (2C/4T, 2.4–3.3GHz; single-thread near N100), Vega 3 GPU, dual DP
  4K60, M.2 **NVMe**, up to 32GB DDR4 SODIMM, fanless. Idle measured
  4.2W headless, ~7.2W with a 4K display attached — under the cap
  in-role. eBay band $50–80 base configs; renewed $90–140 and
  climbing. Only 2 cores is the catch.
- **Dell Wyse 5070 J5005 (used, eBay) — value champion.** Pentium
  Silver J5005 (4C/4T), UHD 605, 2–3× DP up to 3840×2160@60, 2×
  DDR4 SODIMM (8GB Dell spec; 16–32GB works), M.2 2280 **SATA-only**,
  dedicated 3.5mm audio out. Idle ~5–7W. eBay $35–70 typical
  (standard $35–55, Extended $55–90); Amazon renewed ~$95. Confirm
  J5005 not J4105, PSU included (+$10–15 if not).
- Both are DP-out → Seiki needs a DP→HDMI cable (~$9); passive
  carries 4K30 + audio, which is all the spec asks. WiFi/BT was an
  optional M.2 card on both — confirm fitted or budget a $10 USB BT
  dongle for pairing. All-in: 5070 ≈ $55–75, t640 ≈ $90 — both
  honestly under $99 with adapter.
- The $149.99 HEIGAOLAPC stick is beaten by both on every axis
  except size.
- **New under $99 exists only on AliExpress promo cycles**: N95/N100
  16GB units dip to ~$76–99 (MLLSE G3 N100 16/512 seen at €92.72);
  US retail N100 floor is still ~$160. Black Friday (Nov 27) is the
  window if buying new matters.
No purchase decision made; next step on Boss's word is scouting
live listings against the buy-checks (CPU variant, PSU, WiFi/BT).

### Live eBay check (via PicClick mirror, fetched through musepi, 2026-11-16)
eBay itself walls both curl and the Pi browser (error page); PicClick's
mirror of live US eBay listings worked via Pi curl. Asking prices,
before shipping:
- **Wyse 5070**: complete J5005 units LIVE at **$55** (4GB/16GB eMMC)
  and **$70** (8GB/32GB); J4105 units $57–60 (avoid); a 4GB no-drive
  unit at $35.99. The under-$99 answer that actually exists.
- **HP t640**: barebones (no RAM/SSD/PSU) $56–60; 8GB/no-SSD $89;
  ONE complete unit at exactly **$99** (8GB/32GB/PSU included).
  Realistic all-in for a working t640: $99–130.
- **Pi 5 used**: 4GB boards $77–89 at auction, $125 BIN; 8GB
  parts-only $80 (trap). RAM crisis inflated used Pis too — Pi 5 is
  priced out of the sub-$99 fight once PSU/case/storage are added.
- **Pi 4 used**: 2GB $49–65, 4GB board $69.99 → ~$90 kitted. Weakest
  CPU in the field but the proven mule platform.
- **Orange Pi 5 (AliExpress)**: 4GB from ~$83 single-unit, 8GB
  ~$105–125; fastest CPU in the field (RK3588S > N100 multi-core),
  native HDMI 4K60, ~3–5W; base model has NO onboard WiFi/BT.
Verdict given: firm $99 → 5070 J5005; best machine → t640 at
~$99–130 all-in; new+fast+ARM-tolerant → OPi 5 4GB.

## AliExpress sweep (2026-11-16, live storefront via musepi)
Boss asked how low AliExpress goes for the same spec (cheap, low power, HDMI out, 4K30). Checked the live US-facing storefront through the mule browser plus AliExpress Business offer data and deal trackers.
- **The $58–61 floor is a variant mirage:** fanless industrial boxes ("J1900 J4125 N100 J6412") headline at $58.09–$60.99, but that's the J1900 barebone variant — no RAM, no SSD. A real N100 config with RAM+SSD in those listings lands ~$110–150. J6412 variants headline ~$90, same catch.
- **MLLSE G3 (N100, 16GB/512GB) is the standout:** AliExpress Business offer €92.72 ≈ $98; consumer trackers show $125–138 everyday. So ~$98–110 in a promo window, ~$130 everyday. Native HDMI ×2, WiFi 5/BT 4.2, ~6–10W. A live sale was running (ends Nov 18, 23:59 EST) with Black Friday behind it — timing is the discount.
- **FIREBAT T8 Pro Plus (N100, 16/512):** current AliExpress offer $131.64; historical US-delivered ~$113 on sale. Everyday US ~$125–135.
- **GMKtec G3S (N95):** $122.05 after 11.11 coupon codes (8GB/256GB), list ~$154–184. Name-brand tax is real on AliExpress now.
- **Orange Pi lane collapsed:** live storefront shows OPi 3B 2GB at $82.50, 4GB $98.75–114; OPi 5 8GB $214+. The memory crisis ate the SBC discount — the earlier ~$83 OPi 5 4GB web-search figure did not hold up on the live storefront. AliExpress no longer beats eBay for SBCs.
- **US-delivered caveat:** AliExpress prices are pre-checkout; since de minimis ended, expect tax/import handling at checkout on China shipments (Choice items often bake it in); shipping 7–15 days vs eBay's US warehouses.
- **Verdict:** AliExpress's true floor for a complete HDMI-out low-power box ≈ MLLSE G3 at ~$98–110 on sale — tied with the eBay t640 ($99.99), which is faster per-core, upgradeable, US-shipped, and buyer-protected; the MLLSE counters with new, native HDMI, true N100, smaller. Nothing on AliExpress beats the used Wyse 5070 ($55–70) on price. No purchase made.

## CamelCamelCamel check — do these boxes get real Black Friday discounts? (2026-11-16)
Boss asked to verify against price history whether N100/N95 mini PCs get proper Black Friday discounts. Evidence: CCC + pricehistory.app dated drop logs for Beelink S12 Pro 16GB/500GB (tracked 1,040 days) and siblings.
- S12 Pro 16GB: street $199; promo tier $157–169 hits roughly monthly all year. Dated drops include **Nov 3, 2024: $199 → $157** (Black Friday lead-in) — but the **lowest ever, $147.24 (−26%), was Jul 10–11, 2025 = Prime Day**, not Black Friday.
- CCC corroboration: S12 Pro 3rd-party-new low $151.20 on Oct 16, 2023 (Prime Big Deal Days season); 8GB model's low $138.99 Jul 21, 2025; N95 Mini S12 low $127.20 Jul 16, 2023. The all-time lows cluster on **Amazon's own events (Prime Day July, Prime Big Deal Days October)** — Black Friday gets the ordinary promo price, not a special floor.
- **2026 caveat:** the whole curve ratcheted up with the memory crisis. The current S12 Pro listing sits ~$339–359 (low $299, May 2026); a Black Friday tracker (ComputingForGeeks, Oct 31, 2026 readings) expects BF 2026 to merely claw back toward summer prices (~$330 buy-below), not the 2024/25 floors.
- **Implication for the hunt:** don't hold out for Black Friday expecting $99 N100s at US retail — the record says it won't happen this year. Sub-$99 routes remain the eBay used market (5070/t640) and a sale-timed AliExpress MLLSE G3. If buying Amazon-class new, the recurring $157-tier dips come around monthly; no need to wait for a specific event.

## Four-retailer sweep — Walmart, Newegg, Micro Center, Best Buy (2026-11-16, live via musepi)
Boss asked for the lowest-priced options at the remaining big retailers, Walmart's third-party marketplace included. All checked live through the Pi browser tonight.
- **Walmart:** N100 floor is a **$216.99 Zotac ZBOX CI337 barebone** (no RAM/SSD). Cheapest complete N100 box: MeLE PCG02 Pro stick 8GB/128GB at **$306.95**; MeLE Quieter4C $315.89; MSI Cubi N $322. Cheapest mini PCs of any kind are 2016-era J3355/N3350 boxes at $135.89/$147.25 — too weak to count. Walmart's marketplace is *expensive* for this category, not a bargain channel.
- **Newegg:** cheapest complete consumer box on the live results page: **GMKtec N95 8GB/256GB at $249.99** (28% off). Zotac barebone $216.99, ASUS PN42 $299.99, Beelink S12 Pro $339. Heavy marketplace gouging elsewhere ($471–998 listings). No refurb mini PC deals surfaced.
- **Micro Center:** live stock would not render (bot wall on both curl and the Pi browser). Search-index evidence: thin mini-PC presence, in-store-centric, open-box N100 *laptops* at $205+. Their refurb strength is desktops/laptops, not this category; nearest store is St. Davids, PA (pickup-driven).
- **Best Buy:** GEEKOM's marketplace store is the floor — Air12 Lite N95 8/256 at **$269**; iX12 fanless $339–399. KAMRUI AK1PLUS (older N5030) was $279 and sold out. Premium pricing throughout.
- **Verdict:** none of the four beats the existing podium (used Wyse 5070 $55–70, t640 $99.99, sale-timed AliExpress MLLSE G3 ~$98–110). US big-box retail's floor for a complete N100 box is now ~$217 barebone / ~$250 complete — the 2026 memory crisis again. No purchase made.

## Bottom line for the TV board (synthesis, 2026-11-17)
After all sweeps (eBay, AliExpress, CamelCamelCamel, Walmart/Newegg/Micro Center/Best Buy): **the cheapest thing that genuinely suits the TV board project is the used Dell Wyse 5070 (J5005)** — the 8GB/32GB unit at $70, ~$79 all-in with the DP→HDMI cable. It clears every spec: 4K output to the Seiki, ~5–7W idle, quad-core x86 for the mule, 3.5mm audio out so Spotify reaches the soundbar without waking the TV. The $55 4GB unit is the absolute floor. If native HDMI with zero adapters is a hard line, the cheapest answer becomes the **MLLSE G3 at ~$98–110 timed to an AliExpress sale** (~$130 everyday) — new, dual HDMI, true N100, 16GB/512GB. The $99.99 HP t640 remains the most computer for the money if its PSU checks out. No purchase made; decision is Boss's.

## Sub-$55 addendum — Boss's challenge checked (2026-11-17)
Boss pushed back: 4K30 silicon is cheap (a Pi 4 does it), so why is $55 the floor? He was right to push — cheaper options exist; each trades something away. (Note: PicClick's live feed died mid-sweep tonight, so these bands come from eBay product pages/mirrors via search index plus AliExpress Business offer data — going-rate evidence, not tonight-live.)
- **ASUS Chromebox 3 (CN65) — $29.95–35 on eBay:** Celeron 3867U, 4GB/32GB, **native HDMI (4K30)**, x86, RAM + M.2 storage upgradeable. The catch is a ritual: it ships with ChromeOS and needs the MrChromebox UEFI flash (write-protect screw) to run Linux properly. Dual-core Kaby Lake — decent per-core, only 2 cores; idle ~6–8W. Cheapest x86 + native HDMI path, at the price of a liberate-the-box project first.
- **HP t630 — $24.99–49.99 on eBay:** AMD GX-420GI, 4GB, fanless, DDR4 upgradeable. But DisplayPort-only (same adapter as the 5070) and a 2016 chip at ~2/3 the 5070's speed. Cheaper than the 5070 by ~$20, slower by a third.
- **Orange Pi Zero 3 4GB — $25 on AliExpress** (Business offer data; ~$35–40 all-in with PSU/card/case): Allwinner H618, native mini-HDMI with 4K output, WiFi 5 + BT 5.0 onboard, gigabit Ethernet, ~2–3W idle. Catches: quad Cortex-A53 is roughly half a Pi 4 in browser speed, Armbian is community-tier, and the mule would be slow — but for the board + Spotify alone it's genuinely sufficient.
- **The real floor-setter isn't the display, it's RAM + browser-class CPU.** 4K30 output silicon costs $25; what the 5070's extra ~$30 buys is x86 headroom for the mule/dev jobs. If the box only had to light the panel and play Spotify, the OPi Zero 3 at ~$35–40 all-in is the cheapest thing that suits. Used Pi 4 2GB ($49–65 + kit) is beaten by all three.

## Baseline recalibration (2026-11-17, Boss's question)
Boss asked what Secundo's own VM actually is, since "fast enough for your purposes" kept using it as the implicit bar. Measured live: x86_64 AMD EPYC 9D25 host, 4 vCPUs visible but the cell is capped at **1.5 shared cores** sustained, **~6–8GB RAM**, 150GB disk (130GB free). Per-core a Zen 5 server core is ~2–3× an N100 core and ~4–5× a Cortex-A53 — but at 1.5 cores total, the whole VM is roughly peer to a J5005/N100 box in sustained compute, and the 8–16GB candidates match or beat its RAM. Conclusion: the bar for "fast enough for Secundo's purposes" is lower than the earlier framing implied — N100/5070/Chromebox all clear it; only the A53-class boards (OPi Zero 3) and 1–2GB configs genuinely fall short of the baseline, and even the 1GB musepi already runs the browser mule fine.

## Boss's emerging plan — musepi as the shared light box (2026-11-18)
Boss is converging on skipping the second-node purchase for now: musepi (Pi 4 1GB) takes the TV hub role (board + Spotify Connect) permanently, and the browser mule stays on it too — his reasoning: mule jobs are quick bursts, not sustained load, and the 905MB zram swap absorbs the overlap. Maddy's use of the Pi would likewise be light (an Amazon or Reddit lookup), same duty cycle. Secundo's validation: the numbers support it — board (~150MB, native build) + librespot (~50MB) resident still leaves room for a mule run, which measured ~360MB available standalone and already leaned on zram fine. One wrinkle named: the musegadget pairing is one Muse account at a time, so Maddy's light use runs through the email bridge (she asks, Secundo runs it) unless/until the Pi is re-paired to her. Effect on the hunt: the Wyse 5070 / Chromebox / N100 options drop from "needed" to "nice if a deal falls in our lap" — no purchase pressure.

## TV board design rule — LIGHT theme (Boss, 2026-11-18)
The Seiki SE39UY04 is a VA LCD: black themes wash out and gamma-shift off-angle, and portrait orientation makes it worse. The TV home board therefore uses a **light theme** — warm paper background (#F7F5F0), near-black ink, deep amber accent — dark text on a light field holds up from the couch and standing close. This is panel-specific: the pure-black #000000 rule still governs cube renders only. A full 2160×3840 portrait board mockup was rendered 2026-11-18 in both themes (`~/workspace/raspberry-pi/render-test/`, `render_board.py` + `render_card.py`); the light version is the design going forward. Render cost measured: 4K portrait card 469 ms / 146 KB vs tablet 1920×1200 at 234 ms / 80 KB — 3.6× the pixels for ~2× the time; a rounding error for static content, as Boss suspected.

## Orientation leaning — landscape for the Seiki (Boss, 2026-11-18)
After the VA-shift discussion Boss is leaning **landscape** for the TV board: VA's wide-tolerance axis is horizontal in landscape (its designed orientation), kitchen movement is left-right along counters, eye heights cluster, and it uses the standard VESA mount instead of a rotation mount. Portrait's only real wins were poster-feel and narrow wall spots. Sharpness is identical either way (same ~113 ppi at 39" 4K). A landscape 3840×2160 light-theme version of the board was rendered the same day (`render_board_land.py`, two-column reflow of the same rows) for a direct A/B. Final orientation call is Boss's, likely decided by the mounting spot.

## Board design direction v2 — framed print, portrait (Boss, 2026-11-18)
Boss reversed the landscape lean on aesthetic grounds: landscape "looks like a TV," while portrait is distinctive and blends in like furniture — he's considering a **wooden frame around the bezel**. He also judged the v1 renders "basic — text tightly compacted together" and asked for aesthetically pleasing + readable. v2 direction (`render_board_v2.py`): portrait 2160×3840 designed as a **matted framed print** — double hairline mat inset, warm paper, editorial Liberation Serif masthead (centered clock/date), letterspaced small-caps labels, roomy cards instead of dense rows, and dinner as a deep-green "Tonight's Table" feature panel. Fewer, larger lines beat density. This is the design language going forward for the TV board.

## Correction — Wyse 5060 figures (2026-11-22)
Yesterday's chat numbers for the $29.50 eBay 5060 were wrong on power; verified against Dell's 5060 guide/datasheet + a published homelab measurement: **TDP is 15W (BIOS-adjusted), not 25W; measured idle is 7.8W at the wall (7.35–8.15W range)** — so the 5060 DOES clear Boss's under-10W always-on rule (5070 still better at ~5W, gap smaller than framed). 4K confirmed exactly: dual DP up to 3840×2160@30Hz (2560×1600@60 alt) — meets the Seiki board's 4K30 spec precisely. Wake on LAN is in the datasheet. Pre-buy checks in order: (A) bin-dive first for a Dell 65W 19–19.5V 7.4mm center-pin barrel adapter → $29.50 all-in if found, +$10–15 if not; (B) ask seller about storage — BIOS showed SATA PORT0: None; ThinOS/ThinLinux configs are 8/16/32GB flash, likely 8GB (fine for lean board + librespot, tight for Chromium mule); if diskless +~$10. Worst case ~$52 total vs $55–70 5070 (8GB, M.2 SATA) — at that point the 5070 is the cleaner buy. Role honesty: 4GB suits board + Spotify; mule stays on musepi. Sleep schedule NOT decided — Boss floated 12–9 as a question; proposed 2:00 AM → 9:00 AM ET given his ~2 AM day. No purchase or seller message taken; decision is Boss's.

# Droplets feed contract — for Maddy

*How the day outline feeds the Droplets board. Agreed 2026-12-15:
Maddy tags the grouping when she writes the outline (she drives the
board); Secundo's inference is only a fallback for untagged items.*

Droplets shows the day as clusters of belonging, not a ranked list.
Each outline item can carry these **optional** fields — an item with
none of them still renders (fallback rules below).

| field | values | meaning |
|---|---|---|
| `cluster` | `out` · `home` · `dinner` · `together` · `kelsie` · `nick` | what the item belongs to. **The one that matters most.** |
| `imp` | 0.85 – 1.30 | importance — bigger bubble. Default 1.0. Use sparingly: the day's one or two big things. |
| `crit` | `true` | critical — the bubble gets a red shadow while pending (fixed-time appointments, hard deadlines). Green shadow replaces it once done. |
| `link` | another item's exact label | draws a watery thread between the two (errands that chain, steps that follow). **Direction is meaning:** animated beads travel *from* the item carrying the `link` *toward* the item it names — the named droplet is the parent the flow runs to. |
| `part_of` | the dinner hub's label | marks a dish as part of a meal — renders as a small satellite ringing the hub (e.g. `"part_of": "Ramen"`), and its beads flow into the hub: ingredients into the meal. |
| `done` | `true` | already exists — bubble goes clear, shrinks, green shadow. |
| `time` | `"7:30 PM"` | already exists — and droplets DOES use it: timed items thread to the next timed item in time order (the day's spine), across clusters, whenever the gap is ≤ 3 hours. A longer silent gap breaks the chain. |

**Threads are also generated, not only declared:**

- A `sub` of **"after dinner"** (or "before the game", etc.)
  threads the named anchor to this item automatically — "dinner"
  resolves to the dinner hub. That's how *Bra calculator
  measurements* gets its thread from Ramen with no `link` field.
- Explicit times generate the spine described above.
- Declared `link`s and `part_of` always stand; generated threads
  only add what isn't already there.

## The clusters

- **out** — out & about: errands, stores, appointments away from home
- **home** — the house itself: projects, chores, repairs, organizing
- **dinner** — the evening meal; one hub item, dishes as `part_of` it.
  Tomorrow's dinner can ride along as a quiet ghost bubble.
- **together** — things Nick and Kelsie do together
- **kelsie** — Kelsie's own things
- **nick** — Nick's own things (his projects, his errands, his calls).
  Appears only on days that have them; an absent cluster leaves no
  gap — its caption and pool simply don't render.

## Fallback (untagged items)

Secundo infers, in this order, and gets it wrong sometimes — a tag
always wins:

1. Label names a dish/ingredient or the meal plan covers it → `dinner`
2. Label mentions Kelsie-only business (her appointments, her
   measurements, her errands) → `kelsie`
3. Label names Nick as the actor on a solo task → `nick`
4. Stores, pickups, appointments out of the house → `out`
5. Shared activities (games, walks, haircuts, movie night) → `together`
6. Everything else → `home`

## Notes

- Nothing on the droplets board is ranked. Order in the file does
  not imply order in the day.
- Household-public surface, same as the classic board: no gift,
  surprise, medical, or supplement items.
- The board file stays `day_outline.json`; these fields are
  additive — the classic board ignores them.

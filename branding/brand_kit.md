# Gloamshire brand kit

**Name:** Gloamshire
**Handle:** @gloamshire (if taken: @gloamshirefiles, then @gloamshire.uk)
**What it is:** an invented British county where every village has one thing it won't talk about. Each mystery is original fiction, told in 4 to 6 parts.
**Name origin:** "gloam", the old word for dusk, plus "shire".

## Bio (80 characters max)

> Fictional British mysteries, told in parts. New here? Start in Playlists 👇

The same line is in `branding/bio.txt`, ready to paste.

TikTok usually unlocks Playlists at around 10,000 followers. Until yours appears, use this one:

> Fictional British mysteries, told in parts. New here? Start at Part 1 📌

## Pinned comments

**1. On every Part 1**

> This is Part 1 of {TOTAL}. Next part goes up tomorrow evening. Who are you already suspicious of?

**2. On middle parts**

> Lost? Every part of {ARC_TITLE} is in Playlists on our profile. One detail in this part matters later. What did you spot?

**3. On the finale**

> Case closed. When did you work it out: Part 1, Part {MIDDLE}, or not until the last line? New mystery starts tomorrow.

## Series slots

| Slot | Series | Setting | Status |
|---|---|---|---|
| 1 | The Gloam Coast | Harbours, lighthouses, tide tables | Active |
| 2 | The Night Line | Branch railways, last trains, empty platforms | Active |
| 3 | Harrow Wood | Villages, estates, the wood in the middle | Active |
| 4 | Fallow Market | A market town, its canal, allotments and shops | Active |
| 5 | The Salt Road | A moorland road, an inn, farms, a weather station | Active |
| 6 | Lantern Hill | A school, a theatre, a library, an observatory | Active |
| 7 | The Lower Reach | A river, its ferries, locks and mills | Active |

## Colour

| Role | Name | Hex | Contrast on Night |
|---|---|---|---|
| Background | Night | `#0A0F14` | n/a |
| Raised surface | Slate | `#16232B` | n/a |
| Main text | Bone | `#F3EEE2` | about 16:1 |
| Secondary text | Fog | `#A9BAC1` | about 9:1 |
| Accent, current word | Sodium | `#FF9F1C` | about 9:1 |
| Danger, reveals | Signal red | `#E4443B` | about 4.8:1 (large text only) |
| Sea, clues, routes | Sea glass | `#4FD1B5` | about 10:1 |

The table is for the logo, text and dashboard. Video scenes are lit like dusk, with a colour for each mood (the exact values are `MOODS` in `renderer/scenes.js`):

| Mood | Sky, top to horizon | Walls and tables |
|---|---|---|
| Dark | `#122A52` to `#7FB3C8`, moonlit blue | `#24577A` |
| Tense | `#3A1747` to `#F0804A`, plum to sunset | `#7A3350` |
| Curious | `#0E4450` to `#A8D8A8`, sea green | `#1F6F6A` |

People wear coloured coats: yellow, purple, cream or blue, with a different lead colour for neighbouring stories. Red is kept for a red coat in the story. No large area of a video is near black.

Sodium is the colour of the old orange street lamps. Use it for one thing per frame: the light source, or the word being spoken.

## Typography

- **Family:** Outfit, a geometric sans (SIL Open Font Licence). Fallbacks: Century Gothic, Futura, sans-serif.
- **Captions:** weight 800, 84 to 96 px at 1080 x 1920, capitals, dark outline, at most four words at a time.
- **Titles:** weight 800, tight tracking (-2%).
- **Supporting text:** weight 500, sentence case, never below 34 px in video.

## Layout rules

- All text stays inside x 80 to 900 and y 220 to 1460, clear of TikTok's buttons and description.
- The logo is a street lamp with a keyhole. Keep it whole, and don't add text to it.
- The profile photo is 1080 x 1080 and safe inside a centred circle.
- The banner is 1500 x 500. TikTok has no banner slot, so it is used on the dashboard and suits X or YouTube.

## Honesty rules

- Every video shows one real fact, marked "TRUE FACT" and checked first. Everything else is fiction.
- Every caption says the story is fiction. TikTok's AI-generated setting is off, because its rules exempt cartoon styles and generic text-to-speech. Turn it on for anything realistic: photo-like pictures, or a voice that sounds like a real person.
- No real people, real cases, real missing persons or real addresses.

---
name: NewsMachine
description: A self-hosted foreign-press review, set in Caslon on newsprint with press-red folios.
colors:
  red: "#d2231b"
  red-ink: "#c1201a"
  on-red: "#ffffff"
  paper: "#fdfdfb"
  paper-2: "#f3f3ef"
  ink: "#141414"
  ink-2: "#3f3f3d"
  ink-3: "#66665f"
  rule: "#141414"
  rule-soft: "#dedcd5"
  land: "#e9e7e0"
  land-line: "#c9c6bc"
  own-state: "#c1201a"
  own-public: "#2563a6"
  own-private: "#5b5e66"
  own-nonprofit: "#2c7a4b"
  st-confirmed: "#2c7a4b"
  st-contested: "#9a5a00"
  st-single: "#5b5e66"
  st-state: "#c1201a"
  st-unverified: "#66665f"
  red-dark: "#c9221a"
  red-ink-dark: "#ff6a5e"
  paper-dark: "#121211"
  paper-2-dark: "#1b1b19"
  ink-dark: "#edebe6"
  ink-2-dark: "#cdcbc4"
  ink-3-dark: "#a19f97"
  rule-dark: "#edebe6"
  rule-soft-dark: "#2e2d2a"
  land-dark: "#23221f"
  land-line-dark: "#3a3935"
  own-state-dark: "#ff6a5e"
  own-public-dark: "#74a9ea"
  own-private-dark: "#a8abb3"
  own-nonprofit-dark: "#63b783"
  st-confirmed-dark: "#63b783"
  st-contested-dark: "#e0a243"
  st-single-dark: "#a8abb3"
  st-state-dark: "#ff6a5e"
  st-unverified-dark: "#a19f97"
typography:
  display:
    fontFamily: "Libre Caslon Text, Iowan Old Style, Georgia, serif"
    fontSize: "1.875rem"
    fontWeight: 700
    lineHeight: 1.12
    letterSpacing: "-0.012em"
  headline:
    fontFamily: "Libre Caslon Text, Iowan Old Style, Georgia, serif"
    fontSize: "1.375rem"
    fontWeight: 700
    lineHeight: 1.25
  title:
    fontFamily: "Libre Caslon Text, Iowan Old Style, Georgia, serif"
    fontSize: "1.125rem"
    fontWeight: 700
    lineHeight: 1.25
  lead:
    fontFamily: "Libre Caslon Text, Iowan Old Style, Georgia, serif"
    fontSize: "1.1875rem"
    fontWeight: 400
    lineHeight: 1.55
    fontFeature: "\"onum\", \"pnum\""
  body:
    fontFamily: "Libre Caslon Text, Iowan Old Style, Georgia, serif"
    fontSize: "1.0625rem"
    fontWeight: 400
    lineHeight: 1.55
    fontFeature: "\"onum\", \"pnum\""
  body-small:
    fontFamily: "Libre Caslon Text, Iowan Old Style, Georgia, serif"
    fontSize: "0.96875rem"
    fontWeight: 400
    lineHeight: 1.5
  quote:
    fontFamily: "Libre Caslon Text, Iowan Old Style, Georgia, serif"
    fontSize: "0.96875rem"
    fontWeight: 400
    lineHeight: 1.5
  masthead:
    fontFamily: "Libre Caslon Text, Iowan Old Style, Georgia, serif"
    fontSize: "0.9375rem"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "0.05em"
  wordmark:
    fontFamily: "Libre Caslon Text, Iowan Old Style, Georgia, serif"
    fontSize: "1.125rem"
    fontWeight: 700
    lineHeight: 1
    letterSpacing: "0.06em"
  folio:
    fontFamily: "Libre Franklin, -apple-system, Segoe UI, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 800
    lineHeight: 1.2
    letterSpacing: "0.14em"
  label:
    fontFamily: "Libre Franklin, -apple-system, Segoe UI, sans-serif"
    fontSize: "0.6875rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "0.12em"
  dateline:
    fontFamily: "Libre Franklin, -apple-system, Segoe UI, sans-serif"
    fontSize: "0.6875rem"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "0.1em"
  meta:
    fontFamily: "Libre Franklin, -apple-system, Segoe UI, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 500
    lineHeight: 1.45
    fontFeature: "\"lnum\", \"tnum\""
  ui:
    fontFamily: "Libre Franklin, -apple-system, Segoe UI, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 700
    lineHeight: 1
  ui-small:
    fontFamily: "Libre Franklin, -apple-system, Segoe UI, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 700
    lineHeight: 1
  field:
    fontFamily: "Libre Franklin, -apple-system, Segoe UI, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.4
  tab:
    fontFamily: "Libre Franklin, -apple-system, Segoe UI, sans-serif"
    fontSize: "0.6875rem"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: "0.04em"
rounded:
  none: "0px"
  focus: "2px"
  dot: "50%"
spacing:
  xs: "0.3rem"
  sm: "0.6rem"
  md: "0.9rem"
  lg: "1.4rem"
  xl: "2.4rem"
  gutter: "1.125rem"
  measure: "40rem"
  wide: "72rem"
  tabbar: "3.6rem"
components:
  folio:
    backgroundColor: "{colors.red}"
    textColor: "{colors.on-red}"
    typography: "{typography.folio}"
    rounded: "{rounded.none}"
    padding: "0.7rem 1.125rem"
  section-head:
    textColor: "{colors.ink}"
    typography: "{typography.folio}"
    padding: "0.6rem 0 0"
  button:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.ui}"
    rounded: "{rounded.none}"
    padding: "0 1.1rem"
    height: "2.75rem"
  button-hover:
    backgroundColor: "{colors.paper-2}"
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    typography: "{typography.ui}"
    rounded: "{rounded.none}"
    padding: "0 1.1rem"
    height: "2.75rem"
  button-danger:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.red-ink}"
  button-small:
    typography: "{typography.ui-small}"
    padding: "0 0.8rem"
    height: "2.25rem"
  text-button:
    textColor: "{colors.ink-2}"
    typography: "{typography.ui-small}"
    padding: "0.5rem 0"
  text-button-hover:
    textColor: "{colors.ink}"
  line-link:
    textColor: "{colors.ink}"
    padding: "0.85rem 0"
  chip:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink-2}"
    rounded: "{rounded.none}"
    padding: "0.45rem 0.8rem"
  chip-selected:
    backgroundColor: "{colors.paper-2}"
    textColor: "{colors.ink}"
  segmented-active:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    typography: "{typography.ui-small}"
    padding: "0.55rem 0.9rem"
  input:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.field}"
    rounded: "{rounded.none}"
    padding: "0.6rem 0.75rem"
    height: "2.9rem"
  tabbar:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink-3}"
    typography: "{typography.tab}"
    height: "3.6rem"
  tabbar-active:
    textColor: "{colors.ink}"
  masthead-name:
    textColor: "{colors.ink}"
    typography: "{typography.masthead}"
  dateline:
    textColor: "{colors.ink-3}"
    typography: "{typography.dateline}"
  changed-note:
    backgroundColor: "{colors.paper-2}"
    typography: "{typography.body-small}"
    padding: "0.6rem 0.8rem"
  pin-one:
    rounded: "{rounded.dot}"
    size: "14px"
  pin-many:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.dot}"
    size: "28px"
  map-sheet:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    padding: "0 1.125rem 1.2rem"
---

# Design System: NewsMachine

## Overview

**Creative North Star: "The Foreign Press Review"**

NewsMachine reads like the press-review page of a serious paper: every claim sits under the name of the paper that printed it. The ground is newsprint white (ink-black in dark mode), the text is black Caslon, and a press-red folio bar opens every page with the section and the date. Outlet names are set as small mastheads in tracked Caslon capitals over a Franklin dateline ("South Korea · Public"), and ownership is a coloured dot plus a word. The world refuses the category default of a card feed with thumbnails and a tab of metrics; there are no cards, no tiles, no shadows.

Density is a long, calm single column at reading measure, built for one-handed reading on an iPhone in the morning. Structure comes from typographic rules, not containers: a 1px ink rule opens each section, soft rules separate items, and a double rule closes the lead. The one signature gesture is the disclosure: a story opens in place into its clippings, grouped by region, and the map's bottom sheet reuses the same clipping.

Motion is near-absent and functional: a 180ms reveal when a story opens, a short slide when the map sheet arrives, and a slow pulse on live indicators. Every one of them yields to reduced motion. Dark mode is the same paper inverted to ink, never a grey dashboard theme.

**Key Characteristics:**
- Newsprint ground, black Caslon text, press-red folio bar at the top of every page.
- Outlet names as small mastheads in real tracked capitals, with a Franklin capitals dateline.
- Ownership and claim status always shown as coloured dot or colour plus a word, never colour alone.
- Rules, not boxes: 1px ink section rules, soft item rules, a 3px double rule under the lead.
- Square corners everywhere; circles only for dots and map pins.
- One disclosure gesture; motion limited to short reveals and an optional live pulse.

## Colors

A near-monochrome press palette: warm newsprint and ink, one press red, and a small set of signal hues reserved for ownership and corroboration.

### Primary
- **Press Red** (#d2231b; dark #c9221a): the folio bar fill behind white text, the small square that opens each section head, unread and live dots, the desktop active-nav underline, and the text-selection tint (22% mix). It is a fill colour, not a text colour.
- **Red Ink** (#c1201a; dark #ff6a5e): red used as text or line on paper: citation numbers, the "New" status word, active tab icon, line-link arrows, focus outline, caret, danger buttons and error notes. Lightened in dark mode so it holds contrast on ink.
- **On Red** (#ffffff): folio text only.

### Secondary
Ownership signals, used as the dot and word in a dateline and as map pin fills.
- **State Red** (#c1201a; dark #ff6a5e): state-owned media. Deliberately the same red as Red Ink: state media is the system's loudest label.
- **Public Blue** (#2563a6; dark #74a9ea): public broadcasters. Also colours the "Update" status word.
- **Private Graphite** (#5b5e66; dark #a8abb3): privately owned outlets.
- **Nonprofit Green** (#2c7a4b; dark #63b783): nonprofit outlets.
- Unknown ownership falls back to Ink 3.

### Tertiary
Claim corroboration status, used only on the status word that leads a claim and on run-inspector marks.
- **Confirmed Green** (#2c7a4b; dark #63b783): confirmed claims; completed run stages.
- **Contested Amber** (#9a5a00; dark #e0a243): contested claims; run warnings.
- **Single-Source Graphite** (#5b5e66; dark #a8abb3): single-source claims.
- **State-Only Red** (#c1201a; dark #ff6a5e): claims carried only by state media.
- **Unverified Grey** (#66665f; dark #a19f97): unverified claims.

### Neutral
- **Newsprint** (#fdfdfb; dark #121211): page ground, tab bar, sheets, inputs, map sea.
- **Proof Grey** (#f3f3ef; dark #1b1b19): the only tonal step: hover fill, selected chip, "What changed" note, skeleton bars, unlock code cells.
- **Ink** (#141414; dark #edebe6): text, primary button fill, selected segment.
- **Ink 2** (#3f3f3d; dark #cdcbc4): secondary serif text, quoted headlines, text buttons.
- **Ink 3** (#66665f; dark #a19f97): bylines, datelines, inactive tabs, field borders, muted labels.
- **Rule** (#141414; dark #edebe6): structural 1px rules and the double rule; equals Ink.
- **Soft Rule** (#dedcd5; dark #2e2d2a): item separators, chip borders, legend frame.
- **Land** (#e9e7e0; dark #23221f) and **Land Line** (#c9c6bc; dark #3a3935): map country fill and borders, read from the custom properties at runtime.

**Brand icon (fixed asset).** The app icon, favicon and home-screen icons are a dark rounded square (#16181d) with a cream globe (#f2efe8) and a red-orange dot (#e4572e). In the app the same mark is redrawn on tokens (Ink square, Newsprint globe, Press Red dot), so it inverts with the theme. The icon colours are an identity asset, not part of the UI palette.

### Named Rules
**The Folio Red Rule.** Press Red fills; Red Ink writes. Red appears as the folio bar, section squares, dots and one underline. It never fills a button, a panel or a background region.

**The Dot-and-Word Rule.** Ownership is a coloured dot followed by its word ("● Public"); claim status is a coloured word ("Confirmed"). Colour is never the only carrier, on the page or on the map.

**The Inverted Press Rule.** Dark mode inverts the paper: ink-black ground, paper-white type, and every signal hue lightened to hold contrast. It is the same newspaper at night, not a separate theme.

## Typography

**Display Font:** Libre Caslon Text (with Iowan Old Style, Georgia, serif)
**Body Font:** Libre Caslon Text (with Iowan Old Style, Georgia, serif)
**Label/Mono Font:** Libre Franklin (with -apple-system, Segoe UI, sans-serif)

**Character:** A bookish Caslon carries everything the reader reads: headlines, the lead, summaries, claims and outlet mastheads. A tight grotesque Franklin carries everything the reader scans or taps: folios, datelines, bylines, labels, buttons and tabs. Both are self-hosted (Caslon 400, 400 italic, 700; Franklin 500 to 800); the static unlock page loads only Caslon 700 and Franklin 600 and 800.

### Hierarchy
- **Display** (Caslon 700, 1.875rem; 1.75rem under 40rem, 2.5rem from 40rem; line-height 1.12, -0.012em): the report or lead-briefing headline, one per page. Balanced wrapping.
- **Headline** (Caslon 700, 1.375rem, 1.25): section headings inside the full report; empty-state headings (1.5rem) and sheet titles (1.25rem) sit in this band.
- **Title** (Caslon 700, 1.125rem, 1.25): story headings in the disclosure list; list items in archive and topics run slightly larger (1.1875rem); story-index entries slightly smaller (1rem, 1.3).
- **Lead** (Caslon 400, 1.1875rem; 1.0625rem on phones; line-height 1.55): the report's summary paragraph under the byline.
- **Body** (Caslon 400, 1.0625rem, 1.55, oldstyle proportional figures): running text; the column is capped at 40rem. Clipping summaries and claims run at 1rem, 1.5.
- **Body Small** (Caslon 400, 0.96875rem, 1.5, Ink 2): list summaries clamped to two lines, the "What changed" note.
- **Quote** (Caslon italic, 0.96875rem, Ink 2): an outlet's own headline in curly quotes. Non-Latin headlines are set upright on a CJK fallback stack (Apple SD Gothic Neo, Hiragino Sans, PingFang SC, Noto Sans CJK KR, Malgun Gothic).
- **Masthead** (Caslon 700, 0.9375rem, uppercase, 0.05em): outlet names. Wordmark is the same treatment at 1.125rem, 0.06em.
- **Folio** (Franklin 800, 0.75rem, uppercase, 0.14em): the folio bar, section heads and archive day heads.
- **Label** (Franklin 700, 0.6875rem, uppercase, 0.12em): status words, region group labels, claim status.
- **Dateline** (Franklin 600, 0.6875rem, uppercase, 0.1em, Ink 3): country · ownership under a masthead.
- **Meta** (Franklin 500, 0.8125rem, 1.45, lining tabular figures, Ink 3): bylines, story counts, timestamps; bolded parts go to Ink 700.
- **UI** (Franklin 700, 0.875rem; small 0.8125rem): buttons, chips, segmented controls, line links (0.9375rem). Tab labels are Franklin 600, 0.6875rem, 0.04em.

### Named Rules
**The Real Capitals Rule.** Mastheads and the wordmark are tracked uppercase Caslon with font synthesis off. Never small caps: the self-hosted Caslon subset has no small-caps feature, and synthesized ones are forbidden.

**The Run-In Status Rule.** Status words (New, Update, Confirmed, Contested) run in at the start of the heading or claim line they qualify, in the Label style. Nothing sits above a heading as an eyebrow or kicker; the topic name rides in the folio.

**The Two Figures Rule.** Prose uses oldstyle proportional figures; bylines, timestamps, counts and run stages use lining tabular figures.

## Layout

A single reading column is the whole model. Pages are centred at the 40rem measure with a 1.125rem gutter and 1.4rem top / 3rem bottom padding; the map, the desktop masthead and wide folios use a 72rem container.

**Phone first (below 60rem).** The folio bar sits at the very top and absorbs the safe-area inset. A fixed tab bar (3.6rem plus the bottom inset; four equal columns: Briefings, Archive, Topics, Settings) closes the screen, and on a report the "All N papers on the map" line link is pinned directly above it so the map is always one tap away. The map page is a fixed full-height grid: controls (story select plus Map/List segmented), a horizontally scrolling chip row of regions, then the map; a selected place opens a bottom sheet capped at 62% height.

**Desktop (60rem and up).** The tab bar is replaced by a top masthead: wordmark left, text navigation right with a 2px red underline on the active item. The map sits inline at viewport height and the sheet becomes a 26rem panel on the right edge, divided by a 1px ink rule. At 40rem the display headline steps up to 2.5rem.

**Rhythm.** Section heads take 2.4rem above and 0.9rem below; list items and clippings take 0.85 to 1rem of vertical padding; a label sits 0.3 to 0.45rem from what it names; action rows gap at 0.6rem. Spacing comes from these steps (0.3, 0.6, 0.9, 1.4, 2.4rem), not from containers.

## Elevation & Depth

The system is flat. There are no drop shadows anywhere; depth and grouping are carried by rules and by the single tonal step (Proof Grey). A 1px Rule opens every section head and frames the tab bar, map controls, map sheet and buttons; a 1px Soft Rule separates items; a 3px double Rule closes the lead; a dotted Soft Rule separates run stages. Overlays on the map (sheet, legend, zoom controls, attribution) are paper surfaces bounded by a rule, never lifted. The legend alone uses a 92% paper mix so the map shows faintly through.

The `box-shadow` property appears only as a hard, zero-blur line: the 1px ink ring on a focused field, the 2px red underline on the active desktop nav item, and the 1px paper ring that separates the ownership dots under a map cluster.

### Named Rules
**The Rules-Not-Shadows Rule.** If something needs separating, draw a rule. A blurred shadow, a glow or a lifted card has no place in this world, including MapLibre's own controls, which are re-themed to paper with a rule border and no shadow.

## Shapes

Every rectangle is square: buttons, chips, segmented controls, inputs, the folio, sheets, the legend and the map controls all have 0 radius. Circles are reserved for meaning: ownership dots (0.5rem), unread and live dots (0.5rem), and map pins. The focus outline is the only softened corner (2px). The app mark's rounded square belongs to the identity asset and does not license rounded UI.

Pins have two forms. A single outlet is a 14px dot filled with its ownership colour inside a 2px paper ring. A group is a 28px paper disc with a 1px ink hairline, a Franklin 800 count, and beneath it a row of 6px ownership dots, one per kind of owner present. A selected pin gets a 3px ink outline offset by 2px.

### Named Rules
**The Square Sheet Rule.** Paper is cut square. A curve means a dot, and a dot means something.

## Components

### Buttons
Plain, printed and square.
- **Shape:** square corners (0px), 2.75rem minimum height (2.25rem small).
- **Default:** transparent on paper, 1px Rule border, Ink text in Franklin 700 0.875rem, 1.1rem side padding.
- **Primary:** Ink fill with Newsprint text; on hover the ink takes a 15% mix of Press Red.
- **Danger:** Red Ink text and border on paper.
- **Hover / Focus:** default hover fills Proof Grey; background and colour transition over 180ms on the house easing. Focus is a 2px Red Ink outline offset 2px. Disabled drops to 45% opacity.
- **Text button:** no border, Franklin 700 0.8125rem in Ink 2, often with a 15px icon; hover to Ink; a red variant for destructive actions.
- **Line link:** a full-width row between soft rules, Franklin 700 0.9375rem with a Red Ink arrow or map icon at the right. It is the primary forward action ("Read the briefing", "All N papers on the map").

### Chips
- **Style:** square, 1px Soft Rule border, paper fill, Franklin 600 0.8125rem in Ink 2; a single non-wrapping row that scrolls horizontally without a scrollbar.
- **State:** selected (aria-pressed) moves the border to Ink, the text to Ink and the fill to Proof Grey.

### Segmented control
A 1px Rule frame holding text buttons; the pressed segment is filled Ink with Newsprint text (Map / List, the archive filter, daily / weekly cadence).

### Inputs / Fields
- **Style:** square, 1px Ink 3 border, paper fill, Franklin 400 1rem, 2.9rem minimum height. Textareas switch to Caslon 1.0625rem for writing research instructions.
- **Focus:** the border goes to Ink and gains a 1px Ink ring; no glow. The caret is Red Ink.
- **Labels and help:** Franklin 700 0.8125rem label above, Franklin 500 0.8125rem Ink 3 help text below. Errors are Franklin 600 0.875rem Red Ink.

### Navigation
- **Folio bar:** Press Red full-bleed bar, white Franklin 800 capitals tracked 0.14em: section or topic on the left (a back link when nested), date or paper count on the right.
- **Tab bar (phone):** solid Newsprint with a 1px Rule on top, never translucent. Four columns with a 21px line icon over a Franklin 600 0.6875rem label; inactive Ink 3, active Ink with the icon in Red Ink.
- **Masthead (desktop):** wordmark in Caslon capitals beside the mark; nav links in Franklin 600 0.875rem Ink 3, active Ink with a 2px Press Red underline.

### Section head
A 1px Rule across the column, then a small Press Red square and the heading in Folio capitals; an optional aside on the right in Franklin 600 sentence case, Ink 3 ("3 new · 5 updated").

### Clipping (signature)
One outlet's take. A masthead line (outlet name in tracked Caslon capitals), a dateline (country · ownership dot and word), the outlet's own headline in Caslon italic within curly quotes (upright for non-Latin script), the framing summary in Caslon 1rem, and the domain as a small Franklin link with an up-right arrow. Clippings stack between soft rules under a region label with its count, three per region before a "N more from Region" text button. The map sheet uses the same clipping.

### Story disclosure (signature)
The one gesture. Each story is a full-width button: title with its run-in status word, a meta line of takes and claim tallies, and a chevron that rotates 180 degrees when open. Opening reveals the summary, a "What changed" note for updates (Proof Grey block), the checked claims (three shown, status word leading each, citation numbers as Red Ink superscripts), then the clippings. The reveal is 180ms of opacity plus a 4px drop on the house easing (cubic-bezier(0.16, 1, 0.3, 1)). The full report closes the page as one more disclosure.

### Share button
One quiet square at the edge of the text: an 18px share icon in Ink 3 inside a 2.75rem tap target with no border and no fill, set at the top-right of the briefing headline and, on each story, immediately left of the chevron. Hover takes it to Ink with a Soft Rule border. Pressing it never opens the story: it hands the fixed `/share/<token>` address to the system share sheet, or copies it and shows a Franklin Label "Link copied" beside the icon. The address itself, where shown, is Meta in Ink 3, never a pill.

### Guest notification bell
On a topic a guest can read, notifications are a worded text button, not a switch track: a 14px bell with "Notify me" in UI small, turning to "Notifications on" in Ink with the bell in Red Ink when that topic's push is on. It rides the topic's byline on the briefings page and the topic's row in guest Settings; the word carries the state, not the colour, and the bell is never filled Press Red.

### Map
MapLibre on local Natural Earth data with no tiles: paper sea, Land fill, Land Line borders at 0.6px. Pins as described under Shapes. The ownership legend is a set of toggles in Label capitals with their dots; an off toggle drops to 40% opacity. Zoom controls and attribution are re-themed to paper, rule borders, square corners and no shadow, with icons inverted in dark mode. The sheet slides up 24px over 220ms.

### Live indicators
Unread and live dots are 0.5rem Press Red circles placed before the text they mark. Live dots pulse to 35% opacity on a 1.6s cycle only when the reader has not asked for reduced motion.

## Share page

A shared story or briefing summary opens as one more cutting from the same paper, not a second product. It keeps the Newsprint ground, the Press Red folio bar (topic on the left, date on the right), the Caslon display headline under a Franklin kicker, the 40rem reading measure and the same rules; body text is Caslon, claims keep their status word and (where the translation is done) their translated statement, each followed by links to the outlets that printed it, and every outlet stays a masthead with its domain as a Franklin line link. A story page carries the story's text, its checked claims and its takes; a summary page carries the lead and the story list. A reader's browser asking for Latvian gets the stored Latvian translation when it is finished, and English otherwise. There is no tab bar, no desktop masthead, no sign-in prompt and no "shared" banner: the page is read-only and the only controls are the outlet links. Open Graph title and description come from the same headline and summary, so a pasted link previews like a clipping from this paper.

## Do's and Don'ts

### Do:
- **Do** open every page with the Press Red folio bar carrying the section or topic and the date in Franklin 800 capitals tracked 0.14em.
- **Do** set outlet names as tracked Caslon capitals (0.05em) with font synthesis off, followed by a Franklin capitals dateline.
- **Do** pair every ownership colour with its word and every claim status colour with its status word.
- **Do** separate with rules: 1px Rule for sections and frames, 1px Soft Rule between items, 3px double Rule under the lead.
- **Do** run status words in at the start of the heading or claim they qualify.
- **Do** set non-Latin headlines upright on the CJK fallback stack.
- **Do** keep the tab bar solid Newsprint with a 1px Rule on top.
- **Do** keep motion to the 180ms reveal, the 220ms sheet slide and the live pulse, and remove them under prefers-reduced-motion.
- **Do** set a shared story or summary as the same paper: Press Red folio, Caslon headline, the 40rem measure, rules kept, outlet links intact.
- **Do** keep Share a quiet square icon button and a guest's per-topic notifications a worded bell ("Notify me" / "Notifications on"), never a switch track.

### Don't:
- **Don't** use small caps, real or synthesized; the Caslon subset has none.
- **Don't** add drop shadows, glows or lifted cards, including on MapLibre controls.
- **Don't** round corners on buttons, chips, inputs, sheets or panels; circles are only for dots and pins.
- **Don't** place eyebrows or kickers above headings; the topic name belongs in the folio.
- **Don't** encode ownership or confidence by colour alone.
- **Don't** fill buttons, panels or backgrounds with Press Red.
- **Don't** introduce cards, thumbnails, metric tiles or chart walls.
- **Don't** make the tab bar translucent or blurred.
- **Don't** give a share page app navigation, a sign-in prompt or a "shared" banner; it is a clipping, not a second product.
- **Don't** hide the share address behind a dialog or card, or let Press Red alone say a guest's notifications are on.

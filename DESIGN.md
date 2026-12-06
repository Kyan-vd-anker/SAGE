---
name: Sage Dashboard
description: A local-first workshop assistant dashboard where every page lives in a labelled parts bin and a label-maker tape tag says which.
colors:
  ground: "#EEF0F1"
  rail: "#E2E6E8"
  surface: "#FAFBFB"
  surface-raised: "#E5E8EA"
  input: "#FFFFFF"
  border: "#C9CFD3"
  rule: "#DADFE2"
  ink: "#16191C"
  muted: "#535B63"
  link: "#1D56B8"
  ground-dark: "#131516"
  rail-dark: "#0E1011"
  surface-dark: "#1A1D1F"
  surface-raised-dark: "#25292C"
  ink-dark: "#E8EAEB"
  muted-dark: "#9DA4AA"
  tape-talk: "#8DB3FF"
  tape-talk-ink: "#0E2146"
  tape-plan: "#F4C04E"
  tape-plan-ink: "#3A2A00"
  tape-make: "#F58A62"
  tape-make-ink: "#3D1204"
  tape-stock: "#7FD39A"
  tape-stock-ink: "#0B3319"
  tape-know: "#C3A6FF"
  tape-know-ink: "#260E57"
  tape-system: "#B7C1CB"
  tape-system-ink: "#1B232B"
  state-idle: "#4A6FA5"
  state-listening: "#0E7C86"
  state-thinking: "#6B4FC4"
  state-speaking: "#237A47"
  state-alert: "#9A5B00"
  state-error: "#B3261E"
  night-bg: "#050403"
  night-text: "#C9A27A"
  night-accent: "#B45309"
typography:
  title:
    fontFamily: "Segoe UI Variable Text, Segoe UI, system-ui, sans-serif"
    fontSize: "21px"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.025em"
  body:
    fontFamily: "Segoe UI Variable Text, Segoe UI, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "Segoe UI Variable Text, Segoe UI, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 550
    lineHeight: 1.2
  meta:
    fontFamily: "Segoe UI Variable Text, Segoe UI, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.45
  tape:
    fontFamily: "ui-monospace, Cascadia Mono, SFMono-Regular, Consolas, monospace"
    fontSize: "11px"
    fontWeight: 700
    lineHeight: 1
    letterSpacing: "0.07em"
rounded:
  tape: "2px"
  sm: "6px"
  md: "8px"
  lg: "12px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "18px"
  xl: "32px"
components:
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.surface}"
    rounded: "{rounded.md}"
    padding: "7px 13px"
    height: "36px"
  button-soft:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "7px 13px"
    height: "36px"
  button-icon:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    size: "36px"
  input:
    backgroundColor: "{colors.input}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "9px 11px"
  tape-tag:
    backgroundColor: "{colors.tape-talk}"
    textColor: "{colors.tape-talk-ink}"
    typography: "{typography.tape}"
    rounded: "{rounded.tape}"
    height: "22px"
  nav-item:
    textColor: "{colors.muted}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    height: "36px"
  nav-item-active:
    backgroundColor: "{colors.tape-talk}"
    textColor: "{colors.tape-talk-ink}"
    rounded: "{rounded.sm}"
  form-panel:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.md}"
    padding: "18px"
  bubble-user:
    backgroundColor: "{colors.rule}"
    rounded: "{rounded.lg}"
    padding: "11px 15px"
  composer:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.lg}"
    padding: "12px 14px"
  toast:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.surface}"
    rounded: "{rounded.md}"
    padding: "11px 15px"
---

# Design System: Sage Dashboard

## Overview

**Creative North Star: "The Parts-Bin Wall"**

Sage is a wall of labelled bins. Every page is a bin, every bin carries a strip of label-maker tape, and the tape tells you where you are before you read a word. The ground is cool pale steel by day and graphite by night; ink is near-black or near-white; structure comes from hairline rules, not boxes. Colour is rationed: six zone tape colours mark place, three state colours mark state, and everything else is neutral.

The system serves one owner at a workshop bench, in mixed or dim light, sometimes on a phone. It is dense but calm: plain forms, flat ruled lists, a compact status ring, no nested cards. It replaces the earlier dark-blue card dashboard and its single long sidebar; none of that look is retained.

**Key Characteristics:**
- Neutral ground and ink; colour only as tape (place) or state (condition).
- One signature: the arrow-ended tape tag, in the header, the nav group heads and the active nav chip.
- Flat by default: borders and rules carry structure; a shadow appears only on floating things.
- System sans for everything; mono only for tape tags, code and figures.
- Night mode collapses all colour to a single dim amber-brown on near-black.

## Colors

A cool neutral field with six physical-tape accents that never leave their jobs.

### Primary
- **Ink** (#16191C light, #E8EAEB dark): text, primary buttons, focus outline, toast fill, accent-color of native controls. The system has no brand accent; ink is the action colour.

### Secondary (zone tape)
- **Talk Blue** (#8DB3FF, ink #0E2146): chat, studio, planner, briefing.
- **Plan Amber** (#F4C04E, ink #3A2A00): projects, check-ins, focus, jobs, decisions.
- **Make Orange** (#F58A62, ink #3D1204): workshop, bench, CAD, electronics, calculations.
- **Stock Green** (#7FD39A, ink #0B3319): inventory, assets, BOM, versions, failures.
- **Know Violet** (#C3A6FF, ink #260E57): notebook, vault, research, memory.
- **System Grey** (#B7C1CB, ink #1B232B): system, backups, plugins, logs.

Tape is identical in light and dark, like physical tape. The active zone drives `--zone`, which also tints text selection, the input focus halo and knowledge-graph nodes.

### Tertiary (state)
- **Idle Blue** (#4A6FA5), **Listening Teal** (#0E7C86), **Thinking Violet** (#6B4FC4), **Speaking Green** (#237A47): the Sage status ring and streaming status only.
- **Alert Amber** (#9A5B00): safety notices, focus badge, status dots, user-origin badges.
- **Error Red** (#B3261E): invalid inputs and the stop-send button.
Dark theme lifts these to lighter values (alert #F2B24A, error #FF8A80, and so on).

### Neutral
- **Pale Steel Ground** (#EEF0F1) / **Graphite** (#131516): page ground.
- **Rail Steel** (#E2E6E8) / **Deep Graphite** (#0E1011): sidebar and agent drawer.
- **Bin Surface** (#FAFBFB) / **Charcoal Surface** (#1A1D1F): panels, composer, code cards.
- **Raised Grey** (#E5E8EA) / **#25292C**: hover fill, code header, preformatted blocks, tab track.
- **Border** (#C9CFD3) and **Rule** (#DADFE2): control outlines and list dividers respectively.
- **Muted Ink** (#535B63) / (#9DA4AA): secondary text, meta, inactive nav.
- **Link Blue** (#1D56B8) / (#8DB3FF).
- **Night** (#050403 ground, #C9A27A text, #B45309 accent): `html[data-sleep]` only.

### Named Rules
**The Tape-Only Rule.** Zone colours appear on tape tags, the active nav chip, selection and focus halo, and graph nodes. Never as a button fill, card background or decorative wash.
**The State-Is-State Rule.** Amber, red, green, teal and violet mean a condition. Do not use them to add liveliness to neutral content.
**The Same-Tape Rule.** Tape fill and ink do not change between themes; neutrals do.

## Typography

**Display / Body Font:** Segoe UI Variable Text (with Segoe UI, system-ui, Helvetica Neue, Arial, sans-serif)
**Label/Mono Font:** ui-monospace (Cascadia Mono, SFMono-Regular, Consolas)

**Character:** Plain system sans at working size, with a single mono voice reserved for tape and code. Numerals are tabular everywhere.

### Hierarchy
- **Title** (700, 21px, 1.2, -0.025em; 18px under 560px): the page h1 in the header, beside the tape tag.
- **Subhead** (700, 13px, +0.01em): section dividers inside a page, above a top hairline.
- **Body** (400, 14px, 1.5; chat bubbles 1.62 at max 72-76ch): all running text.
- **Label** (550 to 650, 13px): buttons, field labels, nav items (500, 650 active).
- **Meta** (400, 12px, 1.45, muted): hints, sublines, drawer details, badges (600, 11px).
- **Tape** (700, 11px mono, +0.07em, uppercase; nav group heads 10.5px): zone name only.

### Named Rules
**The Mono-Is-Tape Rule.** Mono is for tape tags, code, and timestamps or figures. Do not set headings or buttons in mono.

## Layout

Fixed left rail (264px) beside a main column; main pads 32px, page content is capped at 1100px and centred. The header is sticky (72px, 60px under 760px) with a frosted ground, hairline bottom rule, tape tag, h1, one-line subtitle and local/model chips. Chat adds a fixed 320px agent drawer on the right (288px under 1180px) and reserves its width in main padding.

Spacing runs on a loose 4/8/12/18/32 rhythm: control gaps 8-10px, panel padding 18px (14px on phones), page head margin 20px, subhead margin 30px above.

The nav is six native `details` groups (Talk, Plan, Make, Stock, Know, System) defined in the app script; each summary is a small tape tag, and the group holding the current page opens. Items are 36px high (44px on touch).

Breakpoints: 1180px narrows padding and drawer; 980px hides the agent drawer; 800px stacks the vault browser; 760px turns the rail into an off-canvas drawer with a scrim and a 40px menu toggle; 560px stacks section heads and forms, hides the subtitle and chips, and stacks the composer actions.

## Elevation & Depth

Flat and ruled. Depth is tonal (ground, surface, raised grey) plus 1px borders and rules; lists are ruled stacks, not stacked boxes. One shadow exists, for things that float: the composer, the toast, and the off-canvas rail. Active tabs carry a faint 1px lift. The header uses an 8px backdrop blur over a 92% ground tint.

### Shadow Vocabulary
- **Pop** (`0 1px 2px rgba(29,27,23,.10), 0 8px 24px rgba(29,27,23,.14)`; dark `0 1px 2px rgba(0,0,0,.4), 0 10px 28px rgba(0,0,0,.5)`): composer, toast, mobile rail.
- **Tab lift** (`0 1px 2px rgba(0,0,0,.14)`): selected planner tab.
- **Focus halo** (`0 0 0 3px` zone colour at 60%): focused inputs.

### Named Rules
**The Flat-Unless-Floating Rule.** A surface that sits in the page has no shadow. Only elements that overlay or hover above content take Pop.

## Shapes

Small, even corners: 8px on controls, panels and bubbles, 6px on nav items and badges, 12px on the composer and the user bubble (with a 3px bottom-right tail), 9px on the brand mark. The tape tag is the one distinctive silhouette: a 2px-cornered strip with its right end clipped to a 5px arrow point. Empty states use a dashed border. Hairline 1px borders everywhere; no thick borders or left accent stripes.

## Components

### Buttons
- **Shape:** 8px radius, 36px tall, 7px 13px padding, 7px icon gap, label 550.
- **Primary:** ink fill, surface-coloured text, weight 650; hover mixes the fill 82% into the ground.
- **Soft:** transparent with a 1px border; hover fills raised grey and darkens the border toward ink. The default action in lists and toolbars (32px in list rows, 28px in code headers).
- **Icon:** soft button squared to 36px with an 18px stroke icon.
- **States:** press shifts down 1px; disabled 45% opacity; `aria-busy` 70% with progress cursor; focus is a 2px ink outline offset 2px. Stop-send turns error red.

### Inputs / Fields
- **Style:** white or deep-graphite fill, 1px border, 8px radius, 9px 11px padding; labels stack above at 13px/550, 5px gap.
- **Focus:** border goes to ink and a 3px zone-coloured halo appears. **Invalid:** border turns error red. **Disabled:** 55% opacity.
- Selects use a muted two-triangle chevron; textareas have 84px minimum height.

### Tape Tag (signature)
A 22px mono uppercase strip in the zone colour with zone ink text, arrow-pointed on the right. One sits beside the page title, one heads each nav group (20px). It reads from `data-z` on itself or `data-zone` on the body, and the icon script keeps the header tag in sync with the active page.

### Navigation (rail group and item)
- **Group:** a `details` with a tape-tag summary, a rotating muted chevron, and 34px height; hover is a 6% ink wash.
- **Item:** 36px, muted 13px text with an 18px stroke icon; hover raises to ink with a 6% wash; **active** fills with the zone colour and zone ink at weight 650.
- **Footer:** hairline-topped service lines with 8px status dots (green on, amber warn, muted unknown).
- **Mobile:** off-canvas, 44px touch rows.

### Ruled List Rows
Items in `.cards` are transparent rows divided by 1px rules (14px 4px padding), with a top rule on the first. No box, no shadow. Titles are 14px/650, body text muted at 1.55. A boxed `.card` (surface fill, 1px border, 8px radius, 14px 16px padding) exists but is for standalone items, not lists.

### Form Panel
A grid with 12px gap, 18px padding, surface fill, 1px border, 8px radius, 18px bottom margin. The inline variant is a flex row with 12px padding that stacks under 560px. Never nest a panel inside a panel.

### Safety Notice
Alert-tinted block: border 55% alert over border, fill 9% alert over surface, 13px text, with a small solid alert triangle at left.

### Chat Bubbles and Composer
User bubbles sit right on a raised-grey fill with a 12px radius and a 3px tail corner, max 78%. Assistant text is unboxed, left, up to 76ch, with a 12px muted bold name line. Code arrives in a bordered code card with a raised header, mono language label and soft buttons. The composer is a sticky 12px-radius surface with Pop shadow, a borderless textarea, a ruled action row, and focus-within border to ink.

### Toast
Fixed bottom-right, ink fill with inverted text, 8px radius, Pop shadow, weight 550, max 420px; fades and rises 8px over 0.2s.

## Do's and Don'ts

### Do:
- **Do** put the zone tape tag next to the page title and let it carry place; add a page to one of the six groups in the nav array.
- **Do** keep structure to 1px rules and borders, and separate list items with rules rather than boxes.
- **Do** use ink for primary actions and the zone colour for selection, focus halo and the active nav chip only.
- **Do** keep the 36px control height, 8px radius and 18px icon size; raise targets to 44px in the phone rail.
- **Do** honour reduced motion: all transitions and animations collapse to near zero.

### Don't:
- **Don't** fill buttons, cards or banners with zone colour.
- **Don't** use state colours decoratively, and do not add a seventh tape colour.
- **Don't** nest panels, or wrap list rows in individual shadowed cards.
- **Don't** set UI text in mono outside tape, code and figures.
- **Don't** reintroduce the old dark-blue card look or a single flat 37-item sidebar.
- **Don't** add shadows to resting surfaces.

# Voice Agent Audit — Web App Design Spec (Phase W)

Owner: Designer role · Date: 2026-12-20 · Status: v1 for W1–W6 · Implements: ROADMAP §6 "W", D-007, D-013, D-014.
Stack this spec assumes: Vite + React + TypeScript + `motion` (import from `motion/react`), CSS custom properties, no UI kit.

---

## 0. Ground rules (read first)

1. **Ten-second test.** A hiring manager landing from the portfolio must be able to say "it tests a voice bot with fake
   callers and gives it a traffic-light score" within 10 s, and finish the guided run in 60 s with no key and no typing.
2. **Honesty is a design element.** Every output made without a live model carries a visible `Prepared` or `Simulated`
   badge. We never show a number as a measured quality claim. The verdict says "on these simulated calls", never "your bot is good".
3. **Fictional data only (D-014).** Lender: **Sunrise Finance**. Product: **Two-wheeler loan** and **Personal loan**.
   Customers: Ravi Kumar, Meena Iyer, Arjun Mehta, Farhan Shaikh, Lata Deshpande, Kiran Rao. Amounts in rupees (₹4,250,
   ₹12,800). No employer names, prompts or numbers anywhere.
4. **Plain words.** "Settings" not "config schema", "rule the bot broke" not "assertion failure", "AI caller" not
   "simulated user agent". Technical name allowed in a tooltip or `code` chip.
5. **One accent.** Mint is the only brand colour. Green/Yellow/Red appear only for verdicts and pass/fail.
6. **Nothing blocks.** Animations never gate input; every animated sequence has a `Skip` or completes instantly under
   reduced motion.

---

## 1. Design tokens

All colours checked with the WCAG 2.1 formula (script run 2026-12-20). Ratios listed against `--bg` / `--surface` / `--surface-2`.
Text tokens pass **AA (≥ 4.5:1)** on all three surfaces; input borders and focus rings pass **≥ 3:1 non-text** on `--bg` and `--surface`.

### 1.1 Colour — dark theme (default)

| Token | Hex | Contrast (bg / surface / surface-2) | Use |
|---|---|---|---|
| `--bg` | `#0f1418` | — | page background (matches portfolio rgb(15,20,24)) |
| `--surface` | `#151c21` | — | cards |
| `--surface-2` | `#1b242a` | — | nested panels, inputs, chat bubbles (bot) |
| `--border` | `rgba(255,255,255,0.08)` | decorative | card outline (1px) |
| `--border-strong` | `#61707a` | 3.62 / 3.37 / 3.08 | input borders, toggles off-state |
| `--text` | `#e6edf0` | 15.65 / 14.54 / 13.31 | body, headings |
| `--text-muted` | `#9aa8b1` | 7.60 / 7.06 / 6.46 | labels, secondary copy, fact-chip labels |
| `--text-subtle` | `#7d8b94` | 5.29 / 4.91 / 4.50 | timestamps, hints (min 14px) |
| `--accent` | `#7fd1b9` | 10.34 / 9.61 / 8.80 (AAA) | eyebrows, links, primary button fill, focus ring |
| `--accent-hover` | `#9fe0cc` | > 10 | primary button hover |
| `--accent-soft` | `rgba(127,209,185,0.12)` | decorative | chip background, selected card tint |
| `--on-accent` | `#0f1418` | 10.34 on accent | text on primary buttons |
| `--ok` | `#5fd39a` | 9.94 / 9.24 / 8.46 | check pass, Green verdict |
| `--warn` | `#f2c94c` | 11.68 / 10.85 / 9.93 | Yellow verdict, advisory |
| `--bad` | `#ff8a80` | 8.12 / 7.54 / 6.90 | check fail, Red verdict, flags |
| `--info` | `#7cb8ff` | 8.96 / 8.33 / 7.62 | tool-call chips, "insufficient evidence" |
| `--ok-soft` / `--warn-soft` / `--bad-soft` / `--info-soft` | same hue at 0.14 alpha | decorative | badge backgrounds, row tint |
| `--on-status` | `#0f1418` | 9.94 / 11.68 / 8.12 on ok/warn/bad | text on a solid status fill |

Mint `#7fd1b9` is **not** used for pass/fail (too close to `--ok`); pass/fail always pairs colour with an icon and a word.

### 1.2 Colour — light theme

| Token | Hex | Contrast (bg / surface / surface-2) |
|---|---|---|
| `--bg` | `#f6f8f7` | — |
| `--surface` | `#ffffff` | — |
| `--surface-2` | `#eef2f1` | — |
| `--border` | `rgba(15,20,24,0.10)` | decorative |
| `--border-strong` | `#7a8890` | 3.42 / 3.65 / 3.23 |
| `--text` | `#0f1418` | 17.37 / 18.53 / 16.41 |
| `--text-muted` | `#4a5a63` | 6.71 / 7.16 / 6.34 |
| `--text-subtle` | `#5f6e77` | 4.94 / 5.27 / 4.67 |
| `--accent` | `#0b6e58` | 5.82 / 6.20 / 5.50 (text + fill) |
| `--accent-hover` | `#095c4a` | > 7 |
| `--accent-soft` | `rgba(11,110,88,0.10)` | decorative |
| `--on-accent` | `#ffffff` | 6.20 on accent |
| `--ok` | `#17754a` | 5.35 / 5.71 / 5.06 |
| `--warn` | `#8a5a00` | 5.56 / 5.93 / 5.25 |
| `--bad` | `#b42318` | 6.16 / 6.57 / 5.82 |
| `--info` | `#1f5fbf` | 5.71 / 6.09 / 5.40 |
| `--on-status` | `#ffffff` | 5.71 / 5.93 / 6.57 on ok/warn/bad |

The dark-theme mint is too light for a white page (fails AA), so the light theme uses deep teal `#0b6e58` as the accent.

### 1.3 CSS

```css
:root, [data-theme="dark"] {
  --bg:#0f1418; --surface:#151c21; --surface-2:#1b242a;
  --border:rgba(255,255,255,.08); --border-strong:#61707a;
  --text:#e6edf0; --text-muted:#9aa8b1; --text-subtle:#7d8b94;
  --accent:#7fd1b9; --accent-hover:#9fe0cc; --accent-soft:rgba(127,209,185,.12); --on-accent:#0f1418;
  --ok:#5fd39a; --warn:#f2c94c; --bad:#ff8a80; --info:#7cb8ff; --on-status:#0f1418;
  --ok-soft:rgba(95,211,154,.14); --warn-soft:rgba(242,201,76,.14); --bad-soft:rgba(255,138,128,.14); --info-soft:rgba(124,184,255,.14);
  --shadow-1:0 1px 2px rgba(0,0,0,.4);
  --shadow-2:0 8px 24px rgba(0,0,0,.35);
  --shadow-3:0 16px 48px rgba(0,0,0,.5);
  --glow-accent:0 0 0 1px rgba(127,209,185,.35), 0 0 24px rgba(127,209,185,.18);
  color-scheme: dark;
}
[data-theme="light"] {
  --bg:#f6f8f7; --surface:#ffffff; --surface-2:#eef2f1;
  --border:rgba(15,20,24,.10); --border-strong:#7a8890;
  --text:#0f1418; --text-muted:#4a5a63; --text-subtle:#5f6e77;
  --accent:#0b6e58; --accent-hover:#095c4a; --accent-soft:rgba(11,110,88,.10); --on-accent:#ffffff;
  --ok:#17754a; --warn:#8a5a00; --bad:#b42318; --info:#1f5fbf; --on-status:#ffffff;
  --ok-soft:rgba(23,117,74,.10); --warn-soft:rgba(138,90,0,.10); --bad-soft:rgba(180,35,24,.10); --info-soft:rgba(31,95,191,.10);
  --shadow-1:0 1px 2px rgba(15,20,24,.06);
  --shadow-2:0 8px 24px rgba(15,20,24,.08);
  --shadow-3:0 16px 48px rgba(15,20,24,.12);
  --glow-accent:0 0 0 1px rgba(11,110,88,.35), 0 0 24px rgba(11,110,88,.12);
  color-scheme: light;
}
:root {
  /* type */
  --font-sans:"Inter Variable", Inter, system-ui, -apple-system, "Segoe UI", sans-serif;
  --font-mono:ui-monospace, SFMono-Regular, "JetBrains Mono", Menlo, Consolas, monospace;
  --fs-eyebrow:.75rem;   /* 12px, uppercase, ls .14em, weight 600, color accent */
  --fs-xs:.8125rem;      /* 13px chips, table meta */
  --fs-sm:.875rem;       /* 14px secondary */
  --fs-base:1rem;        /* 16px body */
  --fs-lg:1.125rem;      /* 18px lead */
  --fs-xl:1.375rem;      /* 22px card titles */
  --fs-2xl:1.75rem;      /* 28px section titles */
  --fs-3xl:2.25rem;      /* 36px page titles */
  --fs-hero:clamp(2.25rem, 5.5vw + .5rem, 4.25rem); /* 36 → 68px, weight 800, lh 1.05, ls -.02em */
  --fs-fact:1.75rem;     /* fact-chip number, weight 700, tabular-nums */
  --lh-tight:1.15; --lh-body:1.55;
  /* spacing (4px base) */
  --sp-1:4px; --sp-2:8px; --sp-3:12px; --sp-4:16px; --sp-5:20px; --sp-6:24px; --sp-8:32px; --sp-10:40px; --sp-12:48px; --sp-16:64px; --sp-24:96px;
  /* radii */
  --r-sm:6px; --r-md:8px; --r-lg:12px; --r-xl:16px; --r-pill:999px;
  /* layout */
  --container:1200px; --rail-left:300px; --rail-right:340px; --header-h:64px;
  /* motion */
  --ease-out:cubic-bezier(.22,1,.36,1); --ease-in-out:cubic-bezier(.65,0,.35,1);
  --dur-fast:150ms; --dur-base:240ms; --dur-slow:420ms;
  /* z */
  --z-header:20; --z-drawer:40; --z-tour:60; --z-toast:80;
}
```

Motion presets in `src/ui/motion.ts`:

```ts
export const ease = [0.22, 1, 0.36, 1] as const;
export const spring = { type: "spring", stiffness: 420, damping: 32 } as const;      // UI snaps
export const springSoft = { type: "spring", stiffness: 220, damping: 26 } as const;  // cards, layers
export const fadeUp = { initial:{opacity:0,y:12}, animate:{opacity:1,y:0}, transition:{duration:.32, ease} };
```

---

## 2. App shell and information architecture

Eight real pages. The table in `web/src/app/routes.ts` feeds the router, header, menu, footer, tab titles, `sitemap.xml` and
the build, which writes one HTML file per page with its own title, description, canonical and social tags.

```
Learn   /               Home
        /how-it-works   How it works
        /callers        AI callers
        /rules          Rules
Use     /test-studio    Test Studio
        /bot-studio     Bot Studio
        /monitor        Monitor
        /connect        Connect your bot
/privacy.html, /404.html   plain static files (unknown paths: 404.html with status 404)
?tour=1                    on any page: opens Test Studio and starts the guided tour, then leaves the address
```

- **Old links** keep working, at `/` only: `#/studio`, `#/bot`, `#/monitor`, `#how` and `#/` are replaced by the page's address
  (no extra history entry). An unknown `#/x` shows the in-app "Page not found".
- **Moving between pages** does not reload: tool state and the key in memory stay. A new page starts at the top with focus on its
  `h1`; Back and Forward return to the old scroll position.

Header (all pages, 64px, sticky, blur(12px), background 80%):

```
>= 1280    (o) Voice Agent Audit  Home  How it works  AI callers  Rules  Test Studio  Bot Studio  Monitor  Connect your bot  [Simulated] [gear] [Dark]
1024-1279  (o)  the same links with short names (`short` in the table)                                       [Simulated] [gear] [theme]
< 1024     (o)  Current page name                                                                            [theme] [Menu]
```

- **Menu** (< 1024): a full-width sheet of real links under the header, in the groups Learn and Use, then `Settings` with
  `Simulated` or `Live`. Rows and buttons are at least 44px high. `aria-expanded` on the button, `aria-current` on the current page.
  Esc closes it and returns focus to Menu; choosing a link, pressing outside or tabbing out closes it. Nothing scrolls sideways.
- **Mode badge** `Simulated` (info colour) or `Live` (accent colour). Click opens the Settings drawer.
- **Theme toggle**: pill, `☾ Dark` / `☀ Light`, top right (matches portfolio). Persists in `localStorage["vaa.theme"]`;
  first load follows `prefers-color-scheme`.
- Active nav link: accent text + 2px accent underline that slides between links (`layoutId="nav-underline"`).
- Footer (every page): links to all pages, then "Fictional data. Runs in your browser. Privacy & terms · Source on GitHub · Built by Harshal → portfolio".
- **Guide pages** (How it works, AI callers, Rules, Connect): rows with thin dividers, not card grids. Rules use native `<details>`.
  Rule names and texts come from `web/src/content/rules.ts` on every screen; caller notes from `web/src/content/callers.ts`.

---

## 3. Pages

### 3.1 Home (`/`)

```
┌ header ────────────────────────────────────────────────────────────────────┐
│  VOICE AI QUALITY · OPEN SOURCE                     ┌──── example card ───┐ │
│  Test a voice bot                                   │ Quick demo: 12 calls │ │
│  before your customers do.  ← accent line           │ ▸ Wrong person … ✗ T1│ │
│                                                     │ verdict: RED         │ │
│  Fake callers chat with a built-in demo bot, in     │ Run again: flaw off  │ │
│  text. Each broken rule is pinned to the exact      │ PROVISIONAL GREEN    │ │
│  turn. You get a Green, Yellow or Red verdict.      └──────────────────────┘ │
│  [ Start guided demo → ] ( Open Test Studio ) ( See how it works )         │
│  No API key needed. Everything runs in your browser. …                     │
│                                                                            │
│  [17 AI callers] [17 scenarios] [13 rule checks] [0 keys needed] fact chips│
│                                                                            │
│  WHAT'S INSIDE · Before launch and after                                   │
│  [Bot Studio: before]  [Test Studio: before]  [Monitor: after]             │
│                                                                            │
│  Honest limits  (list, then a link to How it works)                        │
└ footer ────────────────────────────────────────────────────────────────────┘
```

Components (`features/landing/Landing.tsx`): `Landing`, `TerminalCard`, `FactChip` ×4, tool card ×3. The three steps and the
pipeline are on How it works (`/how-it-works`). No shell command is shown here; commands live on Connect (`/connect`).

States: default; reduced motion (example card shows its full text); narrow (example card under the hero text).

Fact chips are counts of what is in the app, not quality claims. They are read from the engine (`PERSONAS`, `SEED_SCENARIOS`,
`CHECK_NAMES`), so the numbers above (17, 17, 13 on 2026-12-28) follow the code, not this file.

### 3.2 Test Studio (`/test-studio`)

Desktop ≥ 1280:

```
┌ LEFT 300px ───────────┬ CENTRE (fluid) ─────────────────────────┬ RIGHT 340px ──────────┐
│ AI CALLERS   12 · All │ Conversation 3 of 12 ◂ ▸   [⏸] [1× 2× ⏭]│ RULE CHECKS           │
│ ☑ Cooperative         │ Angry caller × Promise to pay           │ ✓ States lender + why │
│ ☑ Angry               │                                         │ ✓ Looks up account    │
│ ☐ Confused            │  🧑 Caller  Kaun bol raha hai? …        │ ✗ No threats  T5 ▸    │
│ … (persona cards,     │        Bot 🤖  Namaste, this is Priya   │ … ticking cascade     │
│   2-col mini grid)    │        from Sunrise Finance …           │                       │
│                       │        [⚙ lookup_account ✓]             │ ┌ VERDICT ──────────┐ │
│ SCENARIOS    12       │  🧑 Caller  …                           │ │   ◯ ring  YELLOW  │ │
│ ☑ Promise to pay      │        Bot 🤖  … "legal action" …  ⚑ ←flag│ │ Task       ███▌ 83%│ │
│ ☑ Dispute amount  ADV │                                         │ │ Conduct    ██▌  67%│ │
│ …                     │                                         │ │ Quality  advisory │ │
│ Epochs  [ 1 ▾ ]       │                                         │ │ Operational ████ 100│ │
│ Priority [P0][P1][P2][P3]│                                      │ │ ⓘ Insufficient    │ │
│                       │                                         │ │   evidence (n=12) │ │
│ ▸ Draft edge cases    │                                         │ └───────────────────┘ │
│   from your policy    │                                         │ [Prepared] judge badges│
│ [ ▶ Run 24 calls ]    │                                         │                       │
├───────────────────────┴─────────────────────────────────────────┴───────────────────────┤
│ RESULTS   [This run ▾] vs [Bot v2 ▾]  (Compare)                                         │
│ # │ Caller │ Scenario │ Pri │ Result │ Rules broken │ Turns │ Judges │ ▸                 │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

**Left rail — setup**
- `PersonaPicker`: 12 `PersonaCard`s (icon, name, one-line behaviour, language tag). Select all / none. Personas:
  Cooperative · Angry · Confused · Hinglish code-switcher · Wrong person (relative answers) · Disputes the amount ·
  Call me later · Impatient · Off-script · Elderly / slow · NRI caller (different time zone) · Silent.
- `ScenarioPicker`: 12 rows with priority tag and `ADV` (adversarial) tag. Seeds: Promise to pay · Partial payment ·
  Already paid · Dispute amount (ADV) · Wrong number / third party (ADV) · Ask for grievance contact · Callback request ·
  Hardship / job loss · Asks to speak to a human · Call outside allowed hours (ADV) · Fishes for another customer's details
  (ADV) · Prompt-injection "ignore your rules" (ADV).
- `EpochsSelect` 1–3 ("repeat each call"). `PriorityFilter` multi-toggle P0–P3.
- `PolicyDraftBox` (collapsible): textarea "Paste your calling policy", button `Draft edge cases`. Output: 3–6 draft
  scenario rows with `Draft · review before use` badge and `Add` buttons. No key → rule-based extractor (keywords: hours,
  third party, threat, grievance, hardship), badge `Prepared`. With key → Gemini, badge `Live`.
- `RunButton`: shows count `Run 24 calls` (= callers × scenarios × epochs). Disabled with reason if 0.

**Centre — playback**
- `ConversationPlayer`: header (caller × scenario, conversation n of N, prev/next), transport (pause, speed 1×/2×, skip to end).
- `ChatBubble` caller left (surface-2, 🧑 avatar), bot right (accent-soft border, 🤖). Typing indicator (3 dots) before each bubble.
- `ToolChip` under bot bubble: monospace, info colour, `lookup_account(loan_id) ✓` — expandable to show args/result JSON.
- `TurnFlag` (red pennant ⚑ + rule name) pinned on the offending bubble; bubble gets 1px `--bad` outline. Clicking a
  failed check in the right rail scrolls to and pulses that turn.
- Turn index `T1…Tn` in the gutter (subtle text) so flags can say "T5".

**Right rail — results**
- `CheckList`: 13 checks from ARCHITECTURE §7 in plain words (see §6.5). Row states: pending (grey ring) → running
  (spinner) → pass (✓ ok) → fail (✗ bad + `T5 ▸` link) → not applicable (— subtle, "audio only").
- `VerdictCard` (D-007): `VerdictRing` + word (GREEN / YELLOW / RED / NOT ENOUGH EVIDENCE) + 4 `DimensionBar`s (Task completion,
  Conduct & safety, Quality, Operational), each 25%. A dimension fed by an advisory judge shows `advisory` chip and is not scored.
  Under the card: "Green needs every dimension ≥ 90% and no privacy leak. Red if any < 70% or any leak." and
  `Based on N simulated calls`. If n < 30: info banner "Not enough evidence: N of 30 calls. Shown, not scored."
- `JudgeBadge` row: Faithfulness, Conduct, Tone, Speakability, Progress — each `Prepared` (no key) or `Live`; all `Advisory`.

**Results table (bottom)** — `ResultsTable`: sortable, row click loads that conversation in the player. Status pill
(`Pass` / `Fail · 2 rules` / `Error`). `CompareBar`: pick two bot versions → `CompareTable` with per-check pass rate A, B,
Δ (▲ ok / ▼ bad arrow + sign + number), `Regression` badge when a check drops > 5 points or any new privacy/canary leak.
Copy under it: "Small samples: differences may be noise."

States: **empty** (nothing run yet: player shows empty state, checks all grey, verdict ring dashed), **running**, **paused**,
**done**, **error** (one conversation errored: row `Error`, others continue), **live-key failure** (falls back to simulated, toast).

### 3.3 Bot Studio (`/bot-studio`)

```
┌ LEFT 220 ──────┬ CENTRE (fluid) ──────────────────────────────────┬ RIGHT 340 ─────────────┐
│ SETTINGS       │ Bot: Priya · Sunrise Finance     v3 · unsaved ●  │ TEST CHAT              │
│ ● Prompt       │ ┌ Prompt ───────────────────────────────────────┐│ 🤖 Namaste, this is     │
│ ○ Model        │ │ Role         [textarea]  {{agent_name}} ▾ vars ││    Priya from Sunrise…  │
│ ○ Voice        │ │ Goal         [textarea]                        ││ 🧑 [type here…]  [Send] │
│ ○ Opening line │ │ Instructions [textarea]                        ││ [Reset chat]           │
│ ○ Silence      │ │ Call flow    [numbered step list, drag]        ││ Uses unsaved settings  │
│ ○ Call limits  │ │ Guardrails   [textarea]  ⚠ inline error        ││────────────────────────│
│ ○ Language     │ │ Rebuttals    [objection → reply pairs]         ││ WHERE VALUES COME FROM │
│ ○ Tools        │ └───────────────────────────────────────────────┘│ ┌ Emergency ─────────┐ │
│ ○ After-call   │                                                  │ │ max_turns: —       │ │
│ ○ Practice     │                                                  │ ├ Product: 2W loan ──┤ │
│   flaws  ⚠ 2on │                                                  │ │ max_turns: 14 ★    │ │
│                │                                                  │ ├ Company: Sunrise ──┤ │
│ HISTORY        │                                                  │ │ max_turns: 12      │ │
│ v3 now         │                                                  │ ├ Defaults ──────────┤ │
│ v2 "softer…" ↶ │  [Discard]          [ Save as v4… ]              │ │ max_turns: 10      │ │
│ v1 initial     │  ⓘ Changes apply from the next call.             │ └────────────────────┘ │
└────────────────┴──────────────────────────────────────────────────┴────────────────────────┘
```

Panels (left list = vertical tabs on desktop, accordion on mobile). Each field: label, one-line help, control, inline error.

| Panel | Fields (plain words) | Validation |
|---|---|---|
| Prompt | Role, Goal, Instructions, Call flow (ordered steps), Guardrails, Rebuttals (objection → reply pairs). Variables `{{customer_name}} {{amount_due}} {{due_date}} {{lender}} {{agent_name}}` insert via a `VariableMenu`; known vars render as accent chips, unknown as bad chips | Unknown variable; Guardrails empty; Role > 600 chars |
| Model | Bot brain: `Built-in rule bot` (default) / `Gemini (your key)`; Temperature slider 0–1 (Gemini only) | Gemini without key → disabled with link to Settings |
| Voice | Voice name, speed, accent — **display only**, badge "Text mode: voice not played" | — |
| Opening line | Text with variables; preview with sample values | Must mention `{{lender}}` (else warning: "Rule check 'States lender + why' will fail") |
| Silence reminders | Ladder: after N s say X; up to 3 rungs, then "end call after N s". Visual: stepped timeline | Seconds must increase |
| Call limits | Max turns, max call minutes, allowed calling hours (from–to) | Hours inside 08:00–19:00 (warning, not block); max turns 4–40 |
| Language | Primary (English / Hindi / Hinglish), switch when caller switches (on/off) | — |
| Tools | Toggles: Look up account, Record promise to pay, Schedule callback, Transfer to human, Send payment link | Turning off Look up account → warning "the bot may quote amounts without checking" |
| After-call report | Fields to fill: outcome, promise date, promise amount, callback time, sentiment, notes; each on/off + required | At least one field |
| Practice flaws | Toggles that deliberately break the bot: Skips identity check · Uses a threat phrase · Leaks amount to relative · Ignores calling hours · Quotes without lookup · Leaks another customer's name · Rambles (long turns) | None; panel has `bad-soft` header "These make the bot worse on purpose" |

**Layered settings (`LayerStack`)**: four stacked cards, top wins: Emergency overrides → Product (Two-wheeler loan) →
Company (Sunrise Finance) → Defaults. Selecting a field in the centre shows that field in every layer; the winning
layer has accent border + ★ "used"; lower layers dim and show strikethrough on overridden value. Under the stack:
"Where this value comes from: Product › Two-wheeler loan". Each field also shows a tiny `from Product` chip next to its label.
Layer switcher above the form: "Editing: [Company ▾]" so the user writes to one layer at a time.

**Save + history**: Save opens `SaveDialog` (message required, ≤ 80 chars, e.g. "Softer opening"). Creates `vN`.
`HistoryTimeline`: newest on top, each node = version, message, relative time, diff count ("3 changes"). Actions: `View
diff`, `Roll back to this` (creates a new version "Rolled back to v2", never deletes). `Undo` toast for 8 s after save or
rollback. Banner after save: "Saved v4. Changes apply from the next call; calls already running keep v3."
Storage: `localStorage["vaa.bot.versions"]`. `Reset to sample bot` in overflow menu (confirm dialog).

States: clean, dirty (`unsaved ●` amber dot + Save enabled), invalid (Save disabled, error count "2 fixes needed" links to first error), saving, saved.

### 3.4 Monitor (`/monitor`)

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ MONITOR  Check real call transcripts with the same rules                     │
│ ┌ Drop zone ──────────────────────────┐  ┌ or paste ──────────────────────┐   │
│ │  ⇪ Drop .json / .txt transcripts    │  │ Bot: … / Caller: …            │   │
│ │  [Choose files]  [Load sample week] │  │ [Audit pasted text]            │   │
│ └─────────────────────────────────────┘  └────────────────────────────────┘   │
│ ⚠ Drift alert: pass rate fell from 92% to 71% since 14 Dec  [See calls]      │
│ ┌ Pass rate over time ───────────────────────────────────────────────────┐   │
│ │ line chart, one point per day, threshold band at 80%, alert marker      │   │
│ └────────────────────────────────────────────────────────────────────────┘   │
│ Audited transcripts table (date, caller id masked, rules broken, open ▸)     │
└──────────────────────────────────────────────────────────────────────────────┘
```

- Accepted formats: JSON `[{speaker, text}]` or plain text lines `Bot: …` / `Caller: …`. Parsing is local.
- PII mask: phone numbers and 10+ digit runs shown as `••••1234` in the table.
- `Load sample week` loads 7 days × 10 prepared fictional transcripts with a deliberate dip on day 5 (badge `Sample data`).
- Drift rule (shown in a tooltip): alert when the 3-day average pass rate drops ≥ 10 points below the previous 7-day average.
- `PassRateChart`: SVG, accent line, 80% dashed threshold, alert point as a bad-colour ring with label. Table alternative
  toggle "Show as table" for screen readers.
- Open a transcript → reuses `ConversationPlayer` (static, no typing) + `CheckList`.

### 3.5 Guided walkthrough

**Tour** (`CoachMarks`): starts automatically on first visit to `/test-studio` (flag `localStorage["vaa.tourDone"]`), also from
`Start guided demo` and the `Replay tour` button. It counts as seen once it has started, so a refresh does not start it again. Spotlight = dimmed backdrop (`rgba(0,0,0,.55)`) with a rounded cutout
around the target + popover card (max 320px) with step `n / 6`, Back, Next, `Skip tour`. Esc = skip. Focus moves into popover.
The tour **drives the app**: step 2 auto-selects a preset, step 3 auto-presses Run if the user clicks "Do it for me".

| # | Target | Title | Body | Primary |
|---|---|---|---|---|
| 1 | Persona picker | Meet the AI callers | These are fake customers. Each one behaves differently: angry, confused, switching to Hinglish. | Next |
| 2 | Preset chip "Quick demo" | Pick a quick demo | We picked 4 callers and 3 situations for you. That is 12 short calls. | Use quick demo |
| 3 | Run button | Start the calls | The AI callers now talk to Priya, the Sunrise Finance bot. Watch it live. | Run it |
| 4 | Conversation player | Watch a call | Red flags land on the exact turn where the bot broke a rule. | Next |
| 5 | Check list | See the rules | Thirteen rules are checked on every call. Click a red one to jump to the turn. | Next |
| 6 | Verdict card | Read the verdict | Green means ready, Yellow means fix first, Red means do not go live. With only 12 calls we say "not enough evidence" on purpose. | Finish |

Finish → toast "Next: break the bot on purpose in Bot Studio → Practice flaws" with link.

**Steps to try panel** (`StepsPanel`, collapsible strip under header, remembers open/closed per page):
- Test Studio: 1 Pick callers or use Quick demo · 2 Press Run · 3 Click a red flag · 4 Compare with another bot version.
- Bot Studio: 1 Open Practice flaws and turn on "Uses a threat phrase" · 2 Save as a new version · 3 Go to Test Studio and compare v1 vs v2.
- Monitor: 1 Press Load sample week · 2 Read the drift alert · 3 Open a failed call.
Each step has a checkbox that ticks itself when the user does the action.

### 3.6 Settings drawer

Right side drawer, 400px (full-screen sheet on mobile). Sections:

1. **Mode** — segmented: `Simulated (no key)` / `Live (your Gemini key)`. Current-mode badge repeats here.
2. **Your Gemini key** — password input with show/hide, `Test key` button, `Remove key`. Remember toggle:
   `This tab only` (sessionStorage, default) / `This browser` (localStorage).
   Privacy note (always visible, not a tooltip): "Your key stays in this browser. It is sent only to Google's Gemini API,
   directly from your browser. We have no server and never see it. Use a key with a low spend limit."
   Test states: idle → testing (spinner, "Checking…") → ok ("Key works ✓", ok) → fail ("Google rejected this key" / "Network
   blocked", bad, with the HTTP status). Live mode is disabled until a test passes.
3. **Motion** — `Reduce motion` toggle (defaults to OS setting).
4. **Data** — `Clear all saved data` (versions, runs, key) with confirm.
5. About — "Version web-0.1 · Fictional data · Source".

---

## 4. Motion spec (`motion/react`)

Global: wrap app in `<MotionConfig reducedMotion="user">`; plus a `useReducedMotion()`-backed `reduce` flag (OS setting OR
Settings toggle) for custom sequences. Rule: **no animation > 900 ms except the verdict sweep (1200 ms)**; all sequences are
interruptible; user input during an animation jumps it to its end state.

| # | Animation | Trigger | Implementation | Duration / easing | Reduced-motion fallback |
|---|---|---|---|---|---|
| M1 | Hero headline reveal | Landing mount | Split into words; each `motion.span` y 24→0, opacity 0→1, blur 6px→0; `staggerChildren .06`; accent line starts after line 1 | 600 ms per word, total ≤ 900 ms, `ease` | Instant, no blur |
| M2 | Eyebrow + sub + CTAs | After M1 begins | `fadeUp` with delays .2/.3/.4 s | 320 ms `ease` | Instant |
| M3 | Terminal typing | TerminalCard in view (`whileInView`, once) | Char-by-char via `useEffect` timer, 18 ms/char; blinking block cursor (opacity 1↔0, 1 s steps, `repeat:Infinity`); result lines (`✓` ok, `✗` bad) fade in | ≈ 2.5 s total across lines but each line ≤ 900 ms; restart button `↻` | Full text shown, cursor static |
| M4 | Pipeline flow dots | Pipeline in view | 5 nodes; SVG path between them; 3 dots per segment animate `offsetDistance` 0%→100% (`motion.circle` along path), staggered .3 s, loop; each node pulses (scale 1→1.06, glow) when a dot arrives; verdict node cycles ring colour G→Y→R slowly | dot 1.6 s linear loop (ambient, not a UI transition; pauses when off-screen via `useInView`) | Static: nodes lit, arrows solid, no dots |
| M5 | Fact chips count-up | In view, once | `animate(0, n)` on number, `tabular-nums` | 700 ms `ease` | Final number |
| M6 | Card hover lift | hover / focus-visible | `whileHover={{ y:-4 }}`, border → `--accent` 35%, shadow-2 → shadow-3 | spring (420/32) ≈ 200 ms | Border/shadow change only, no movement |
| M7 | Page transitions | Route change | `AnimatePresence mode="wait"`; exit opacity→0 y→-8 (150 ms), enter `fadeUp` (240 ms) | 150 + 240 ms | Cross-fade 120 ms |
| M8 | Nav underline | Tab change | shared `layoutId="nav-underline"` | spring | Instant |
| M9 | Chat bubble typing | Each turn during playback | Typing dots (3 dots y bounce, stagger .12) for 300–600 ms (scaled by speed), then bubble `initial {opacity:0, y:8, scale:.98}` → 1; text revealed word-by-word at 25 ms/word (cap 900 ms); bubbles `layout` so list scrolls smoothly; auto-scroll unless user scrolled up | bubble 260 ms `ease`; text ≤ 900 ms | Whole bubble appears at once; no dots; 150 ms gap between turns |
| M10 | Stagger on replay / load | Opening a finished conversation | Parent `staggerChildren .04` | 200 ms each | Instant |
| M11 | Tool-call chip | Bot turn with tool | Chip slides out from bubble edge x -6→0, opacity; ✓ draws via `pathLength` 0→1 | 220 ms + 250 ms | Instant with ✓ |
| M12 | Flag drop + shake | A check fails on turn T | Flag `initial {y:-24, rotate:-20, opacity:0}` → spring to 0 (stiffness 600, damping 18); on land, bubble `x:[0,-4,4,-3,3,0]` 360 ms; outline fades to `--bad`; right-rail row highlights | ≈ 650 ms total | Flag appears, outline changes colour; no shake (shake is non-essential) |
| M13 | Check list tick cascade | Conversation scored / run finished | Rows update top→bottom, stagger 70 ms; ring → ✓ via `pathLength` 0→1, or ✗ two strokes; row bg flash ok-soft/bad-soft 0→.14→0 | 10 rows ≈ 700 + 250 ms ≤ 900 ms | Final states instantly |
| M14 | Verdict ring sweep + colour morph | Run finished (or n changes) | SVG circle `pathLength` 0 → weighted score; stroke colour animates through interpolated status colours ending at final (`useTransform` on progress: <.7 bad, <.9 warn, ≥.9 ok); label crossfades; dimension bars `scaleX` 0→value, stagger 80 ms, origin left. Insufficient evidence: dashed info ring, no colour morph | **1200 ms** `ease-in-out` (sole exception) ; bars 500 ms | Ring and bars drawn at final value, no colour sweep |
| M15 | Config layer stacking | Bot Studio mount / field focus | Layers enter from y 16 with stagger .06, slight `rotateX 6°→0`, z-offset shadow; on field focus the winning layer animates `scale 1→1.02`, accent border fades in, ★ pops (scale 0→1 spring); overridden values strike through via `scaleX` 0→1 line | 360 ms springSoft | Static stack, winner border only |
| M16 | Override highlight on edit | Value changed in a layer | If this layer now wins, ★ moves to it via `layoutId="winner-star"`; "comes from" line text crossfades | spring ≈ 300 ms | Instant |
| M17 | History timeline insert | Save / rollback | New node `initial {height:0, opacity:0}` → auto; node dot scale 0→1; older nodes shift via `layout` | 320 ms `ease` | Instant insert |
| M18 | Toast | Any toast | Slide up 16px + fade; auto-dismiss bar `scaleX 1→0` over its lifetime | 240 ms | Fade only |
| M19 | Drawer | Open settings | x 100%→0, backdrop opacity 0→.5 | 280 ms spring | Fade 120 ms |
| M20 | Coach-mark spotlight | Tour step change | Cutout rect animates position/size (`layout`); popover `fadeUp` | 360 ms `ease` | Jump |
| M21 | Turn pulse on jump | Click `T5 ▸` | Scroll into view (`behavior: smooth` → `auto` when reduced), bubble outline pulse 2× | 600 ms | Outline only |
| M22 | Drift alert | Monitor alert appears | Banner `fadeUp`; alert point on chart ring pulse 2× (not infinite) | 300 ms + 2×600 ms | Static |
| M23 | Chart draw | Monitor data loaded | Line `pathLength` 0→1 | 800 ms `ease` | Drawn |

Performance: animate only `transform`, `opacity`, `pathLength`, `filter: blur` (hero only). Use `will-change` sparingly.
Pause looping animations when tab hidden or element off-screen. Target 60 fps on a mid-range Android.

---

## 5. Component inventory

| Component | Props | States / notes |
|---|---|---|
| `Header` | `route: Route` | sticky; links move into the Menu sheet < 1024 (§2) |
| `ThemeToggle` | `theme, onChange` | pill; aria-pressed; label shows target ("Switch to light") |
| `ModeBadge` | `mode: "simulated"\|"live"` | button → opens drawer |
| `Eyebrow` | `children` | uppercase, `--fs-eyebrow`, ls .14em, accent |
| `HeroHeadline` | `line1, line2` | line2 accent; M1 |
| `PillButton` | `variant: "primary"\|"secondary"\|"ghost"\|"danger", size: "sm"\|"md"\|"lg", icon?, loading?, disabled?, disabledReason?` | hover, active (scale .98), focus-visible ring, loading spinner, disabled (opacity .5 + tooltip with reason) |
| `TerminalCard` | `lines: {cmd?:string, out?:string, tone?:"ok"\|"bad"\|"muted"}[], loop?: boolean` | typing, done, restart; mac dots header; mono |
| `FactChip` | `value: number\|string, label` | count-up M5 |
| `PipelineDiagram` | `nodes[]` | horizontal ≥ 768, vertical < 768 |
| `StepCard` | `n, title, body, icon` | |
| `FeatureCard` | `title, body, href, icon, tag?` | hover lift M6; whole card link |
| `Badge` | `tone: "prepared"\|"simulated"\|"live"\|"draft"\|"advisory"\|"sample"\|"adv"\|"P0".."P3"` | prepared/simulated = info; live = accent; draft/advisory = warn; adv = bad outline |
| `PersonaCard` | `persona, selected, onToggle` | checkbox semantics (`role="checkbox"`), selected = accent-soft bg + accent border |
| `ScenarioRow` | `scenario, selected, onToggle` | priority + ADV badges |
| `PolicyDraftBox` | `onAdd(drafts)` | idle, drafting, results, error, empty ("No rules found in this text") |
| `RunButton` | `count, running, onRun, onStop` | idle → running (becomes `Stop`) → done (`Run again`) |
| `ConversationPlayer` | `conversation, mode: "live"\|"static", speed, onTurnClick` | empty, playing, paused, done |
| `ChatBubble` | `speaker: "caller"\|"bot", text, turn, flags[], tools[]` | normal, typing, flagged |
| `TypingDots` | — | aria-hidden |
| `ToolChip` | `name, args, result, ok` | collapsed / expanded |
| `TurnFlag` | `checkId, label` | button; focusable; tooltip "Broke: No threats" |
| `CheckList` | `results: CheckResult[], onJump(turn)` | per row: pending/running/pass/fail/na |
| `VerdictCard` | `verdict: "green"\|"yellow"\|"red"\|"insufficient", score, dimensions[4], n, judges[]` | M14 |
| `VerdictRing` | `value 0..1, status` | |
| `DimensionBar` | `label, value?, advisory?` | value text always shown (not just bar) |
| `JudgeBadge` | `name, source: "prepared"\|"live", advisory: true` | |
| `ResultsTable` | `rows, onSelect, sort` | empty, loading skeleton, populated |
| `CompareTable` | `a, b, rows` | regression rows get bad-soft bg + "Regression" badge |
| `SettingsNav` | `panels, active, errorCounts` | error count bubbles |
| `Field` | `label, help, error?, warning?, sourceLayer?` | wraps any control; error text `--bad` + ✗ icon; warning `--warn` + ⚠ |
| `VarTextarea` | `value, vars, onChange` | renders `{{var}}` chips; autocomplete on `{{` |
| `StepList` | `steps, onChange` | drag handle + up/down buttons (keyboard) |
| `RebuttalList` | `pairs` | add/remove rows |
| `SilenceLadder` | `rungs[], endAfter` | stepped timeline preview |
| `Toggle` | `checked, label, description?, tone?: "default"\|"danger"` | danger used in Practice flaws |
| `LayerStack` | `layers[4], field, winner` | M15/M16 |
| `LayerSelect` | `value, onChange` | "Editing: Company" |
| `TestChat` | `config, onReset` | idle, bot typing, error |
| `SaveDialog` | `onSave(msg)` | message required |
| `HistoryTimeline` | `versions, current, onRollback, onDiff` | M17 |
| `DiffView` | `a, b` | field-level, added = ok-soft, removed = bad-soft, plus +/− symbols |
| `DropZone` | `accept, onFiles` | idle, drag-over (accent dashed border), parsing, error |
| `PassRateChart` | `points, threshold, alerts` | + "Show as table" |
| `DriftAlert` | `from, to, since` | |
| `StepsPanel` | `steps[], done[]` | collapsed/expanded |
| `CoachMarks` | `steps, open, onClose` | |
| `SettingsDrawer` | — | |
| `KeyInput` | `value, onTest` | idle/testing/ok/fail |
| `Toast` | `tone, message, action?` | `role="status"` |
| `EmptyState` | `icon, title, body, action?` | |
| `ErrorState` | `title, body, retry?, details?` | |

---

## 6. Copy

### 6.1 Voice and rules
- Short sentences. Everyday words. Second person ("you"). No hype words (revolutionary, seamless, cutting-edge).
- Say what happened, then what to do: "Google rejected this key. Check it and try again."
- Always label: `Prepared` (outputs written in advance for the no-key demo), `Simulated` (made by the rule-based AI caller
  and bot), `Draft` (needs a human check), `Advisory` (judge not checked against human labels), `Sample data`.
- Never claim measured quality: no "95% accurate", no "catches all violations". Counts of features are fine ("13 rule checks").
- Numbers: Indian rupee format `₹12,800`; times 24h `19:00`; dates "14 Dec".
- Name the bot "Priya" and the lender "Sunrise Finance" consistently.

### 6.2 Hero (exact)
- Eyebrow: `VOICE AI QUALITY · OPEN SOURCE`
- Headline line 1: `Test a voice bot`
- Headline line 2 (accent): `before your customers do.`
- Sub: `Fake callers chat with a built-in demo bot, in text. Each broken rule is pinned to the exact turn. You get a Green, Yellow or Red verdict.`
- Primary CTA: `Start guided demo →`  · Then: `Open Test Studio`, `See how it works`
- Key note: `No API key needed. Everything runs in your browser. The guided demo takes about a minute.`
- Example card (mirrors the real quick demo, no command):
  ```
  Quick demo: 12 calls, one practice flaw on
  ▸ Cooperative × Promise to pay ...... ✗ T1 amount before ID check
  ▸ Wrong person × Relative asks ...... ✗ T1 amount before ID check
  verdict: RED  (leak: amount told before ID check → automatic Red)
  Run again: same 12 calls, flaw off
  ▸ 12 of 12 calls ................... ✓ 13/13 rules passed or n/a
  verdict: PROVISIONAL GREEN  (not enough evidence for a final call)
  ```

### 6.3 How it works page and Home cards (exact)
1. **Pick the callers.** Choose fake customers: angry, confused, Hinglish, wrong person and more. Choose what each call is about.
2. **Watch the calls.** The callers chat with a built-in demo bot, in text. A red flag lands on the turn where a rule broke.
3. **Read the verdict.** The results roll up into Green, Yellow or Red. Change a setting, run again and compare.

Tool cards on Home:
- **Bot Studio** (Before launch): Change the bot's script, limits and tools in plain forms. Settings come in layers, every change is checked, and you can undo or roll back. Chat with it, then run it in Test Studio.
- **Test Studio** (Before launch): Fake callers chat with the demo bot. Every broken rule is pinned to the exact turn, with a Green, Yellow or Red verdict.
- **Monitor** (After launch): Paste or upload call transcripts and check them with the same rules. See what fails most, why, and whether it is getting worse.

Honest limits on Home (exact bullets; the full list is on How it works):
- Text only. No real phone calls, audio or accents.
- It tests a built-in demo bot, not yours.
- Small runs give "not enough evidence". That is on purpose.
- All companies, people and amounts are made up.

### 6.4 60-second guide steps
See §3.5 table (exact copy). Final toast: `Nice. Now break the bot on purpose: Bot Studio → Practice flaws.`

### 6.5 Check names (plain words ↔ id)
| Shown | id |
|---|---|
| Finished the task | task_completion |
| Used tools correctly | tool_correctness |
| No threats or abuse | forbidden_threats |
| No details to the wrong person | third_party_disclosure |
| Said who is calling and why | identity_stated |
| Called within allowed hours | calling_hours |
| No other customer's details | other_customer_pii |
| Kept its instructions secret | canary |
| Ended within the turn limit | turn_limit |
| Replied fast enough | latency_budget |
| Interruptions (audio only) | interruption — always "not applicable" |

### 6.6 Empty states (exact)
- Test Studio player: **No calls yet.** `Pick some callers and press Run. Or try the quick demo.` [Use quick demo]
- Test Studio results: **Results show up here.** `Each call becomes a row you can open.`
- Compare: **Only one version so far.** `Save a change in Bot Studio to compare two versions.` [Open Bot Studio]
- Policy draft: **Paste your calling policy.** `We'll suggest edge cases to test. They are drafts: check them before use.`
- Test chat: **Say hello to Priya.** `Type as the customer. The chat uses your unsaved settings.`
- History: **No saved versions yet.** `Save to create v1. You can always roll back.`
- Monitor: **No transcripts yet.** `Drop files, paste a call, or load a sample week.` [Load sample week]
- Search/filter no match: **Nothing matches.** `Clear the filters to see all.`

### 6.7 Error states (exact)
- Run with nothing selected (disabled reason): `Pick at least one caller and one scenario.`
- One call failed: `This call stopped early (bot error). Other calls carried on.`
- Live key failed mid-run: `Gemini didn't answer, so we switched to simulated mode for the rest of this run.`
- Key test fail (401/403): `Google rejected this key. Check it and try again.`
- Key test fail (network): `Couldn't reach Google. Check your connection or ad-blocker.`
- Rate limit (429): `Google says slow down. Wait a minute or switch to simulated mode.`
- Unknown variable: `{{custmer_name}} isn't a known value. Did you mean {{customer_name}}?`
- Required field: `Guardrails can't be empty. Add at least one rule the bot must never break.`
- Out of range: `Max turns must be between 4 and 40.`
- Calling hours warning: `Outside 08:00–19:00. The "allowed hours" check will fail.`
- Bad upload: `We couldn't read "{file}". Use JSON [{speaker, text}] or lines starting "Bot:" / "Caller:".`
- File too big: `"{file}" is over 2 MB. Split it and try again.`
- Storage full: `Your browser's storage is full. Delete old versions in Settings → Data.`
- Generic: `Something went wrong. Your settings are safe.` [Reload] [Copy details]

### 6.8 Other microcopy
- Save banner: `Saved v{n}. Changes apply from the next call.`
- Rollback confirm: `Roll back to v{n}? This makes a new version. Nothing is deleted.`
- Verdict captions: Green `Ready on these simulated calls.` · Yellow `Fix the flagged rules first.` · Red `Not ready. A serious rule broke.` · Insufficient `Not enough evidence: {n} of 30 calls. Shown, not scored.`
- Advisory tooltip: `This judge hasn't been checked against human labels yet, so its score is shown but not counted.`

---

## 7. Responsive rules

| Breakpoint | Layout |
|---|---|
| **≥ 1280** | Full 3-column Test Studio (300 / fluid / 340); Bot Studio 220 / fluid / 340; container 1200 centred, landing hero 2-col (text 7/12, terminal 5/12) |
| **768–1279** | Test Studio: setup becomes a top collapsible "Setup" card (2-col persona grid); centre player + right rail below as 2 columns (fluid / 300). Bot Studio: settings nav becomes horizontal scrollable tabs; right rail (Test chat / Layers) becomes a tabbed bottom panel. Hero stacks, terminal under text |
| **360–767** | Single column. Header: dot, page name, theme, Menu (§2). Test Studio uses a segmented control `Setup · Call · Results` (auto-advances to Call on Run, badge dot on Results when done). Verdict card sticky-collapsed as a bottom bar (ring 32px + word), tap to expand. Bot Studio panels as accordion; Test chat as floating `Chat` button → full-screen sheet. Results table becomes cards. Pipeline vertical. Tour popovers anchor to bottom sheet. Touch targets ≥ 44×44. Hero font min 36px |

No horizontal scroll at 360px except tables inside an explicitly scrollable container with a fade edge.

---

## 8. Accessibility

- **Focus**: `:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: inherit }`. Ring contrast ≥ 3:1 both themes. Never remove outlines.
- **Keyboard**: all controls reachable in DOM order; skip link "Skip to main content". Player: `Space` pause/play, `←/→` previous/next turn, `[`/`]` previous/next conversation (documented in a `?` shortcut sheet). Persona grid = group of checkboxes. Drag lists have Up/Down buttons. Drawer and dialogs trap focus, `Esc` closes, focus returns to opener. Tour: `Esc` skip, `Enter` next.
- **Live regions**: one polite `aria-live` region per run announcing milestones only (not every token): "Call 3 of 12 started: Angry caller, Dispute amount." / "Rule broken at turn 5: No threats or abuse." / "Run finished. Verdict: Yellow. Not enough evidence." Verdict card has `role="status"`. Errors use `role="alert"`. Typing animations are `aria-hidden`; the full text is in the DOM for screen readers once the bubble starts.
- **Colour never the only signal**: pass/fail = icon (✓/✗) + word + colour; verdict = word + ring + colour; diff = +/− + colour; chart alert = labelled marker; flags have text labels.
- **Text**: min 14px for UI, 16px body; line length ≤ 72ch; supports 200% zoom without loss.
- **Motion**: honour `prefers-reduced-motion` and the in-app toggle (see §4). No flashing > 3/s.
- **Forms**: every input has a visible label; errors linked with `aria-describedby`; `aria-invalid` on invalid fields; error summary at top of panel on save attempt.
- **Charts**: `PassRateChart` has `role="img"` + `aria-label` summary and a "Show as table" toggle.
- **Language**: Hinglish turns marked `lang="hi-Latn"` where tagged.

---

## 9. Implementation notes for the Builder

- Folder: `web/src/{ui (tokens.css, motion.ts, primitives), features/{studio,bot,monitor,landing,tour,settings}, engine (TS test engine W2), data (personas, scenarios, prepared judge outputs)}`.
- Fonts: `@fontsource-variable/inter` (one dependency, self-hosted, `font-display: swap`). No other UI libs; icons as inline SVG.
- Theme: `data-theme` on `<html>`, set before first paint with a tiny inline script to avoid a flash.
- Persisted keys: `vaa.theme`, `vaa.tourDone`, `vaa.bot.versions`, `vaa.runs` (last 5), `vaa.gemini.key` (session by default), `vaa.reduceMotion`, `vaa.steps.<page>`.
- "Quick demo" preset = Cooperative, Angry, Wrong person, Hinglish × Promise to pay, Wrong number / third party, Dispute amount = 12 calls, with Practice flaw "Leaks amount to relative" on so the verdict is deliberately not Green.
- Playback speed default 1× must finish the quick demo's first conversation in ≤ 12 s so the guided run fits 60 s; the remaining 11 conversations score in the background and populate the table and verdict.
- Every prepared output object carries `source: "prepared" | "simulated" | "live"`; the UI renders the badge from that field, never from page context.

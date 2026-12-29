# Study planner: design

Status: approved on 2026-12-29, with two additions: lectures from an ICS link, and it has to make me want to study. Nothing is built.

Lines marked **(my call)** were proposed by Claude and not discussed or confirmed. Change any of them.

## Why

I don't keep to my planning. In particular, attending a lecture feels like knowing it, so I stop early or skip the exercises.
The planner must make exercises the work, and survive missed sessions without falling apart.

Success: after four weeks, the exercise sheets are up to date and the app is still being used. **(my call)**

## What I asked for

- Enter the hours I want to study, do sport, and so on.
- Enter my uni subjects, how hard each one is, and the exam dates.
- An algorithm makes the planning.
- Its own small app, running on the PC where Sage runs.
- Most subjects have exercise sheets and past exams.
- Lectures come in through an ICS link.
- So good that I want to study and feel good about it.

## Goals

- A plan made of concrete tasks ("Statistics, sheet 4, without notes"), not hours.
- Always show the one next thing to do. **(my call)**
- Missed work is replanned without an overdue pile. **(my call)**
- Say plainly when the work no longer fits before an exam. **(my call)**

## Not in the first version (all my call)

- Learning which times of day get skipped. The history it needs is recorded from day one.
- Sage voice, or Sage quizzing from lecture slides.
- Accounts or more than one user.

It fails if keeping the app up to date is more work than studying, or if it nags.

## What I enter

| Thing | Fields |
|---|---|
| Week | hours of study wanted; free windows per weekday; ICS link for lectures; fixed busy slots (work) |
| Subject | name, difficulty 1-5, exam date, course start date, the word that marks its lectures in the calendar, number of exercise sheets, number of past exams, how many of each are already done |
| Sport and other activities | name, times per week, length, preferred days; optionally a fixed day and time |

Free windows start at 09:00-18:00 on weekdays and are editable. **(my call)**
Sport and "etc." being "N times a week, at preferred days or a fixed time" is **(my call)** and the biggest open point.

## Planning rules (all my call)

1. Free time = free windows minus fixed busy slots.
2. Sport and other activities are placed first.
3. Study time planned = the smaller of 80% of the wanted hours and the free time. The rest is catch-up room.
4. Sheet N of a subject opens in course week N, after that week's first matching lecture if there is one. A sheet block is 90 minutes.
5. Past exams are held back for the last three weeks before the exam, one block each, 3 hours.
6. Blocks are chosen one at a time, most urgent first: difficulty x work left / days until the exam. No more than two blocks of one subject in a row.
7. A finished sheet comes back as a 45-minute redo: after 3 days if I couldn't do it, 7 if I struggled, 21 if I got it, and never after the exam.
8. "Not finished" puts the sheet back. No answer by the end of the day counts as skipped.
9. A past exam asks for a score in percent. Under 60% brings more redo blocks for that subject.
10. If the work left does not fit before an exam, the app says by how many hours.

Also:

- A week runs Monday to Sunday, and hours already done count towards its total.
- A free gap shorter than a block gets a part of it, at least 30 minutes; the rest returns later.
- Sport and other activities have only Done and Skip. A skipped one moves to another day in the same week if one fits, otherwise it is dropped.
- A block that has started stays put until answered, the next block starts, or the day ends.
- Blocks have 15 minutes of break between them.
- Lectures in the calendar are busy time. All-day, cancelled and "free" entries are ignored.
- If the calendar link cannot be read, the last copy is used and the page says how old it is.
- After its exam date a subject disappears from the plan.

The plan is not stored. It is worked out from the settings, the history and the current time, so reshuffling needs no extra step.
The same inputs always give the same plan.

## What I see

Web page:

```
NOW  14:00-15:30
Statistics: sheet 4, without notes
[Got it] [Struggled] [Couldn't] [Not finished] [Skip]

Later today: 17:00 Running
This week ▸    Subjects ▸    Setup ▸
```

Telegram: one message when a block starts, with the same buttons. No answer means no follow-up message. **(my call)**

## Feeling good about it (asked for; the how is my call)

- **A small first step.** "Tired? Just 25 minutes" shortens the current block. The rest returns later.
- **An end to the day.** When today's blocks are answered, the page says you are done and the evening is yours.
- **Progress you can see.** Per subject: sheets done, how many you got, days to the exam, and whether it fits.
- **No guilt.** No red, no overdue count, no streak that breaks. It counts days you showed up, which only goes up.
- **A weekly look back.** Sunday 18:00, one Telegram message with what you did, never what you missed.
- **Pleasant to open.** Calm, made for the phone, light and dark, a short animation when you finish something.

## Approaches

1. **Own small app with fixed rules (picked).** Predictable, and works when Sage is down. It does not get Sage's calendar or voice for free.
2. **Part of Sage.** Gets those for free, but makes Sage bigger and ties the two together.
3. **The AI model makes the plan.** Flexible, but can forget a subject or plan differently each time.

Picked 1: it sits next to Sage as asked, and the rules are simple enough to write down.

## How it is built (all my call, except being its own app)

- Folder `homelab/planner/`, shaped like the print station: its own `compose.yml`, Python standard library only, one HTML page, `TZ=Europe/Amsterdam`.
- Data as JSON in `data/`, written to a temporary file and then renamed.
- Listens on `127.0.0.1:5091`, reached from other devices with `tailscale serve` on port 8458. No login, so it must never be opened wider than that.
- A line in `homelab/home/services.json` puts it on the front page.
- Its own Telegram bot. It reads button presses, and ignores any chat but the configured one.
- Never calls Sage.
- `tests/test_planner.py` covers the planning rules.

## Left to the builder

File layout, page styling, message wording, data format.

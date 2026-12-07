# Daily ideas: Sage proposes plugins and big ideas through Telegram

Date: 2026-12-07. Status: awaiting approval.

## Intent and why
Sage should notice what it is missing and say so, once a day, without being asked. Small gaps it can fix itself: it proposes one plugin, you approve on Telegram, it builds and enables it. Bigger gaps are ideas you will build yourself: it sends a short daily list, you approve or decline each. Every answer teaches Sage what you like, so later ideas lean towards it. Telegram should also stop reporting every task; it should only say when a project is finished.

## Goals
- One small plugin proposal a day at most, only when there is evidence of a real gap (you asked for something Sage could not do, or a saved plugin request).
- One daily list of up to 3 big ideas, each with Approve and Decline.
- Taste learning: recent approved and declined ideas shape tomorrow's proposals.
- No repeats: a declined topic stays away 30 days, an ignored one 14, an approved or pending one never repeats.
- Telegram stops sending "task started", "task done" and "plan created". "Project finished", blockers, "your turn" and approval requests stay.

## Non-goals and anti-goals
- Sage never builds a big idea. Approve only adds it to a list you can see.
- No plugin runs unattended. Failure mode to avoid: daily noise, or the same idea coming back.
- No new approval UI. Telegram is where you answer; the dashboard only lists approved big ideas.

## Constraints
- Stdlib Python, SQLite, existing scheduler, Telegram helpers and `tools._create_plugin`. No new dependencies.
- Respect Telegram quiet hours; skip the day if Telegram is not paired or quiet. `SAGE_IDEAS=0` switches it off.
- Local models are unreliable at JSON: an invalid reply means no ideas that day, never a crash or a half-built plugin.

## Approaches considered
1. Extend `offers.py`: least code, but its limits (2 a day total, kind-wide cool-down, three declines mute the whole kind, accept becomes a planner task) fit badly with a digest and a direct build.
2. **Chosen: a small dedicated `ideas.py`** with its own table and one daily job; reuses only Telegram sending and `_create_plugin`. Separate budgets, topic-level memory, nothing else changes.
3. Dashboard first with a Telegram ping: rejected, you want to answer in Telegram.

## Decisions (yours)
- Approving a small plugin builds it and enables it straight away.
- Generated plugins keep the existing ask-before-each-run permission.
- `_create_plugin` rejects generated code that uses eval/exec/compile/`__import__`, subprocess, os.system, socket, urllib, http, requests, ftplib, smtplib or ctypes (checked on the syntax tree before saving). This also tightens the existing create-plugin tool.

## Design
- **Table `ideas`**: id, kind (`plugin`|`big`), title, why, topic, status (`pending`|`approved`|`declined`|`ignored`|`built`|`failed`), plugin_name, created_at, answered_at.
- **Daily job** (scheduler, 17:30 local): marks pending ideas older than 24 h `ignored`; asks the model once, given the last 14 days of your chat messages, open plugin requests, the existing tool and plugin names, and your last 10 approved and 10 declined titles. It returns JSON: one optional small plugin (name, purpose, why, topic) and up to 3 big ideas (title, why, topic). Candidates that repeat a blocked topic or are too similar to a recent title are dropped. The rest are stored and sent.
- **Telegram**: the plugin proposal is one message with Approve and Decline; the big ideas are one message listing them, with a button row per idea. Callback data `ia:<id>` / `id:<id>`, handled next to the existing offer callbacks.
- **Approve plugin**: build in a background thread through `_create_plugin`; reply "Built and enabled <name>" or the error (status `failed`, topic not retried for 30 days).
- **Approve big idea**: status `approved`, listed on the Planner page under "Ideas you approved" (read-only).
- **Telegram cleanup**: `_notify_events` skips `task.done`, `task.started` and `plan.created`.

## Left to the builder (my calls, marked)
- Exact model prompt wording and the similarity test (shared-word overlap on titles, as in `recall.py`).
- The 17:30 time, the 24 h / 14 / 30 day windows and the 3-idea cap are my picks; they are constants.
- Dashboard list is deliberately minimal.
- Tests: JSON parse failure, dedupe windows, callback approve/decline, the code check rejecting each banned construct, and the Telegram event filter.

# Proactive offers: design

## Intent
Kyan wants Sage to contact them when it can do something useful, without being asked, for example "I see you're working on X, should I make a 3D model / write the code?". The pain to avoid is a chatty assistant: offers must be rare and worth reading, not ten an hour. Sage only offers; it never acts before a yes.

## Goals
- Notice what Kyan is working on from signals Sage already records (the chronicle: notes, decisions, test results, finished tasks, printer outcomes, git commits; plus projects and tasks).
- Send a short offer with Accept and Decline buttons on Telegram, shown on the dashboard, and spoken only when it matters.
- On Accept, run the offer through the existing agent and tools, then report back.
- Offers are scarce and learn from answers.

## Non-goals
- Acting without a yes (a later, separate trust decision).
- Watching the screen, editor or browser.
- A new settings UI. Config is env flags like the rest of Sage.

## Anti-goals (this is a failure even if it works)
- More than a few offers a day.
- The same offer twice, or an offer right after a decline of the same kind.
- Offers at night or during quiet hours.
- An offer that is vague or wrong because a small model improvised it.

## Approaches considered
- **A. Rules only:** predictable and cheap, but only finds cases we thought of.
- **B. Model judgement only:** flexible, but the small local models make noisy offers and are the likeliest route to spam.
- **C. Rules find candidates, the model words them, one limiter gates everything.** Chosen by Kyan.

## Design (C)
1. **Candidates.** A small set of rules, each returning zero or more candidates `{kind, key, text, action}` from the chronicle, projects and tasks. Start with 3 or 4, for example: many commits with no test change; a project note about a part with no 3D model; a repeated print failure. A module can add rules through the module contract (a new `api.offer_rule(fn)` hook).
2. **Wording.** The fast model rewrites each candidate into one friendly sentence. If the model is unavailable or answers badly, use the rule's own plain text.
3. **Limiter** (one place, all offers pass through it): max N per day (default 2), none during quiet hours, a per-kind cooldown, a dedupe on `key`, a longer snooze after a decline, and a kind is muted after repeated declines. Limiter state lives in SQLite.
4. **Delivery.** Emit an `offer.ready` event. Telegram sends it with Accept and Decline buttons, reusing the approval button pattern in `sage/telegram.py`. The dashboard lists pending offers. The speaker says it only if the offer is flagged important.
5. **Accept.** Hand `action` (a prompt for the existing agent) to the normal agent flow, so permissions and approvals still apply. Report the result as an event.
6. **Clock.** The scheduler loop already ticks; evaluate offers every few minutes, cheaply, and not at all while quiet.
7. **Off switch.** `SAGE_OFFERS=0` disables it; defaults on for dashboard/Telegram, off for speech.

## Constraints
- Stdlib only, no new dependencies; failures never break the clock loop (log and move on, as `_loop` already does).
- Tests: limiter (cap, quiet hours, cooldown, dedupe, decline snooze) and each rule on fixture data, with no network.

## Left to the builder
- Exact rule thresholds, default cap and quiet hours (my calls: 2 a day, 22:00 to 08:00).
- Whether Accept starts a task or a chat turn.
- Schema for limiter state and offer history.
- Whether the 3D modeller and code tools can be started from one prompt; if not, the offer may need an extra step.

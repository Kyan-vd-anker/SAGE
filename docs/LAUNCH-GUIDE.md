# Launch guide: set up the repo and get the first views this week

Goal for week one: 200–500 repo views and 10–30 stars from people who actually fit (home-lab, self-hosting and local-AI people). Do not expect more from one post; a good post in the right place can do better, a bad one gets nothing. The steps are in the order that matters.

## Before anything public (do this first, 30 minutes)

1. **Rotate the leaked password.** `firmware/esp32-wearable/sdkconfig` (and the compiled wearable firmware that was tracked in `firmware/esp32-wearable/build/`) contained the string `3Musketiers!` in earlier commits. That is also what you used as `SAGE_PHONE_TOKEN`. The repo is public, so treat it as known. Change `SAGE_PHONE_TOKEN` in the systemd override on the Kali box, change the wearable's setup password, restart Sage, and re-enter the new token on your phone.
2. **Decide about git history.** The old value is still in the history of the public repo. Rotating makes it harmless. Rewriting history (for example with `git filter-repo`) removes it, but it needs a force-push and breaks every clone, including the one on the Kali box, so only do it if you want a clean history. Rotating is the important part.
3. **Your email.** All commits use your personal email address, which is visible on GitHub. If you do not want that, turn on "Keep my email addresses private" in GitHub, Settings, Emails, and set `git config user.email` to the `…@users.noreply.github.com` address shown there. This only affects future commits.
4. **Pull the cleanup from this commit** on every machine: `git pull`. The firmware `build/` folders are no longer tracked, and `.gitignore` keeps them out.

## Set up the GitHub page (20 minutes)

On the repo page, click the gear next to **About**:

- **Description:** `Local-first home-lab assistant: plans and does project work, draws schematics, builds 3D models. Runs on your own hardware.`
- **Topics:** `local-first`, `self-hosted`, `home-lab`, `ollama`, `llama-cpp`, `ai-assistant`, `openscad`, `kaneo`, `home-automation`, `python`
- **Website:** leave empty or link to a demo video once you have one.
- Settings, **Social preview:** upload a 1280 × 640 image (a dashboard screenshot with the name "Sage" on it works). This is the picture shown when the link is shared.
- Settings, **Features:** turn on **Discussions** (a place for questions that is not an issue), keep Issues on.
- **Releases:** create a release for `v5.4.0` (Releases, Draft a new release). Paste the relevant lines from `CHANGELOG.md`. A repo with a release looks maintained.
- **Pin** the repo on your profile (Customize your pins).
- Add two issues labelled `good first issue` (for example "Add a Docker/compose file" or "Translate the quick start") so visitors see how to help.

## Make the README sell it (the part that decides everything)

The README now opens with a pitch and a quick start. What it still lacks is **pictures**, and people decide in seconds:

1. Record a 20–30 second screen capture (ScreenToGif or OBS, then export a GIF under 10 MB) of one clear story, for example: type "make Rocket autonomous by <date>", watch the planner pick up tasks and cards appear on the Kaneo board.
2. Take three screenshots: the planner, a schematic with the clean right-angle wires, an OpenSCAD model in the 3D viewer.
3. Put them in `docs/images/` and add them under "What it does" with `![Planner](docs/images/planner.png)`.
4. Push, and check the page on your phone, since most visitors arrive on mobile.

## The week

| Day | Do this | Time |
| --- | --- | --- |
| **Mon** | Rotate secrets, set up the page, add pictures to the README. Do not post anywhere until this is done. | 2 h |
| **Tue** | Post to **r/selfhosted** (read the rules and flair first, some require disclosing AI-assisted code, and say so honestly: parts of Sage were written with AI help). Aim for a weekday, 14:00–17:00 UTC. Title: "I built a local-first home-lab assistant that plans projects, draws schematics and makes OpenSCAD models (all on your own hardware)". Put the GIF in the post, the link in the first comment, and reply to every comment for the first 2 hours. | 1 h + replies |
| **Wed** | Post to **r/LocalLLaMA** with a technical angle, not a pitch: "What I learned making local 7B models produce valid JSON, OpenSCAD and schematics" (the retry-and-repair tricks in `sage/jobs.py`, `sage/openscad.py` and `sage/schematic.py` are the content). Link the repo at the end. | 1 h |
| **Thu** | Post to **r/homelab** or **r/3Dprinting** (OpenSCAD and OctoPrint angle) and **r/ollama**. One post per subreddit, never the same text twice. | 1 h |
| **Fri** | **Show HN**: title `Show HN: Sage – a local-first home-lab assistant (plans, schematics, OpenSCAD)`. Post the repo link, then add one comment explaining what it is and what is rough. Best on a weekday morning US time (around 15:00 CET). Be present for the replies. | 1 h + replies |
| **Sat** | Write a short post on dev.to or your own blog about the most interesting problem you solved (the JSON repair is a good one) and link the repo. Answer any issues that came in. | 1.5 h |
| **Sun** | Check **Insights, Traffic** (owner only) to see views and where visitors came from. Do more of what worked. Tag a small release (`v5.4.1`) with the fixes people asked for. | 30 min |

## Other places that cost nothing

- Comment where people ask for what Sage does (a local assistant, Kaneo automation, OpenSCAD from text) and link it only when it truly answers the question.
- Open a Discussion or post in the Kaneo and Ollama communities showing the integration.
- Add the repo to lists such as `awesome-selfhosted` (needs a proper license, which it now has, and a few weeks of existence) and `awesome-ollama`.

## Rules that keep you out of trouble

- One post per place. Read each community's self-promotion rules first. Many want you to be an active member, not only a poster.
- Say what is rough. "Works on Kali and Windows, one maintainer, expect bugs" earns trust.
- Never put real tokens, IP addresses or personal notes in screenshots, GIFs or issues. Check the dashboard screens before recording.
- Reply to every issue and comment in the first week, even with "thanks, I will look at this." The first ten replies are what makes visitors stay.

## How to measure

- GitHub, **Insights, Traffic**: views, unique visitors, referrers (only visible to you, only the last 14 days, so check it on Sunday).
- Stars and forks on the repo.
- Count of issues and discussions from people you do not know. That is the number that matters.

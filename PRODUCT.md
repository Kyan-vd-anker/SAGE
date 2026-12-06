# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Existing codebase: stdlib Python server, SQLite, dashboard in plain HTML/CSS/JS with no build step. The owner is open to adding a framework or build step later if a surface justifies it; until then new UI stays dependency-free.

## Users

Primary (and effectively only) user: the owner, an engineer/maker running Sage on their own machines at home (Windows PC and a Kali box). Surfaces they touch: the browser dashboard, a wall display, a LAN voice speaker, phone via iPhone Shortcuts, VS Code, and the webcam. Other household members or guests may only meet the wall display, voice, or the webcam guest-access gate.

## Product Purpose

Sage is a local-first personal assistant built around local LLMs (Ollama, optionally llama.cpp). It chats, plans and researches in the background, keeps memory in SQLite and a vault, answers engineering questions, and controls hardware (OctoPrint 3D printer, wall display, voice, webcam presence). Success: the owner gets useful, private, proactive help without any cloud dependency.

## Positioning

Local-first and private (no cloud, own models, own data) while bridging software and the physical workshop: printer, wall display, webcam presence and activity awareness, voice, planner and research, engineering knowledge. A cloud assistant cannot truthfully claim that combination.

## Operating Context

Runs on localhost (default port 8001) behind an optional `SAGE_PASSWORD` login; LAN exposure is limited to the voice gateway and allow-listed devices such as the wall display. Inference is CPU-bound on a 16 GB machine, so latency and model lanes (fast, deep, reasoning) are real constraints. Related docs: README.md, VOICE-GUIDE.md, OCTOPRINT.md, PLANNER-GUIDE.md, EMAIL-AND-FILES.md.

## Capabilities and Constraints

- No JavaScript build step and no required Python packages for the core dashboard.
- Dashboard must not be exposed to the public internet.
- Wall display and voice are separate surfaces from the dashboard with their own needs (glanceable, distance reading, quiet mode).
- Webcam features respect presence, quiet mode and a guest access gate.
- Open decision: whether a UI framework is adopted.

## Brand Commitments

Name: Sage. Wake word configurable (`SAGE_WAKE_WORD`). Voice and tone guidance lives in VOICE-GUIDE.md. No logo or visual identity has been confirmed as binding.

## Evidence on Hand

Real working system, changelog (CHANGELOG.md), version file, tests and evals. No external users, testimonials or benchmarks exist; do not fabricate any.

## Product Principles

1. Local and private first: nothing leaves the machine unless the owner explicitly opts in.
2. Calm and proactive: help without nagging; respect quiet hours and presence.
3. Honest about limits: show what the model or hardware actually did, including failures.
4. Dependency-light: prefer plain, inspectable tools over heavy stacks.
5. One owner, many surfaces: the same Sage reads consistently on dashboard, wall, voice and phone.

## Accessibility & Inclusion

No product-specific standard established. Wall display and voice surfaces imply large-type, high-contrast, glanceable reading; treat as design guidance, not a confirmed requirement.

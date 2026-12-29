# Study planner

Tells you the one thing to do now: exercise sheets, past exams and sport, planned around your lectures.

On the Kali PC, in `~/homelab/planner/`:

```sh
mkdir -p data
docker compose up -d
sudo tailscale serve --bg --https=8458 http://127.0.0.1:5091
```

Open it, go to **Setup**, add your subjects and paste the ICS link of your timetable.

For messages on your phone, make a new bot with @BotFather, press **Start** in its chat, then run `sh connect-telegram.sh`.

- There is no login. It listens on the PC itself and your tailnet only; never expose it further.
- Your data is in `data/`, which `homelab/backup` already includes.
- After changing the code: `docker compose restart`.
- Tests: `python -m unittest discover -s tests -p test_planner.py` from the Sage folder.

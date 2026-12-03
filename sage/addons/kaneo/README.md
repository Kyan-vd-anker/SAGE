# Kaneo for Sage

Kaneo is the only place project progress lives. Sage reads it, edits tasks in it and creates a board for every active project.

## 1. Run Kaneo on the Kali PC

Needs Docker and about 2 GB of RAM. Check the image supports your CPU first: `docker manifest inspect ghcr.io/usekaneo/kaneo:latest` (look for your architecture, arm64 or amd64).

`docker-compose.yml` (verify variable names against https://kaneo.app/docs/core/installation, they were not confirmed when this was written):

```yaml
services:
  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: kaneo
      POSTGRES_USER: kaneo
      POSTGRES_PASSWORD: change-me
    volumes: [pgdata:/var/lib/postgresql/data]
    restart: unless-stopped
  kaneo:
    image: ghcr.io/usekaneo/kaneo:latest
    depends_on: [postgres]
    ports: ["127.0.0.1:5173:5173"]
    environment:
      KANEO_CLIENT_URL: https://<your-kali-device>.<your-tailnet>.ts.net:8444
      AUTH_SECRET: <long random value, keep it stable>
      DATABASE_URL: postgresql://kaneo:change-me@postgres:5432/kaneo
    restart: unless-stopped
volumes:
  pgdata:
```

Keep it on localhost and publish it inside your tailnet only (never Funnel, never a router port):

```
tailscale serve --bg --https=8444 http://127.0.0.1:5173
```

## 2. Connect Sage

1. Open the Kaneo URL, create your account and a workspace.
2. Settings → Account → API Keys: create a key.
3. Find the workspace id (open `<kaneo-url>/api/workspace` with the key, or read it from `<kaneo-url>/api/openapi`).
4. In Sage's systemd override set `SAGE_KANEO_URL` (the same tailnet URL as `CLIENT_URL`), `SAGE_KANEO_API_KEY`, `SAGE_KANEO_WORKSPACE_ID`, then restart Sage.
5. Ask Sage to "import my projects to Kaneo" once. It makes a board for every Sage project and for each project note or folder in `03 - PROJECTS/Active`. After that every new project gets its board automatically.

## 3. Phone

Open the Kaneo URL in the phone browser while Tailscale is on, or use the iOS app (Self-hosted option; connecting to your own server is a one-time purchase). There is no Android app yet.

## Check these at install (not confirmed in the docs)

- The default column names. Sage treats `done`, `completed`, `closed` and `archived` as finished and creates tasks in `to-do`. If your board uses other names, change `DONE` and the default status in `sage/kaneo.py`.
- That `GET /api/project?workspaceId=`, `GET /api/task/tasks/<project>` and `POST /api/project` answer as the code expects (see `<kaneo-url>/api/openapi`). Adjust `sage/kaneo.py` if a field differs.
- That the API key works through the Tailscale URL.

Sage's own AI work queue (the tasks Sage plans and runs itself) is separate and unchanged.

# Running MindGuard on your Mac

A short guide for working on this repo locally. If something looks wrong, run `make doctor` first:
it says exactly what is missing.

## One-time setup

1. Install the tools (Homebrew):

   ```bash
   brew install python@3.13 node gh ffmpeg
   ```

2. Sign in to GitHub. The trained models are in this private repo's release, so `make models` needs
   it. You already have collaborator access.

   ```bash
   gh auth login        # GitHub.com → HTTPS → log in with a browser
   ```

3. Clone into a normal folder (not a scratch copy that an AI tool manages), and install everything:

   ```bash
   mkdir -p ~/Projects && cd ~/Projects
   gh repo clone thanush12200/mindguard
   cd mindguard
   make setup           # Python venv, frontend and e2e packages, Playwright's Chromium
   make models          # emotion + crisis models, MiniLM, whisper, the speech voice (about 500 MB)
   make doctor          # every line should say "ok"
   ```

## Every day

```bash
cd ~/Projects/mindguard
git switch main && git pull     # get the latest
make setup                      # only does work when dependencies changed
make models                     # only downloads what is missing
make dev                        # API on :8000, app on http://localhost:5173
```

If the app shows a dashed **"Running without the trained models"** box, the models aren't loaded:
emotions are being read from a keyword list and crisis detection from patterns only, so what you see
is not what MindGuard really does. Run `make models` and restart `make dev`.

## Making changes

Work on a branch and open a pull request, so changes can be reviewed and nothing on `main` breaks:

```bash
git switch -c my-change
# edit, then
make test && make e2e           # backend tests, then the browser tests
git add -A && git commit -m "Say what changed"
git push -u origin my-change
gh pr create --fill
```

Please don't build the same features in a separate copy at the same time (for example with another
AI tool on a scratch folder): the two versions will conflict. Pull first, then work on a branch.

## Optional switches (in `backend/.env`, copy from `backend/.env.example`)

| Variable | What it does |
|---|---|
| `MINDGUARD_FACE_CHECKINS=1` | Shows face check-ins (off by default: see `ml/reports/face_report.md`) |
| `ANTHROPIC_API_KEY=...` | Lets users switch on AI-written replies (built-in replies otherwise) |

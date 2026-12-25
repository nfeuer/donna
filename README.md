# Donna: a proactive AI personal assistant

Donna is a self-hosted assistant that captures tasks in plain language, finds time for them on your calendar, and follows up until they're done. You talk to her mostly through Discord. Behind that is an async Python service that splits its LLM work between a local model on one GPU and the Claude API, under a hard monthly budget.

She's named after Donna Paulsen from *Suits*: sharp, proactive, never lets anything slip.

![Donna dashboard showing daily spend, monthly budget and cost by model](docs/assets/screenshots/dashboard.png)

## Why I built it

I forget to write tasks down, I rarely check task lists, and I don't set aside time to do the work. Most productivity tools wait for you to open them. Donna comes to you: she asks for missing details, puts work on the calendar, nudges you when something is overdue, and moves to a more insistent channel if you don't answer.

## What happens to a message

Say you send *"call the mechanic Monday"* on Discord:

1. **Understand.** The message is matched to something Donna knows how to do. If a detail is missing, she asks in a thread.
2. **Parse.** The local model turns the text into a structured task, checked against a JSON schema. If its confidence is below 0.7, Claude parses it instead.
3. **Route.** Ordinary code, not a model, decides whether the task goes to the scheduler, a recurring automation or the backlog.
4. **Schedule.** Donna finds an open slot in Google Calendar and creates the event.
5. **Follow up.** Reminders go out before the task. If it slips, nudges escalate from Discord to SMS to email.
6. **Learn.** When you correct a priority, domain or time, the correction is logged and can become a rule applied to later tasks.

## Engineering highlights

**One gateway for every model call.** All LLM calls go through `complete(prompt, schema, model_alias)`, which handles routing, fallback, schema validation, retries and cost tracking. Swapping a model is a config change. → [`src/donna/models/`](src/donna/models/)

**Budget as a hard limit.** Every call is logged with its tokens, latency and cost, and the router refuses to make a billed call it can't log. Autonomous work pauses at $20 a day, and spending stops at $100 a month. → [`src/donna/cost/`](src/donna/cost/)

**Skills that earn trust.** A skill is a multi-step LLM workflow defined in YAML. It starts in a sandbox, runs in shadow against Claude, and is promoted only after enough valid runs and enough agreement. If its quality drops, it is demoted automatically. → [`src/donna/skills/`](src/donna/skills/)

**Models propose, code decides.** Models never run tools directly: the application checks each request against an allowlist first. Email is draft-only, and auto-drafted skills need human approval before they run.

**Searchable memory.** An Obsidian-compatible, git-versioned notes vault is chunked by heading, embedded locally and searched with sqlite-vec. → [`src/donna/memory/`](src/donna/memory/)

**No silent failures.** Code that falls back to degraded behavior is expected to raise an alert. Logs go to Loki and Grafana, and a separate watcher checks container health.

## Architecture

```mermaid
flowchart TD
    User([You]) <--> Channels[Discord / SMS]
    User <--> UI[Admin console<br/>React + TypeScript]
    Channels <--> Orch[Orchestrator<br/>Python asyncio]
    UI <--> API[REST API<br/>FastAPI]
    API <--> DB[(SQLite)]
    Orch <--> DB
    Orch --> Router[Model router<br/>routing, budget, validation, logging]
    API --> Router
    Router --> Local[Ollama<br/>Qwen 2.5 32B on an RTX 3090]
    Router --> Cloud[Claude API]
    Orch <--> Google[Google Calendar / Gmail]
    Orch <--> Vault[(Notes vault<br/>+ vector search)]
    DB -. replica .-> Supabase[(Supabase Postgres)]
```

| Layer | Technology |
|---|---|
| Backend | Python 3.12, asyncio, FastAPI, SQLAlchemy, Alembic |
| Models | Claude API, Ollama with Qwen 2.5 32B |
| Data | SQLite (WAL mode), sqlite-vec, Supabase Postgres replica |
| Frontend | React, TypeScript, Vite, Recharts |
| Integrations | Discord, Google Calendar, Gmail, Twilio |
| Operations | Docker Compose, Grafana, Loki, Promtail |
| Quality | pytest, mypy, ruff, GitHub Actions |

## Admin console

A 16-page React app for running the system: tasks, calendar, chat, logs, budgets, skills, prompts and live config editing. The Claude Inspector shows the cost, tokens and latency of each LLM call.

![Claude Inspector listing LLM calls with tokens, cost and latency](docs/assets/screenshots/claude-inspector.png)

![Skill System page showing one trusted and two sandboxed skills](docs/assets/screenshots/skill-system.png)

## Status and limits

Donna is a personal project, built for one user and deployed with Docker Compose on a home server.

- The data model supports multiple users, but only one is set up.
- Router-level shadow testing of alternative models doubles the cost of a call, so it is off by default. So are escalation phone calls.
- Evaluation fixtures cover parsing, prioritization, deduplication, digests, intent and escalation. They run from the command line, not in CI.
- A mobile app is planned but not part of this repo.

## How it was built

I built Donna with Claude Code as my main implementation tool. Work starts from a [written design spec](spec_v3.md), is split into [scoped slices](slices/) with acceptance criteria, and goes through pull requests with linting, type checks and tests in CI. The design documents are in the repo, including the critiques that led to parts being reworked or removed.

As of July 2026 that's about 65,000 lines of Python and 18,000 of TypeScript, with more than 400 test files.

## Running it

You need Python 3.12+ and an Anthropic API key. Discord, Google, Twilio and the local model each need their own setup, covered in [SETUP.md](SETUP.md).

```bash
git clone https://github.com/nfeuer/donna.git && cd donna
./scripts/bootstrap.sh          # creates a venv, installs, starts the setup wizard
source .venv/bin/activate
donna run --dev
```

## Finding your way around

| Path | What's there |
|---|---|
| [`src/donna/`](src/donna/) | Application code |
| [`donna-ui/`](donna-ui/) | Admin console |
| [`config/`](config/), [`prompts/`](prompts/), [`schemas/`](schemas/) | Behavior kept outside the code: routing, states, prompts, output schemas |
| [`skills/`](skills/) | Skill definitions |
| [`fixtures/`](fixtures/) | Model evaluation cases |
| [`docs/`](docs/) | Source for the [documentation site](https://nfeuer.github.io/donna/) |

Start with the [architecture overview](https://nfeuer.github.io/donna/architecture/overview/) or the [feature map](https://nfeuer.github.io/donna/feature-map/).

## License

[MIT](LICENSE)

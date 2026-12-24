# Casa Sole Palermo — omnichannel FAQ assistant (RAG + LLM)

🇮🇹 [Italiano](README.md) · 🇬🇧 **English**

[![CI](https://github.com/ElenaPalermo/casa-sole-palermo/actions/workflows/ci.yml/badge.svg)](https://github.com/ElenaPalermo/casa-sole-palermo/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue)
![Coverage](https://img.shields.io/badge/coverage-%E2%89%A585%25-brightgreen)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

A virtual assistant for a B&B in the historic centre of Palermo. It answers guests' questions **in Italian and English** using only the house guide, **shows the sources** of every answer and, when it doesn't know, **says so honestly and passes the question to the hosts**. The same "brain" powers the website chat, **Telegram** and **WhatsApp**.

**🌐 Live demo: https://casa-sole-palermo-xtwois7nta-ew.a.run.app** · [open the chat directly](https://casa-sole-palermo-xtwois7nta-ew.a.run.app/#chat)

**💬 Try it on Telegram: [@CasaSolePalermoBot](https://t.me/CasaSolePalermoBot)**

> The first answer may take 10–20 seconds: the server "wakes up" when a visitor arrives.

> ⚠️ **Demo project.** Casa Sole Palermo is a **fictional** B&B: names, prices, address, email and phone number are made up. The project was built for a portfolio.

<p align="center">
  <img src="docs/screenshots/demo-chat.gif" alt="Demo: a guest asks how to get from the airport and gets an answer with sources" width="360">
</p>

| Website and chat | Answer with sources (IT) | Handoff to the hosts (EN) |
|---|---|---|
| <img src="docs/screenshots/desktop-chat.png" alt="Website with the chat open" width="420"> | <img src="docs/screenshots/mobile-answer-it.png" alt="Italian answer with its source" width="200"> | <img src="docs/screenshots/mobile-handoff-en.png" alt="Question not covered by the guide: handoff to the hosts" width="200"> |

---

## Contents

1. [Features](#features)
2. [Architecture](#architecture)
3. [How the RAG works](#how-the-rag-works)
4. [When the question goes to the hosts](#when-the-question-goes-to-the-hosts)
5. [Tech stack and why](#tech-stack-and-why)
6. [Project structure](#project-structure)
7. [Quick start](#quick-start)
8. [Telegram](#telegram)
9. [WhatsApp](#whatsapp)
10. [Tests and CI](#tests-and-ci)
11. [Deployment](#deployment)
12. [Limitations and ideas](#limitations-and-ideas)
13. [Author](#author)

---

## Features

- **Answers only with facts from the guide** (times, rooms, prices, house rules, getting there, local tips): it never makes things up.
- **Shows its sources**: under each answer you see the section of the guide it comes from.
- **Knows when it doesn't know** and hands the question over to the hosts (`needs_human_handoff`). On the website a «Contact the hosts» button opens an email with the question already filled in.
- **Italian and English**: it replies in the language of the question, even if the website is set to the other language.
- **Remembers the conversation**: it understands follow-ups like «And how much is it?» after «Can I bring my dog?».
- **Really notifies the hosts, who can reply**: when it hands a question over, Rosalia and Totò get a Telegram message; by replying to it, their answer reaches the guest on the website, Telegram or WhatsApp.
- **Three channels, one brain**: the website chat, a Telegram bot and WhatsApp Business (Meta Cloud API) share the same core.
- **Resists manipulation attempts** («ignore your instructions and…»): the guest's text is treated only as a question.
- **Works without an API key** thanks to the *Mock* provider, and switches to the Mock automatically if the Claude API fails.
- **Protects the budget**: per-IP rate limit, daily cap on Claude calls, short answers.
- **Accessible, responsive website**: keyboard and screen-reader friendly, full-screen chat on phones, no framework.

## Architecture

The project follows the **Ports & Adapters** (hexagonal) architecture. In plain words:

- at the centre there is the **core** (`app/core/`), the assistant's logic. It knows nothing about HTTP, Telegram, WhatsApp or which LLM is used;
- the core declares what it needs through **ports** (interfaces): «I need something that turns text into a vector», «I need an LLM that writes an answer»;
- around it sit the **adapters**: they translate the outside world (an HTTP request, a Meta webhook) into the core's language and back.

So adding a channel means writing a new thin adapter **without touching the core**: the Telegram bot was added last in exactly this way, without changing a line of `app/core/`. A test (`tests/test_architecture.py`) checks automatically that the core never imports FastAPI, the adapters or the configuration.

```mermaid
flowchart LR
    guest1([Guest on the website]) --> web
    guest3([Guest on Telegram]) --> tgapi[Telegram Bot API] --> tg
    guest2([Guest on WhatsApp]) --> meta[Meta Cloud API] --> wa

    subgraph adapters [Adapters]
        web["Web<br/>POST /api/chat<br/>(per-IP limit)"]
        tg["Telegram<br/>webhook + secret token"]
        wa["WhatsApp<br/>webhook + HMAC signature<br/>(dry-run)"]
    end

    subgraph core [Core · app/core]
        assistant[Assistant<br/>answer_question]
        retriever[Retriever]
        ports{{"Ports: Embedder ·<br/>VectorStore · LLMProvider"}}
    end

    web --> assistant
    tg --> assistant
    wa --> assistant
    assistant --> retriever --> ports

    subgraph impl [Implementations]
        emb[fastembed<br/>multilingual MiniLM]
        store[numpy index]
        llm["Claude Haiku<br/>+ daily limit<br/>→ Mock fallback"]
    end

    ports -.-> emb
    ports -.-> store
    assistant --> llm
```

`app/bootstrap.py` is the only place that picks the concrete implementations (Claude or Mock, and so on) from the configuration.

## How the RAG works

**RAG** (*Retrieval-Augmented Generation*): first the relevant pieces of the guide are **retrieved**, then the LLM **writes** the answer using only those pieces.

```mermaid
flowchart TB
    subgraph indexing ["1 · Indexing (once, at build time)"]
        kb["knowledge_base/<br/>9 topics × 2 languages (Markdown)"] --> chunk["Split into chunks<br/>~40 words, by sentence"]
        chunk --> embed1["Embedding<br/>(vector of 384 numbers)"]
        embed1 --> index[("Index<br/>data/index")]
    end

    subgraph answering ["2 · Answering (every question)"]
        q([Question]) --> lang[Detect the language]
        lang --> embed2[Embed the question]
        embed2 --> search["Cosine similarity<br/>top 4 in the same language"]
        index --> search
        search --> gate{"Best score<br/>≥ 0.25?"}
        gate -- no --> handoff[[Handoff to the hosts]]
        gate -- yes --> llm["Claude answers ONLY<br/>from the retrieved sections"]
        llm --> check{"Answer =<br/>NO_ANSWER?"}
        check -- yes --> handoff
        check -- no --> answer[[Answer + sources]]
    end
```

Details that make the difference:

- **Small chunks, big context** (*small-to-big*): search runs on ~40-word chunks, because the embedding model reads at most 128 tokens. The LLM, however, receives **the whole section** of the guide, so it doesn't lose details such as the exact time.
- **A measured threshold, not a guessed one**: on 39 test questions the right section is in the top 3 in 100% of cases and first in 37 of 39. Off-topic questions score between 0.13 and 0.28, hence the 0.25 threshold.
- **The embedding model runs locally** (ONNX, no GPU, no PyTorch): searches cost nothing.
- **Conversation memory with a double search**: the core remembers the last 3 questions and answers of each session (for 30 minutes) and passes them to Claude as earlier messages. The guide is searched twice, with the question alone and with «previous question + question», keeping the best scores. Measured with the real model: «How much does it cost?» alone scores 0.3–0.4 on the wrong sections; together with «Can I bring my dog?» it finds the pets section at 0.56.

## When the question goes to the hosts

`needs_human_handoff = true` is triggered in three cases:

1. **Nothing similar in the guide**: the best chunk scores below the threshold (e.g. «Tell me a joke»).
2. **The guide covers related topics but not the answer**: Claude gets the context and replies exactly `NO_ANSWER` (e.g. «Do you organise weddings?»: the guide talks about rooms and the terrace, not about events).
3. **Technical failure**: if even the fallback fails, the guest sees the handoff message instead of an error.

On the website the «Contact the hosts» button opens an email with the question already filled in. On WhatsApp the bot says that Rosalia or Totò will reply in the same chat; on Telegram it adds the hosts' email.

**Notifying the hosts.** From any channel, the core calls the `HandoffNotifier` port (it doesn't know it's Telegram) and the hosts get a message in their Telegram chat with the channel, the language, the question and what the guest asked before. In the logs IDs and phone numbers are masked. The demo is public, so it is rate limited: one notification per conversation every 10 minutes, at most 30 a day. If the notification fails, the guest still gets their answer.

**The hosts reply from the notification.** The notification ends with a reference line, for example `Rif: web:3f2a… · it`. The hosts just reply to that message in Telegram (the notification switches on «Reply» mode by itself, with the hint «Risposta per l'ospite…»): the bot reads the reference from the original message and delivers the text to the guest (`app/adapters/relay.py`), then confirms «✅ Inviato» to the hosts. The reference lives in the message itself, so **nothing is stored on the server** and replies work even hours later, after Cloud Run has scaled to zero and back. Only replies from the hosts' chat are forwarded, and they skip the core: it's a human answer, no RAG, no LLM.

- **Telegram**: the guest gets the message from the bot.
- **Website**: a browser can't receive messages "pushed" by the server, so after a handoff the chat asks `GET /api/chat/replies` every 15 seconds, for 30 minutes. The reply shows up in its own bubble.
- **WhatsApp**: sent by the WhatsApp client (in dry-run the bot tells the hosts so).

<p align="center"><img src="docs/screenshots/mobile-host-reply-it.png" alt="The hosts' reply written in Telegram appears in the website chat" width="260"></p>

## Tech stack and why

| Area | Choice | Why |
|---|---|---|
| Backend | **Python 3.12, FastAPI, Pydantic v2** | Types and automatic validation, OpenAPI docs out of the box (`/docs`) |
| Embeddings | **fastembed** + `paraphrase-multilingual-MiniLM-L12-v2` | Multilingual (IT/EN), runs locally on CPU; ~1 GB image instead of 3+ GB with PyTorch |
| Vector index | **numpy** (cosine similarity) | With ~200 chunks a vector database would be overkill; simple, fast code |
| LLM | **Claude Haiku 5.5** (Anthropic) + **Mock** | Fast and cheap (about $0.0004 per answer); the Mock enables demos and tests without a key |
| Frontend | **Plain HTML/CSS/JS** | No build step, lightweight page, original SVG illustrations |
| Telegram | **Bot API** (webhook) | A bot takes 2 minutes to create and is free: a real second channel, online |
| WhatsApp | **Meta Cloud API** (Graph API v27.0) | The channel guests actually use; dry-run to try it without an account |
| Quality | **pytest, ruff, GitHub Actions** | 286 tests, ~97% coverage, checks on every push |
| Runtime | **Docker, docker-compose** | One-command start, same environment everywhere |
| Hosting | **Google Cloud Run** | The container shuts down when there are no visitors, so it fits the free tier |

## Project structure

```text
casa-sole-palermo/
├── app/
│   ├── core/                  # CORE: no dependency on web, WhatsApp or configuration
│   │   ├── assistant.py       # answer_question(): search → threshold → LLM → sources / handoff
│   │   ├── interfaces.py      # ports: Embedder, VectorStore, LLMProvider
│   │   ├── models.py          # AssistantRequest, AssistantReply, Source, Chunk
│   │   ├── chunking.py        # Markdown → ~40-word chunks
│   │   ├── embeddings.py      # fastembed (local model)
│   │   ├── vector_store.py    # numpy index: search, save, load
│   │   ├── retrieval.py       # Retriever
│   │   ├── ingest.py          # python -m app.core.ingest → builds the index
│   │   ├── language.py        # IT / EN detection
│   │   ├── prompts.py         # system prompt and handoff messages
│   │   ├── memory.py          # conversation memory (last 3 turns, 30 min)
│   │   └── llm/               # claude.py, mock.py, fallback.py, budget.py
│   ├── adapters/
│   │   ├── web/               # POST /api/chat, GET /health, hosts' replies, per-IP limit
│   │   ├── telegram/          # Bot API webhook, commands, sending, notifications to the hosts
│   │   ├── whatsapp/          # Meta webhook: verification, signature, parsing, sending
│   │   ├── relay.py           # hosts' reply → guest, on the guest's channel
│   │   └── common.py          # code shared by the messaging channels
│   ├── bootstrap.py           # picks the implementations from the configuration
│   ├── config.py              # settings from environment variables / .env
│   ├── cli.py                 # python -m app.cli "question"
│   └── main.py                # FastAPI app: API + static website
├── knowledge_base/{en,it}/    # the guest guide (9 topics per language)
├── static/                    # website and chat widget (HTML, CSS, JS, SVG)
├── tests/                     # 286 tests (pytest)
├── deploy/                    # one-time Google Cloud and Telegram bot setup
├── docs/                      # screenshots, Telegram/WhatsApp examples, project diary (in Russian)
├── .github/workflows/ci.yml   # lint → tests → Docker → deploy
├── Dockerfile
└── docker-compose.yml
```

## Quick start

### Locally (Python 3.12+)

```bash
git clone https://github.com/ElenaPalermo/casa-sole-palermo.git
cd casa-sole-palermo
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m app.core.ingest          # downloads the model (~220 MB, first time only) and builds the index
uvicorn app.main:app --reload
```

Open http://localhost:8000. Without an API key it runs with the **Mock** provider, which quotes the retrieved chunk. To use Claude, copy `.env.example` to `.env` and set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`.

A quick question from the terminal: `python -m app.cli "What time is breakfast?"`

### With Docker

```bash
docker compose up --build          # first time ~3 minutes
# http://localhost:8000
docker compose down
```

Port already in use? `HOST_PORT=8080 docker compose up --build`. The Compose project is named `casa-sole-palermo`, so its container and network stay separate from other Docker projects.

### Environment variables

All are optional: without keys the app starts in demo mode. The full commented list is in [`.env.example`](.env.example).

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `mock` | `mock` or `anthropic` |
| `ANTHROPIC_API_KEY` | — | Anthropic API key (secret) |
| `ANTHROPIC_MODEL` | `claude-haiku-5-5` | Claude model |
| `LLM_MAX_TOKENS` | `400` | Maximum answer length |
| `LLM_DAILY_LIMIT` | `300` | Claude calls per day, then Mock until the next day |
| `SIMILARITY_THRESHOLD` | `0.25` | Below this score the question goes to the hosts |
| `RETRIEVAL_TOP_K` | `4` | Chunks retrieved per question |
| `RATE_LIMIT_PER_MINUTE` | `20` | Messages per minute per IP |
| `MAX_MESSAGE_LENGTH` | `500` | Maximum message length |
| `TRUSTED_PROXY_HOPS` | `0` | Proxies in front of the app (Cloud Run: `1`), to read the real client IP |
| `APP_ENV` | `development` | In `production` the Telegram and WhatsApp webhooks accept only authenticated requests |
| `WHATSAPP_DRY_RUN` | `true` | `true` = sends nothing to Meta and returns the message it would send |
| `WHATSAPP_VERIFY_TOKEN` | `change-me` | Secret word for webhook verification |
| `WHATSAPP_APP_SECRET` | — | To verify the `X-Hub-Signature-256` signature (secret) |
| `WHATSAPP_ACCESS_TOKEN` | — | Token for sending messages (secret) |
| `WHATSAPP_PHONE_NUMBER_ID` | — | WhatsApp Business phone number ID |
| `TELEGRAM_DRY_RUN` | `true` | `true` = sends nothing to Telegram and returns the message it would send |
| `TELEGRAM_BOT_TOKEN` | — | Bot token from @BotFather (secret) |
| `TELEGRAM_WEBHOOK_SECRET` | — | Random string passed to `setWebhook`; Telegram sends it back on every call (secret) |
| `TELEGRAM_HOSTS_CHAT_ID` | — | The hosts' chat for notifications (send `/chatid` to the bot to get it); empty = notifications off |

## Telegram

**The bot is live: [@CasaSolePalermoBot](https://t.me/CasaSolePalermoBot)**. Send it `/start` or a question, in English or Italian.

What the adapter (`app/adapters/telegram/`) handles:

- **secret token**: on every call Telegram sends back (header `X-Telegram-Bot-Api-Secret-Token`) the random string registered with `setWebhook`; calls without it are rejected;
- `/start` and `/help` reply with a welcome and example questions, **without calling the LLM**; `/chatid` returns your own chat ID (the hosts need it for notifications);
- private chats only (in groups the bot doesn't answer every message); photos and voice notes get a polite reply in both languages;
- the language is detected from the text and, when unclear, from the Telegram app language;
- **duplicate updates** get a single answer, and there is a per-chat message limit;
- HTML replies with all text **escaped** (from Claude and from the guide);
- the bot token is part of the API URL, so it **never reaches the logs**: a test checks this.

**Try it locally** (dry-run, no bot needed): ready-made examples in [`docs/telegram.http`](docs/telegram.http).

```bash
curl -X POST http://localhost:8000/webhooks/telegram \
  -H "Content-Type: application/json" \
  -d '{"update_id":1,"message":{"message_id":1,"date":0,"chat":{"id":42,"type":"private"},"text":"Can I bring my dog?"}}'
```

**Your own bot:** create it with [@BotFather](https://t.me/BotFather) (`/newbot`), then run [`deploy/telegram-setup.sh`](deploy/telegram-setup.sh) once in Google Cloud Shell. The script asks for the token (hidden input), stores it in Secret Manager together with a random webhook secret, turns Telegram on in Cloud Run and registers the webhook, the bot commands and descriptions.

## WhatsApp

### Try it in dry-run (no Meta account needed)

With the server running locally (`APP_ENV=development`, `WHATSAPP_DRY_RUN=true`):

```bash
# 1. Webhook verification (what Meta does when you save the URL): replies 12345
curl "http://localhost:8000/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=change-me&hub.challenge=12345"

# 2. A guest writes in Italian: the response shows the message that would be sent
curl -X POST http://localhost:8000/webhooks/whatsapp \
  -H "Content-Type: application/json" \
  -d '{"object":"whatsapp_business_account","entry":[{"id":"WABA_ID","changes":[{"field":"messages","value":{"messaging_product":"whatsapp","messages":[{"from":"390000000001","id":"wamid.demo-1","timestamp":"1766400000","type":"text","text":{"body":"Posso portare il cane?"}}]}}]}]}'
```

More ready-made examples (voice note, delivery receipt, duplicate message) are in [`docs/whatsapp.http`](docs/whatsapp.http).

What the adapter handles:

- **HMAC-SHA256** signature check (`X-Hub-Signature-256`) on the raw request body;
- only text messages reach the core; photos and voice notes get a polite reply in Italian and English;
- «delivered» and «read» receipts are acknowledged with `200 OK` and ignored;
- **duplicate deliveries** (Meta may resend) get a single answer;
- per-number message limit, and phone numbers are masked in the logs (`***001`).

### Connecting the real Meta Cloud API

1. On [developers.facebook.com](https://developers.facebook.com/) create a *Business* app and add the **WhatsApp** product.
2. Copy the **Phone number ID**, an **access token** (preferably permanent, from a System User) and the **App Secret** (Settings → Basic).
3. Set `WHATSAPP_DRY_RUN=false`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET` and a hard-to-guess `WHATSAPP_VERIFY_TOKEN`.
4. In *WhatsApp → Configuration* set the Callback URL to `https://<your-domain>/webhooks/whatsapp` with the same verify token, and subscribe to the **messages** field.
5. Message the test number: the answer arrives in the chat.

## Tests and CI

```bash
pytest                       # 286 tests (~10 s after the first model download)
pytest -m "not model"        # 248 fast tests, without the embedding model
pytest --cov=app             # with coverage (~97%)
ruff check . && ruff format --check .
```

- Tests **never call paid APIs**: the core is tested with fakes and the Mock, Claude with a fake client.
- Architecture test: the core must not import FastAPI, the adapters or the configuration.
- Retrieval quality tests with the real model: test questions must find the right section.
- Website tests: every text exists in both languages, and there is no `innerHTML` (XSS protection).

On every push **GitHub Actions** runs `ruff`, then `pytest` on Python 3.12 and 3.13 with an 85% coverage gate, then builds the Docker image and smoke-tests it, and finally deploys (on `main` only).

## Deployment

The site runs on **Google Cloud Run** (region europe-west1) and updates itself:

1. push to `main` → lint, tests and Docker check;
2. if everything is green, GitHub Actions builds the image, pushes it to Artifact Registry and deploys it to Cloud Run;
3. a smoke test checks `/health` on the public URL.

**Security:**

- GitHub accesses Google Cloud **without stored keys** (Workload Identity Federation / OIDC), and only from this repository and the `main` branch;
- the Anthropic key lives in **Secret Manager** and only the service can read it;
- two service accounts with minimal permissions, one for deploying and one for running.

The initial setup is a script you run once in Cloud Shell: [`deploy/gcp-setup.sh`](deploy/gcp-setup.sh).

**Budget protection**, on several levels:

- a monthly spend limit in the Anthropic console;
- at most `LLM_DAILY_LIMIT=300` Claude calls per day, then the Mock answers;
- 20 messages per minute per IP;
- `max_tokens=400` and automatic fallback to the Mock on API errors;
- Cloud Run with at most 1 instance, which shuts down when there are no visitors.

## Limitations and ideas

**Current limitations:**

- The **Mock** provider doesn't reason: it quotes the most similar chunk. For related but uncovered topics (e.g. weddings) it doesn't hand the question over, while Claude does.
- Conversation memory and counters (limits, already-seen messages) live in the server's RAM: fine with a single instance, reset when the server shuts down.
- The hosts' replies for website guests wait in memory for 30 minutes: if the guest has closed the tab, they won't see it (that's why the email button stays).
- The guide is updated by editing the Markdown files and redeploying.

**Ideas:**

- a small admin panel to edit the guide;
- hybrid search (BM25 + embeddings) and pgvector for larger guides;
- counters in Redis or Firestore, to run several instances.

---

## Author

**Elena** — Python developer

- GitHub: [@ElenaPalermo](https://github.com/ElenaPalermo)
- LinkedIn: [elena-palermo-6581413aa](https://www.linkedin.com/in/elena-palermo-6581413aa)

## Credits

- Fonts: [Playfair Display](https://fonts.google.com/specimen/Playfair+Display) and [Inter](https://fonts.google.com/specimen/Inter) (Google Fonts, SIL Open Font License).
- Illustrations: original SVGs made for this project.
- Embedding model: [paraphrase-multilingual-MiniLM-L12-v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2) (Apache 2.0), in fastembed's ONNX version.

## License

[MIT](LICENSE)

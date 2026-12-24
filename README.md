# Casa Sole Palermo — assistente FAQ omnicanale (RAG + LLM)

🇮🇹 **Italiano** · 🇬🇧 [English](README.en.md)

[![CI](https://github.com/ElenaPalermo/casa-sole-palermo/actions/workflows/ci.yml/badge.svg)](https://github.com/ElenaPalermo/casa-sole-palermo/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue)
![Coverage](https://img.shields.io/badge/coverage-%E2%89%A585%25-brightgreen)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

Un assistente virtuale per un B&B nel centro storico di Palermo: risponde alle domande degli ospiti **in italiano e in inglese** usando solo la guida della casa, **mostra le fonti** di ogni risposta e, quando non sa rispondere, **lo dice onestamente e passa la domanda ai proprietari**. Lo stesso "cervello" funziona nella chat del sito, su **Telegram** e su **WhatsApp**.

**🌐 Demo online: https://casa-sole-palermo-xtwois7nta-ew.a.run.app** · [apri direttamente la chat](https://casa-sole-palermo-xtwois7nta-ew.a.run.app/#chat)

**💬 Prova su Telegram: [@CasaSolePalermoBot](https://t.me/CasaSolePalermoBot)**

> La prima risposta può richiedere 10–20 secondi: il server si "sveglia" quando arriva un visitatore.

> ⚠️ **Progetto dimostrativo.** Casa Sole Palermo è un B&B **immaginario**: nomi, prezzi, indirizzo, email e telefono sono inventati. Il progetto è stato realizzato come portfolio.

<p align="center">
  <img src="docs/screenshots/demo-chat.gif" alt="Demo: un ospite chiede come arrivare dall'aeroporto e riceve la risposta con le fonti" width="360">
</p>

| Sito e chat | Risposta con fonti (IT) | Passaggio ai proprietari (EN) |
|---|---|---|
| <img src="docs/screenshots/desktop-chat.png" alt="Sito con la chat aperta" width="420"> | <img src="docs/screenshots/mobile-answer-it.png" alt="Risposta in italiano con la fonte" width="200"> | <img src="docs/screenshots/mobile-handoff-en.png" alt="Domanda fuori dalla guida: passaggio ai proprietari" width="200"> |

---

## Indice

1. [Cosa sa fare](#cosa-sa-fare)
2. [Architettura](#architettura)
3. [Come funziona il RAG](#come-funziona-il-rag)
4. [Quando passa la domanda ai proprietari](#quando-passa-la-domanda-ai-proprietari)
5. [Tecnologie e perché](#tecnologie-e-perché)
6. [Struttura del progetto](#struttura-del-progetto)
7. [Avvio rapido](#avvio-rapido)
8. [Telegram](#telegram)
9. [WhatsApp](#whatsapp)
10. [Test e CI](#test-e-ci)
11. [Deploy](#deploy)
12. [Limiti e idee per il futuro](#limiti-e-idee-per-il-futuro)
13. [Autore](#autore)

---

## Cosa sa fare

- **Risponde solo con i fatti della guida** (orari, camere, prezzi, regole, come arrivare, consigli in zona): non inventa nulla.
- **Mostra le fonti**: sotto ogni risposta c'è la sezione della guida da cui è presa.
- **Riconosce quando non sa** e passa la domanda ai proprietari (`needs_human_handoff`). Nel sito appare il pulsante «Contatta i proprietari», che apre un'email con la domanda già scritta.
- **Italiano e inglese**: risponde nella lingua della domanda, anche se il sito è nell'altra lingua.
- **Ricorda la conversazione**: capisce domande di seguito come «E quanto costa?» dopo «Posso portare il cane?».
- **Avvisa davvero i proprietari, che possono rispondere**: quando passa una domanda, Rosalia e Totò ricevono un messaggio su Telegram; rispondendo a quel messaggio, la loro risposta arriva all'ospite nel sito, su Telegram o su WhatsApp.
- **Tre canali, un solo cervello**: la chat del sito, un bot Telegram e WhatsApp Business (Meta Cloud API) usano lo stesso nucleo.
- **Resiste ai tentativi di manipolazione** («ignora le istruzioni e…»): la domanda dell'ospite è trattata solo come una domanda.
- **Funziona anche senza chiave API** grazie al provider *Mock*, e passa al Mock da solo se l'API di Claude non risponde.
- **Protegge il budget**: limite di richieste per IP, tetto giornaliero di chiamate a Claude, risposte brevi.
- **Sito accessibile e responsive**: si usa da tastiera e con screen reader, la chat va a schermo intero sul telefono, nessun framework.

## Architettura

Il progetto segue l'architettura **Ports & Adapters** (esagonale). In parole semplici:

- al centro c'è il **nucleo** (`app/core/`), cioè la logica dell'assistente. Non sa nulla di HTTP, di Telegram, di WhatsApp o di quale LLM viene usato;
- il nucleo dichiara di cosa ha bisogno tramite **porte** (interfacce): «mi serve qualcosa che trasformi un testo in un vettore», «mi serve un LLM che generi una risposta»;
- intorno ci sono gli **adattatori**: traducono il mondo esterno (una richiesta HTTP, un webhook di Meta) nel linguaggio del nucleo e viceversa.

Così aggiungere un canale significa scrivere un nuovo adattatore sottile **senza toccare il nucleo**: il bot Telegram è stato aggiunto alla fine proprio così, senza cambiare una riga di `app/core/`. Un test (`tests/test_architecture.py`) verifica automaticamente che il nucleo non importi mai FastAPI, gli adattatori o la configurazione.

```mermaid
flowchart LR
    guest1([Ospite sul sito]) --> web
    guest3([Ospite su Telegram]) --> tgapi[Telegram Bot API] --> tg
    guest2([Ospite su WhatsApp]) --> meta[Meta Cloud API] --> wa

    subgraph adapters [Adattatori]
        web["Web<br/>POST /api/chat<br/>(limite per IP)"]
        tg["Telegram<br/>webhook + token segreto"]
        wa["WhatsApp<br/>webhook + firma HMAC<br/>(dry-run)"]
    end

    subgraph core [Nucleo · app/core]
        assistant[Assistant<br/>answer_question]
        retriever[Retriever]
        ports{{"Porte: Embedder ·<br/>VectorStore · LLMProvider"}}
    end

    web --> assistant
    tg --> assistant
    wa --> assistant
    assistant --> retriever --> ports

    subgraph impl [Implementazioni]
        emb[fastembed<br/>MiniLM multilingue]
        store[Indice numpy]
        llm["Claude Haiku<br/>+ limite giornaliero<br/>→ fallback Mock"]
    end

    ports -.-> emb
    ports -.-> store
    assistant --> llm
```

Il file `app/bootstrap.py` è l'unico punto che sceglie le implementazioni concrete (Claude o Mock e così via) in base alla configurazione.

## Come funziona il RAG

**RAG** (*Retrieval-Augmented Generation*): prima si **cercano** i pezzi rilevanti della guida, poi l'LLM **scrive** la risposta usando solo quei pezzi.

```mermaid
flowchart TB
    subgraph indexing ["1 · Indicizzazione (una volta, alla build)"]
        kb["knowledge_base/<br/>9 temi × 2 lingue (Markdown)"] --> chunk["Divisione in frammenti<br/>~40 parole, per frase"]
        chunk --> embed1["Embedding<br/>(vettore di 384 numeri)"]
        embed1 --> index[("Indice<br/>data/index")]
    end

    subgraph answering ["2 · Risposta (a ogni domanda)"]
        q([Domanda]) --> lang[Rileva la lingua]
        lang --> embed2[Embedding della domanda]
        embed2 --> search["Similarità coseno<br/>top 4 nella stessa lingua"]
        index --> search
        search --> gate{"Punteggio migliore<br/>≥ 0,25?"}
        gate -- no --> handoff[[Passaggio ai proprietari]]
        gate -- sì --> llm["Claude: risponde SOLO<br/>con le sezioni trovate"]
        llm --> check{"Risposta =<br/>NO_ANSWER?"}
        check -- sì --> handoff
        check -- no --> answer[[Risposta + fonti]]
    end
```

Dettagli che fanno la differenza:

- **Frammenti piccoli, contesto grande** (*small-to-big*): la ricerca avviene su frammenti di ~40 parole, perché il modello di embedding legge al massimo 128 token. All'LLM però arriva **l'intera sezione** della guida, così non perde dettagli come l'orario esatto.
- **Soglia misurata, non inventata**: su 39 domande di prova la sezione giusta è tra le prime 3 nel 100% dei casi e al primo posto in 37 casi su 39. Le domande fuori tema ottengono punteggi tra 0,13 e 0,28. Da qui la soglia 0,25.
- **Il modello di embedding gira in locale** (ONNX, senza GPU né PyTorch): le ricerche non costano nulla.
- **Memoria della conversazione con doppia ricerca**: il nucleo ricorda le ultime 3 domande e risposte di ogni sessione (per 30 minuti) e le passa a Claude come messaggi precedenti. La guida si cerca due volte, con la sola domanda e con «domanda precedente + domanda», e si tengono i punteggi migliori. Misurato con il modello reale: «How much does it cost?» da sola ottiene 0,3–0,4 su sezioni sbagliate, insieme a «Can I bring my dog?» trova la sezione sugli animali con 0,56.

## Quando passa la domanda ai proprietari

`needs_human_handoff = true` scatta in tre casi:

1. **Niente di simile nella guida**: il frammento migliore ha un punteggio sotto la soglia (es. «Raccontami una barzelletta»).
2. **La guida parla di argomenti vicini ma non risponde**: Claude riceve il contesto e risponde esattamente `NO_ANSWER` (es. «Organizzate matrimoni?»: la guida parla di camere e terrazza, ma non di eventi).
3. **Errore tecnico**: se fallisce anche il fallback, l'ospite non vede un errore ma il messaggio di passaggio.

Nel sito appare il pulsante «Contatta i proprietari», che apre un'email con la domanda già compilata. Su WhatsApp il bot scrive che Rosalia o Totò risponderanno nella stessa chat; su Telegram aggiunge l'email dei proprietari.

**Notifica ai proprietari.** Da qualsiasi canale, il nucleo chiama la porta `HandoffNotifier` (non sa che è Telegram) e i proprietari ricevono nella loro chat Telegram un messaggio con il canale, la lingua, la domanda e quello che l'ospite aveva chiesto prima. Nei log ID e numeri di telefono sono mascherati. La demo è pubblica, quindi c'è un limite: una notifica per conversazione ogni 10 minuti e al massimo 30 al giorno. Se la notifica fallisce, l'ospite riceve comunque la sua risposta.

**Risposta dei proprietari dalla notifica.** La notifica finisce con una riga di riferimento, per esempio `Rif: web:3f2a… · it`. Basta rispondere a quel messaggio in Telegram (la notifica attiva da sola la modalità «Rispondi», con il suggerimento «Risposta per l'ospite…»): il bot legge il riferimento dal messaggio originale e consegna il testo all'ospite (`app/adapters/relay.py`), poi conferma ai proprietari «✅ Inviato». Il riferimento sta nel messaggio stesso, quindi **sul server non si salva niente** e la risposta funziona anche ore dopo, quando Cloud Run si è già spento e riacceso. Solo le risposte dalla chat dei proprietari vengono inoltrate, e non passano dal nucleo: è una risposta umana, senza RAG né LLM.

- **Telegram**: l'ospite riceve il messaggio dal bot.
- **Sito**: il browser non può ricevere messaggi "spinti" dal server, quindi dopo un passaggio ai proprietari la chat chiede `GET /api/chat/replies` ogni 15 secondi, per 30 minuti. La risposta appare in un fumetto a parte.
- **WhatsApp**: inviata dal client WhatsApp (in dry-run il bot lo dice ai proprietari).

<p align="center"><img src="docs/screenshots/mobile-host-reply-it.png" alt="Nella chat del sito appare la risposta dei proprietari scritta su Telegram" width="260"></p>

## Tecnologie e perché

| Area | Scelta | Perché |
|---|---|---|
| Backend | **Python 3.12, FastAPI, Pydantic v2** | Tipi e validazione automatica, documentazione OpenAPI pronta (`/docs`) |
| Embedding | **fastembed** + `paraphrase-multilingual-MiniLM-L12-v2` | Multilingue (IT/EN), gira in locale su CPU; immagine di ~1 GB invece di 3+ GB con PyTorch |
| Indice vettoriale | **numpy** (similarità coseno) | Con ~200 frammenti un database vettoriale sarebbe eccessivo; codice semplice e veloce |
| LLM | **Claude Haiku 5.5** (Anthropic) + **Mock** | Veloce ed economico (circa 0,0004 $ a risposta); il Mock permette demo e test senza chiave |
| Frontend | **HTML/CSS/JS puro** | Nessuna build, pagina leggera, illustrazioni SVG originali |
| Telegram | **Bot API** (webhook) | Il bot si crea in 2 minuti e gratis: un vero secondo canale, online |
| WhatsApp | **Meta Cloud API** (Graph API v27.0) | Il canale che gli ospiti usano davvero; dry-run per provarlo senza account |
| Qualità | **pytest, ruff, GitHub Actions** | 286 test, copertura ~97%, controlli a ogni push |
| Esecuzione | **Docker, docker-compose** | Avvio con un comando, stesso ambiente ovunque |
| Hosting | **Google Cloud Run** | Il contenitore si spegne quando non ci sono visitatori, quindi rientra nel piano gratuito |

## Struttura del progetto

```text
casa-sole-palermo/
├── app/
│   ├── core/                  # NUCLEO: nessuna dipendenza da web, WhatsApp o configurazione
│   │   ├── assistant.py       # answer_question(): ricerca → soglia → LLM → fonti / handoff
│   │   ├── interfaces.py      # porte: Embedder, VectorStore, LLMProvider
│   │   ├── models.py          # AssistantRequest, AssistantReply, Source, Chunk
│   │   ├── chunking.py        # Markdown → frammenti di ~40 parole
│   │   ├── embeddings.py      # fastembed (modello locale)
│   │   ├── vector_store.py    # indice numpy: ricerca, salvataggio, caricamento
│   │   ├── retrieval.py       # Retriever
│   │   ├── ingest.py          # python -m app.core.ingest → costruisce l'indice
│   │   ├── language.py        # rilevamento IT / EN
│   │   ├── prompts.py         # prompt di sistema e messaggi di handoff
│   │   ├── memory.py          # memoria della conversazione (ultimi 3 scambi, 30 min)
│   │   └── llm/               # claude.py, mock.py, fallback.py, budget.py
│   ├── adapters/
│   │   ├── web/               # POST /api/chat, GET /health, risposte dei proprietari, limite per IP
│   │   ├── telegram/          # webhook Bot API, comandi, invio, notifiche ai proprietari
│   │   ├── whatsapp/          # webhook Meta: verifica, firma, parsing, invio
│   │   ├── relay.py           # risposta dei proprietari → ospite, sul suo canale
│   │   └── common.py          # codice comune ai canali di messaggistica
│   ├── bootstrap.py           # sceglie le implementazioni in base alla configurazione
│   ├── config.py              # impostazioni da variabili d'ambiente / .env
│   ├── cli.py                 # python -m app.cli "domanda"
│   └── main.py                # app FastAPI: API + sito statico
├── knowledge_base/{en,it}/    # la guida per gli ospiti (9 temi per lingua)
├── static/                    # sito e widget della chat (HTML, CSS, JS, SVG)
├── tests/                     # 286 test (pytest)
├── deploy/                    # configurazione iniziale di Google Cloud e del bot Telegram
├── docs/                      # screenshot, esempi Telegram/WhatsApp, diario del progetto (in russo)
├── .github/workflows/ci.yml   # lint → test → Docker → deploy
├── Dockerfile
└── docker-compose.yml
```

## Avvio rapido

### In locale (Python 3.12+)

```bash
git clone https://github.com/ElenaPalermo/casa-sole-palermo.git
cd casa-sole-palermo
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m app.core.ingest          # scarica il modello (~220 MB, solo la prima volta) e crea l'indice
uvicorn app.main:app --reload
```

Apri http://localhost:8000. Senza chiave API funziona con il provider **Mock**, che cita il frammento trovato. Per usare Claude copia `.env.example` in `.env` e imposta `LLM_PROVIDER=anthropic` e `ANTHROPIC_API_KEY`.

Una domanda veloce dal terminale: `python -m app.cli "A che ora è la colazione?"`

### Con Docker

```bash
docker compose up --build          # la prima volta ~3 minuti
# http://localhost:8000
docker compose down
```

Porta già occupata? `HOST_PORT=8080 docker compose up --build`. Il progetto Compose si chiama `casa-sole-palermo`: contenitore e rete restano separati dagli altri progetti Docker.

### Variabili d'ambiente

Sono tutte facoltative: senza chiavi l'app parte in modalità demo. L'elenco completo con i commenti è in [`.env.example`](.env.example).

| Variabile | Default | A cosa serve |
|---|---|---|
| `LLM_PROVIDER` | `mock` | `mock` oppure `anthropic` |
| `ANTHROPIC_API_KEY` | — | Chiave API di Anthropic (segreto) |
| `ANTHROPIC_MODEL` | `claude-haiku-5-5` | Modello Claude |
| `LLM_MAX_TOKENS` | `400` | Lunghezza massima della risposta |
| `LLM_DAILY_LIMIT` | `300` | Chiamate a Claude al giorno, poi Mock fino al giorno dopo |
| `SIMILARITY_THRESHOLD` | `0.25` | Sotto questo punteggio la domanda passa ai proprietari |
| `RETRIEVAL_TOP_K` | `4` | Frammenti cercati per ogni domanda |
| `RATE_LIMIT_PER_MINUTE` | `20` | Messaggi al minuto per IP |
| `MAX_MESSAGE_LENGTH` | `500` | Lunghezza massima del messaggio |
| `TRUSTED_PROXY_HOPS` | `0` | Proxy davanti all'app (Cloud Run: `1`), per leggere l'IP reale |
| `APP_ENV` | `development` | In `production` i webhook Telegram e WhatsApp accettano solo richieste autenticate |
| `WHATSAPP_DRY_RUN` | `true` | `true` = non invia nulla a Meta e restituisce il messaggio che invierebbe |
| `WHATSAPP_VERIFY_TOKEN` | `change-me` | Parola segreta per la verifica del webhook |
| `WHATSAPP_APP_SECRET` | — | Per verificare la firma `X-Hub-Signature-256` (segreto) |
| `WHATSAPP_ACCESS_TOKEN` | — | Token per inviare i messaggi (segreto) |
| `WHATSAPP_PHONE_NUMBER_ID` | — | ID del numero WhatsApp Business |
| `TELEGRAM_DRY_RUN` | `true` | `true` = non invia nulla a Telegram e restituisce il messaggio che invierebbe |
| `TELEGRAM_BOT_TOKEN` | — | Token del bot da @BotFather (segreto) |
| `TELEGRAM_WEBHOOK_SECRET` | — | Stringa casuale passata a `setWebhook`; Telegram la rimanda a ogni chiamata (segreto) |
| `TELEGRAM_HOSTS_CHAT_ID` | — | Chat dei proprietari per le notifiche (si ottiene scrivendo `/chatid` al bot); vuoto = notifiche spente |

## Telegram

**Il bot è online: [@CasaSolePalermoBot](https://t.me/CasaSolePalermoBot)**. Scrivigli `/start` o una domanda, in italiano o in inglese.

Cosa gestisce l'adattatore (`app/adapters/telegram/`):

- **token segreto**: Telegram rimanda in ogni chiamata (header `X-Telegram-Bot-Api-Secret-Token`) la stringa casuale registrata con `setWebhook`; le chiamate senza token vengono rifiutate;
- `/start` e `/help` rispondono con un benvenuto ed esempi di domande, **senza chiamare l'LLM**; `/chatid` restituisce l'ID della propria chat (serve ai proprietari per le notifiche);
- solo chat private (nei gruppi il bot non risponde a ogni messaggio); foto e messaggi vocali ricevono una risposta gentile in due lingue;
- la lingua si riconosce dal testo e, se non è chiaro, dalla lingua dell'app Telegram;
- gli **update duplicati** ricevono una sola risposta, e c'è un limite di messaggi per chat;
- risposte in HTML con **escape** di tutto il testo (da Claude e dalla guida);
- il token del bot fa parte dell'URL dell'API, quindi **non finisce mai nei log**: c'è un test apposta.

**Provarlo in locale** (dry-run, senza bot): esempi pronti in [`docs/telegram.http`](docs/telegram.http).

```bash
curl -X POST http://localhost:8000/webhooks/telegram \
  -H "Content-Type: application/json" \
  -d '{"update_id":1,"message":{"message_id":1,"date":0,"chat":{"id":42,"type":"private"},"text":"Posso portare il cane?"}}'
```

**Il tuo bot:** crealo con [@BotFather](https://t.me/BotFather) (`/newbot`), poi in Google Cloud Shell esegui una volta [`deploy/telegram-setup.sh`](deploy/telegram-setup.sh). Lo script chiede il token (input nascosto), lo salva in Secret Manager con un segreto casuale per il webhook, attiva Telegram su Cloud Run e registra il webhook, i comandi e le descrizioni del bot.

## WhatsApp

### Provarlo in dry-run (senza account Meta)

Con il server avviato in locale (`APP_ENV=development`, `WHATSAPP_DRY_RUN=true`):

```bash
# 1. Verifica del webhook (quello che fa Meta quando salvi l'URL): risponde 12345
curl "http://localhost:8000/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=change-me&hub.challenge=12345"

# 2. Un ospite scrive in italiano: la risposta mostra il messaggio che verrebbe inviato
curl -X POST http://localhost:8000/webhooks/whatsapp \
  -H "Content-Type: application/json" \
  -d '{"object":"whatsapp_business_account","entry":[{"id":"WABA_ID","changes":[{"field":"messages","value":{"messaging_product":"whatsapp","messages":[{"from":"390000000001","id":"wamid.demo-1","timestamp":"1766400000","type":"text","text":{"body":"Posso portare il cane?"}}]}}]}]}'
```

Altri esempi pronti (messaggio vocale, ricevuta di consegna, messaggio duplicato) sono in [`docs/whatsapp.http`](docs/whatsapp.http).

Cosa gestisce l'adattatore:

- verifica della firma **HMAC-SHA256** (`X-Hub-Signature-256`) sul corpo originale della richiesta;
- solo i messaggi di testo arrivano al nucleo; foto e vocali ricevono una risposta cortese in italiano e inglese;
- le ricevute «consegnato» e «letto» vengono ignorate con `200 OK`;
- i **messaggi duplicati** (Meta può reinviarli) ricevono una sola risposta;
- c'è un limite di messaggi per numero, e i numeri di telefono sono mascherati nei log (`***001`).

### Collegare la vera Meta Cloud API

1. Su [developers.facebook.com](https://developers.facebook.com/) crea un'app di tipo *Business* e aggiungi il prodotto **WhatsApp**.
2. Copia il **Phone number ID**, un **access token** (meglio permanente, da un System User) e l'**App Secret** (Impostazioni → Base).
3. Imposta le variabili `WHATSAPP_DRY_RUN=false`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET` e un `WHATSAPP_VERIFY_TOKEN` difficile da indovinare.
4. In *WhatsApp → Configuration* indica come Callback URL `https://<il-tuo-dominio>/webhooks/whatsapp` con lo stesso verify token, e iscriviti al campo **messages**.
5. Scrivi al numero di test: la risposta arriva in chat.

## Test e CI

```bash
pytest                       # 286 test (~10 s dopo il primo download del modello)
pytest -m "not model"        # 248 test veloci, senza il modello di embedding
pytest --cov=app             # con la copertura (~97%)
ruff check . && ruff format --check .
```

- I test **non chiamano mai API a pagamento**: il nucleo è provato con oggetti finti e con il Mock, Claude con un client finto.
- Test di architettura: il nucleo non deve importare FastAPI, gli adattatori o la configurazione.
- Test di qualità della ricerca con il modello reale: le domande di prova devono trovare la sezione giusta.
- Test del sito: ogni testo esiste in entrambe le lingue e non c'è nessun `innerHTML` (protezione da XSS).

A ogni push **GitHub Actions** esegue `ruff`, poi `pytest` su Python 3.12 e 3.13 con una soglia di copertura dell'85%, poi la build dell'immagine Docker con uno smoke test, e infine il deploy (solo su `main`).

## Deploy

Il sito gira su **Google Cloud Run** (regione europe-west1) e si aggiorna da solo:

1. push su `main` → lint, test e verifica Docker;
2. se tutto è verde, GitHub Actions costruisce l'immagine, la carica su Artifact Registry e la pubblica su Cloud Run;
3. uno smoke test controlla `/health` sull'URL pubblico.

**Sicurezza:**

- GitHub accede a Google Cloud **senza chiavi salvate** (Workload Identity Federation / OIDC), e solo da questo repository e dal branch `main`;
- la chiave di Anthropic è in **Secret Manager** e può leggerla solo il servizio;
- due service account con i permessi minimi, uno per il deploy e uno per l'esecuzione.

La configurazione iniziale è uno script da eseguire una sola volta in Cloud Shell: [`deploy/gcp-setup.sh`](deploy/gcp-setup.sh).

**Protezione del budget**, su più livelli:

- limite di spesa mensile nella console di Anthropic;
- al massimo `LLM_DAILY_LIMIT=300` chiamate a Claude al giorno, poi risponde il Mock;
- 20 messaggi al minuto per IP;
- `max_tokens=400` e passaggio automatico al Mock se l'API dà errore;
- Cloud Run con al massimo 1 istanza, che si spegne quando non ci sono visitatori.

## Limiti e idee per il futuro

**Limiti attuali:**

- Il provider **Mock** non ragiona: cita il frammento più simile. Per argomenti vicini ma non coperti (es. i matrimoni) non passa la domanda ai proprietari, mentre Claude lo fa.
- La memoria della conversazione e i contatori (limiti, messaggi già visti) stanno nella RAM del server: vanno bene con una sola istanza e si azzerano quando il server si spegne.
- Le risposte dei proprietari per il sito aspettano in memoria per 30 minuti: se l'ospite ha chiuso la scheda, non le vedrà (per questo resta anche il pulsante email).
- La guida si aggiorna modificando i file Markdown e rifacendo il deploy.

**Idee:**

- un piccolo pannello per modificare la guida;
- ricerca ibrida (BM25 + embedding) e pgvector per guide più grandi;
- contatori in Redis o Firestore, per lavorare con più istanze.

---

## Autore

**Elena** — sviluppatrice Python

- GitHub: [@ElenaPalermo](https://github.com/ElenaPalermo)
- LinkedIn: [elena-palermo-6581413aa](https://www.linkedin.com/in/elena-palermo-6581413aa)

## Crediti

- Font: [Playfair Display](https://fonts.google.com/specimen/Playfair+Display) e [Inter](https://fonts.google.com/specimen/Inter) (Google Fonts, licenza SIL Open Font License).
- Illustrazioni: SVG originali realizzati per questo progetto.
- Modello di embedding: [paraphrase-multilingual-MiniLM-L12-v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2) (Apache 2.0), nella versione ONNX di fastembed.

## Licenza

[MIT](LICENSE)

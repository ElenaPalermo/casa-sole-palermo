# Casa Sole Palermo — assistente FAQ omnicanale (RAG + LLM)

[![CI](https://github.com/ElenaPalermo/casa-sole-palermo/actions/workflows/ci.yml/badge.svg)](https://github.com/ElenaPalermo/casa-sole-palermo/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue)
![Coverage](https://img.shields.io/badge/coverage-%E2%89%A585%25-brightgreen)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

Un assistente intelligente per un B&B immaginario nel centro storico di Palermo: risponde alle domande degli ospiti sulla base della knowledge base, sia nella chat del sito web sia su WhatsApp, mostra le fonti di ogni risposta e, quando non conosce la risposta, lo dice onestamente e passa la domanda al proprietario.

> ⚠️ **Progetto dimostrativo.** Casa Sole Palermo è un B&B immaginario: tutti i dati sono inventati. Il progetto è stato realizzato come portfolio.

**🌐 Demo online:** https://casa-sole-palermo-xtwois7nta-ew.a.run.app — apri la chat in basso a destra (oppure [vai direttamente alla chat](https://casa-sole-palermo-xtwois7nta-ew.a.run.app/#chat)). La prima risposta può richiedere 10–20 secondi: il server si "sveglia" quando arriva un visitatore.

🚧 Progetto in fase di sviluppo.

## Tecnologie (piano)

- **Backend:** Python 3.12+, FastAPI, Pydantic v2
- **RAG:** `fastembed` (modello di embedding multilingue, eseguito in locale, senza torch) + indice vettoriale con numpy
- **LLM:** Anthropic Claude API (`claude-haiku-5-5`) + provider Mock per funzionare anche senza chiave API
- **Canali:** widget di chat web (HTML/CSS/JS) e WhatsApp Business (Meta Cloud API)
- **Qualità e avvio:** pytest, ruff, GitHub Actions, Docker
- **Hosting:** Google Cloud Run (Docker), deploy automatico da GitHub Actions

## Qualità

A ogni push GitHub Actions esegue automaticamente:

- `ruff check` e `ruff format --check` (stile e errori comuni);
- `pytest` su Python 3.12 e 3.13, con la misura della copertura: la build fallisce se scende sotto l'85% (oggi è circa il 95%).

I test non chiamano mai API a pagamento: usano il provider Mock.

## Licenza

MIT

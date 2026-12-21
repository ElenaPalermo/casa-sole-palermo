# Casa Sole Palermo — assistente FAQ omnicanale (RAG + LLM)

Un assistente intelligente per un B&B immaginario nel centro storico di Palermo: risponde alle domande degli ospiti sulla base della knowledge base, sia nella chat del sito web sia su WhatsApp, mostra le fonti di ogni risposta e, quando non conosce la risposta, lo dice onestamente e passa la domanda al proprietario.

> ⚠️ **Progetto dimostrativo.** Casa Sole Palermo è un B&B immaginario: tutti i dati sono inventati. Il progetto è stato realizzato come portfolio.

🚧 Progetto in fase di sviluppo.

## Tecnologie (piano)

- **Backend:** Python 3.12+, FastAPI, Pydantic v2
- **RAG:** `fastembed` (modello di embedding multilingue, eseguito in locale, senza torch) + indice vettoriale con numpy
- **LLM:** Anthropic Claude API (`claude-haiku-5-5`) + provider Mock per funzionare anche senza chiave API
- **Canali:** widget di chat web (HTML/CSS/JS) e WhatsApp Business (Meta Cloud API)
- **Qualità e avvio:** pytest, ruff, GitHub Actions, Docker
- **Hosting:** Hugging Face Spaces (Docker)

## Licenza

MIT

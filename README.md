# Casa Sole Palermo — омниканальный FAQ-ассистент (RAG + LLM)

Умный ассистент для вымышленного B&B в Палермо: отвечает гостям по базе знаний в веб-чате и в WhatsApp, показывает источники ответа и честно передаёт вопрос хозяину, если не знает ответа.

> ⚠️ **Демо-проект.** Casa Sole Palermo — вымышленный B&B, все данные придуманы. Проект создан для портфолио.

🚧 Проект в разработке. Ход работы описан в [progektstatus.md](progektstatus.md).

## Технологии (план)

- **Backend:** Python 3.12+, FastAPI, Pydantic v2
- **RAG:** `fastembed` (мультиязычная модель эмбеддингов, локально, без torch) + векторный индекс на numpy
- **LLM:** Anthropic Claude API (`claude-haiku-5-5`) + Mock-провайдер для работы без ключа
- **Каналы:** веб-виджет чата (HTML/CSS/JS) и WhatsApp Business (Meta Cloud API)
- **Качество и запуск:** pytest, ruff, GitHub Actions, Docker
- **Хостинг:** Hugging Face Spaces (Docker)

## Лицензия

MIT

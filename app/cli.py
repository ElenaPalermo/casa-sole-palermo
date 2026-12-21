"""Ask the assistant from the terminal (handy before the web adapter exists).

Usage:
    python -m app.cli "What time is breakfast?"
    python -m app.cli "Posso portare il cane?" --lang it
"""

import argparse
import json
import logging

from app.bootstrap import build_assistant
from app.config import get_settings
from app.core.models import AssistantRequest


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Ask the Casa Sole assistant a question.")
    parser.add_argument("question")
    parser.add_argument("--lang", choices=["en", "it"], default="en")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.WARNING)
    assistant = build_assistant(get_settings())
    reply = assistant.answer_question(AssistantRequest(text=args.question, lang=args.lang))
    print(json.dumps(reply.model_dump(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

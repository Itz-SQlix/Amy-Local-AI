# Amy — Local AI Assistant

A privacy-first local AI assistant featuring Ollama inference, persistent memory, retrieval-augmented generation (RAG), read-only web context, task handling, and a capability-boundary layer for safer tool use.

## Setup

Requirements: Python 3.10+ and [Ollama](https://ollama.com/).

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirments.txt
ollama pull phi3:mini
ollama create amy -f Modelfile
python chat.py
```

## Project layout

- `chat.py`, `chat_fast.py`: assistant entry points
- `memory.py`, `memory_layers.py`: memory management
- `rag/`: document ingestion, indexing, and retrieval
- `web_context.py`: read-only web context
- `tools_registry.py`, `intents.py`: tool and intent handling
- `ui.py`: user interface

## Tests

```bash
python -m pytest
```

Some tests may require a local Ollama model or locally initialized data.

## Privacy

Personal runtime data, memory stores, task histories, ledgers, cached queries, credentials, model weights, and virtual environments should remain local and are excluded from version control.

See the included architecture, RAG, and Capability Boundary Layer guides for further details.

## Status

An evolving personal project; interfaces and setup may change.
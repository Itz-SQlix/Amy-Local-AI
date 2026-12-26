# Amy — Local AI Assistant

Amy is a privacy-first, locally running AI assistant built around a local language model. The project combines conversational interaction with persistent memory, retrieval-augmented generation (RAG), web context retrieval, task handling, and a capability-boundary layer for safer tool use.

## Project goals

- Keep inference and personal memory on the local machine.
- Provide short- and long-term memory with explicit local persistence.
- Retrieve relevant local knowledge through a RAG pipeline.
- Support read-only web context retrieval.
- Gate tool execution through intent, permission, and capability checks.

## Architecture

The application is organized around a chat interface and agent core, with separate modules for memory, retrieval, web context, task handling, and tool registration. The `rag/` package contains document ingestion, indexing, and search components.

## Requirements

- Python 3.10+ (the original development environment used Python 3.14)
- [Ollama](https://ollama.com/)
- A local model matching the included `Modelfile` (currently `phi3:mini`)

Install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirments.txt
```

Prepare the model and start the application (adjust commands to your local Ollama setup):

```bash
ollama pull phi3:mini
ollama create amy -f Modelfile
python chat.py
```

The repository also includes `chat_fast.py`, `ui.py`, and `run_amy.sh`; consult the project guides for their intended workflows.

## Tests

Run the test suite with:

```bash
python -m pytest
```

Some tests may require a configured local Ollama model or local data/index setup.

## Privacy and local data

Runtime files containing personal memory, task history, ledger entries, and cached search queries are intentionally excluded from version control. Create your own local data files when running Amy. Do not commit secrets, personal data, local model weights, or virtual environments.

## Project documentation

See the included Markdown and text guides for the RAG implementation, capability-boundary layer (CBL), architecture, and usage notes.

## Status

This is an active personal project. Interfaces and setup steps may change as the agent evolves.

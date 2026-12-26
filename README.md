# Amy — Local AI Assistant

Amy is a privacy-first, locally running AI assistant built around a local language model. The project combines conversational interaction with persistent memory, retrieval-augmented generation (RAG), web context retrieval, task handling, and a capability-boundary layer for safer tool use.

## Project goals

- Keep inference and personal memory on the local machine.
- Provide short- and long-term memory with explicit local persistence.
- Retrieve relevant local knowledge through a RAG pipeline.
- Support read-only web context retrieval.
- Gate tool execution through intent, permission, and capability checks.

## Architecture

The application is organized around a chat interface and agent core, with separate modules for memory, retrieval, web context, task handling, and tool registration. See the project guides for design notes and implementation status.

## Requirements

- Python 3.10 or newer (the original development environment used Python 3.14).
- [Ollama](https://ollama.com/).
- A local model matching the included `Modelfile` (currently `phi3:mini`).

## Installation

Create and activate a virtual environment.

**Windows (PowerShell):**

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

**Linux / macOS:**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

The optional development dependencies (including pytest) can be installed with:

```bash
python -m pip install -r requirements-dev.txt
```

## Run Amy

```bash
ollama pull phi3:mini
ollama create amy -f Modelfile
python chat.py
```

Adjust the Ollama model and server settings using the environment variables documented in the source. The repository also includes `chat_fast.py`, `ui.py`, and `run_amy.sh`; consult the project guides for their intended workflows.

## Tests

Install development dependencies, then run:

```bash
python -m pytest
```

**Test-suite caveat:** the current repository contains a mixture of pytest-style checks and standalone/manual test scripts. Some tests write local runtime files, expect pre-existing personal memory data, or assume a specific local machine path. They are not yet a clean, isolated CI suite; run them in a disposable development environment and review each script before executing it.

## Optional system monitoring

The CPU and process-list tools use `psutil`. Install it if you want those features:

```bash
python -m pip install psutil
```

## Privacy and local data

Runtime files containing personal memory, task history, ledger entries, and cached search queries are intentionally excluded from version control. Create your own local data files when running Amy. Do not commit secrets, personal data, local model weights, or virtual environments.

## Project documentation

See the included Markdown and text guides for the RAG design notes, capability-boundary layer (CBL), architecture, and usage notes.

## Status

This is an active personal project. Interfaces and setup steps may change as the agent evolves.

# Student AI Assistant

A student-focused assistant built with Python, SQLite, and the Model Context Protocol (MCP).

## Features
- Manage student profiles and subjects
- Record attendance and calculate attendance percentages
- Manage assignments and deadlines
- Record and view marks
- Calculate average marks percentage
- Save and search personal notes

## Technology Stack
- Python 3.12
- SQLite
- MCP Python SDK (FastMCP)
- Pytest

## Setup

Activate the virtual environment in PowerShell:

```powershell
.\venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
python -m pip install -r requirements.txt
```

Run tests:

```powershell
python -m pytest tests -v
```

Start the MCP server:

```powershell
python -m src.server
```

## Limitations
- Authentication and per-student authorization are not implemented yet.
- Average marks percentage is not official CGPA.
- Use synthetic data during development.

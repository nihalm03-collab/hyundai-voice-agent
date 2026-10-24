# Hyundai Malayalam Voice Agent

A Python-based Malayalam conversational voice-agent project built around Pipecat, PJSUA2/SIP, configurable speech-to-text and text-to-speech providers, and FastAPI.

> **Status:** Sanitized starter version. Secrets, local Git history, caches, and generated recordings are excluded. This is not a turnkey production deployment; configure and test integrations in an authorized environment before using real calls.

## Highlights

- Malayalam-first conversational voice pipeline
- Configurable LLM, STT, and TTS providers
- SIP/PJSUA2 call handling
- Call state, session utilities, prompts, and validation helpers
- Docker-based development setup

## Setup

1. Copy `.env.example` to `.env` and fill in only the settings needed for your test environment.
2. Install dependencies from `requirements.txt` in a Python virtual environment.
3. Configure your own SIP server and test extensions. Defaults are localhost placeholders and will not connect to company infrastructure.
4. Start the app using the command appropriate for your environment, then verify the application before testing calls.

Never commit `.env` or paste credentials into source files.

## Optional database and integrations

Database-related functions remain in the code, but no company database host, username, or password is included. Set `MYSQL_*` values only if you have an authorized database and the expected schema; otherwise database-backed features will not work.

Poptalk integration uses `POPTALK_API_TOKEN`. DoubleTick/WhatsApp integration uses `DOUBLETICK_API_KEY`. Leave these empty to avoid configuring those integrations. Confirm you are authorized to use any company-specific prompts, endpoints, vehicle data, or credentials.

## Testing

Run `pytest`. Some legacy tests may require native telephony dependencies or external services not included in a basic development environment. Validate the runtime in a configured development environment before production use.

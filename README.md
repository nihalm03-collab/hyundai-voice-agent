# Hyundai Malayalam Voice Agent

A Python-based Malayalam conversational voice-agent starter built around Pipecat, PJSUA2/SIP, configurable speech-to-text and text-to-speech providers, and a FastAPI application.

> **Status:** Sanitized starter version. Database persistence is intentionally disabled. Poptalk and WhatsApp integrations require credentials supplied through environment variables and are not configured by default. This repository is not a turnkey production deployment.

## Highlights

- Malayalam-first conversational voice pipeline
- Configurable LLM, STT, and TTS providers
- SIP/PJSUA2 call handling
- Call state and session utilities
- Vehicle enquiry prompts and validation helpers
- Docker-based development setup

## Setup

1. Copy `.env.example` to `.env` and fill in credentials for providers you choose to use. Never commit `.env`.
2. Install the dependencies from `requirements.txt` in a virtual environment.
3. Configure SIP settings for your own test environment. Defaults use localhost and will not connect to any company infrastructure.
4. Start the app using the command appropriate for your deployment and verify health endpoints before testing calls.

## Database and follow-up features

Database access and persistence have been removed from this starter version. Call/customer persistence, database-backed extension lookup, and database API-status logging will not work until a storage layer is intentionally reintroduced.

## Optional integrations

Poptalk (`POPTALK_API_TOKEN`) and WhatsApp/DoubleTick (`DOUBLETICK_API_KEY`) integrations are disabled when their environment variables are empty. Use only credentials and endpoints you are authorized to access.

## Security

The original Git history, local recordings, caches, and `.env` files are excluded. Rotate any credential that was previously hardcoded if it may still be active. Confirm you have permission to use company-specific prompts, endpoints, and vehicle data in your deployment environment.

## Testing

Run `pytest`. Some legacy tests may require modules or native dependencies not included in this starter package; validate the runtime in a configured development environment before production use.

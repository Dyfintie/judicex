# Judicex on Railway

Deploy the repository root as a Docker service and mount a persistent volume at `/data`. The entry point uses one threaded Gunicorn worker because active call rooms and Deepgram streams live in that process. Keep one instance for this demo. The database and uploaded files live on the volume. A restart requires fresh invitations for any ongoing calls.

## Web service

Configure these variables in Railway before generating a public HTTPS domain.

| Variable | Value |
| --- | --- |
| `JUDICEX_INTAKE_DEMO` | `1` |
| `JUDICEX_INTAKE_WORKFLOW` | `langgraph` |
| `JUDICEX_DB` | `/data/judicex.db` |
| `JUDICEX_SECRET_KEY` | A generated session secret |
| `JUDICEX_LOCAL_PASSWORD` | A private lawyer password, or set `JUDICEX_LOCAL_PASSWORD_HASH` |
| `DEEPGRAM_API_KEY` | Server-side Deepgram key |
| `JUDICEX_INTAKE_AGENT_KEY` | Optional server-side Google AI Studio key |
| `JUDICEX_INTAKE_AGENT_MODEL` | Optional Gemini model override |
| `JUDICEX_INTAKE_RTC_CONFIG` | JSON with the reachable TURN endpoint and its credentials |

The cloud entry point defaults to Gemini 3.8 Flash when an AI Studio key is present. To use a private OpenAI-compatible proxy, set `JUDICEX_INTAKE_AGENT_URL` and `JUDICEX_INTAKE_AGENT_MODEL` explicitly. Deepgram streams captions after both participants consent. LangGraph uses finalized statements to update the draft and follow-up questions. Gemini adds model-assisted extraction and the lawyer's Copilot chat. The local field rules still run when the model is unavailable. The hosted image uses manual statements as the speech fallback.

## Video relay

Use an authenticated managed TURN relay for calls between different networks. Set the web service's RTC configuration to the relay URLs and credentials issued by your provider. The example below uses TURN over TLS on port 443. Include the provider's UDP option when available.

```json
{
  "iceServers": [{"urls": "turns:RELAY_HOST:443?transport=tcp", "username": "TURN_USER", "credential": "TURN_PASSWORD"}],
  "iceTransportPolicy": "relay",
  "bundlePolicy": "max-bundle"
}
```

Without a TURN provider, use STUN for direct ICE connections. This can connect peers on compatible networks. Test from two separate networks before handing out a remote demonstration link.

Verify the public lawyer sign-in, start a fictional matter, and open the copied invitation on a device using a separate network. Check the audio and video first, then consent, captions, upload, form review and draft save. The current WhatsApp bridge expects a locally paired daemon. Use the reviewed draft download on the hosted demo.

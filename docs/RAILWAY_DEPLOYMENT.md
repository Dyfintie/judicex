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
| `JUDICEX_DEEPGRAM_LANGUAGE` | Optional Nova-3 language override. The default is multilingual with English and Hindi hints |
| `JUDICEX_INTAKE_AGENT_KEY` | Optional server-side Google AI Studio key |
| `JUDICEX_INTAKE_AGENT_MODEL` | Optional Gemini model override |
| `JUDICEX_INTAKE_RTC_CONFIG` | JSON with the reachable TURN endpoint and its credentials |

The cloud entry point defaults to Gemini 3.8 Flash when an AI Studio key is present. To use a private OpenAI-compatible proxy, set `JUDICEX_INTAKE_AGENT_URL` and `JUDICEX_INTAKE_AGENT_MODEL` explicitly. Deepgram streams captions after both participants consent. LangGraph uses finalized statements to update the draft and follow-up questions. The lawyer can select **Run Agent** mid-call to review all finalized statements so far and update the form suggestions. Gemini also powers the lawyer's Copilot chat. The local field rules still run when the model is unavailable. The hosted image uses manual statements as the speech fallback.

## Use EasyCLIProxyAPI over Tailscale

On the laptop, connect Tailscale and start EasyCLIProxyAPI with the Antigravity account signed in. Keep EasyCLIProxyAPI on `127.0.0.1:8317`. Run `python3 deploy/easycli_gateway.py` with `JUDICEX_GATEWAY_BIND` set to the output of `tailscale ip -4` and `JUDICEX_INTAKE_AGENT_KEY` set to a generated bearer token. The gateway listens on the Tailnet address at port `8318` and requires the token for chat completions. The laptop and proxy must be running when Copilot is used.

In the Railway web service, set the following variables.

| Variable | Value |
| --- | --- |
| `JUDICEX_TAILSCALE` | `1` |
| `TS_AUTHKEY` | One-time Tailscale enrollment key, stored as a sealed variable |
| `JUDICEX_INTAKE_AGENT_HTTP_PROXY` | `http://127.0.0.1:1055` |
| `JUDICEX_INTAKE_AGENT_URL` | `http://LAPTOP_TAILSCALE_IP:8318/v1` |
| `JUDICEX_INTAKE_AGENT_MODEL` | `gemini-3-flash` or an available EasyCLIProxyAPI model ID |
| `JUDICEX_INTAKE_AGENT_KEY` | The laptop gateway bearer token |

Keep `/data` mounted so the cloud device's enrollment survives deploys. Remove `TS_AUTHKEY` once the Railway device has joined. The HTTP connection to the gateway travels inside Tailscale's encrypted network. Check that the tailnet policy lets the Railway device reach the laptop's TCP port `8318`. For a smoke test, start a fictional consultation and verify that the lawyer's Copilot returns a streamed answer grounded in its transcript or an uploaded document.

## Call updates and video relay

Judicex sends room updates, WebRTC offers and answers, and live captions to each browser over a same-origin WebSocket. The lawyer uses their workspace session and the client sends the invitation key in the first socket message. HTTPS polling resumes automatically when the socket is unavailable. The hosted worker accepts up to six room sockets so other requests can still run.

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

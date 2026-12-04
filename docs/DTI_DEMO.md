# DTI demo — Video consultation to client intake

Judicex starts with the [original open-source matter workspace](https://github.com/JustVugg/judicex). This demo adds a private client link, a two-person WebRTC call, file upload into an existing matter, and a reviewable intake draft for a fictional unpaid invoice.

## Start the demo

From a fresh checkout, with Python 3.11 or newer:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
JUDICEX_INTAKE_DEMO=1 JUDICEX_LOCAL_PASSWORD='dti-demo-only' \
  judicex web --db ./dti-demo.db --port 5051
```

Open [the Judicex workspace](http://127.0.0.1:5051/matters) in Firefox. Use a fresh demo database and fictional details. In the lawyer view, sign in with `dti-demo-only` and create a matter titled **Asha Rao — unpaid invoice**. Open **Video intake demo** from the sidebar. Run the demo on one computer with two Firefox contexts, for example a regular and a private window. Camera and microphone access require localhost or HTTPS. Use headphones or mute the playback on one side to avoid feedback. If the network or device prevents a direct WebRTC connection, the room can still demonstrate uploads and text intake.

### Optional local transcription

Install and cache the English speech model before presenting. Model setup downloads weights once. The intake transcription endpoint uses the local cache and runs on CPU.

```bash
pip install -e '.[intake]'
python -c 'from faster_whisper import WhisperModel; WhisperModel("base.en", device="cpu", compute_type="int8")'
```

Restart Judicex after installing the extra. Without the speech model, enter the scripted statement in the text box and explain that it is standing in for the transcript.

## Present both views

| Step | Lawyer | Client |
| --- | --- | --- |
| Connect | Choose the matter, create the invitation, and join with camera and mic | Open the copied link in a private window, upload `examples/dti_invoice.txt`, and join the call |
| Capture | Ask the client for their name and what happened | Check consent. Press **Transcribe my next answer**, speak one answer, and press **Stop and transcribe**. Check the text and press **Share statement**. Repeat per answer |
| Clarify | Watch the form populate. Read the follow-up question next to the empty due date | Share the due date in the third answer |
| Review | End the call, check supporting statements, edit a field or add a note, and save the reviewed draft | See the call-end confirmation |

Suggested client lines:

1. “My name is Asha Rao.”
2. “I sent the invoice to Northstar Studio on 12 November 2026 for 18,000 rupees.”
3. “Payment was due on 30 November 2026.”

To show a conflict, add “Payment was due on 5 December 2026.” The lawyer sees both candidates and their statement numbers with an empty due-date field. Compare with the uploaded invoice and enter the reviewed date.

The saved draft and original upload appear in the matter workspace. Until the lawyer saves, the room and shared statements are kept in the demo server's memory for up to two hours. Only selected audio segments are sent to the local server for transcription. The WebRTC call itself is peer-to-peer.

## Scope

The demo uses a rules-based feedback loop for one intake schema. It accepts statements one turn at a time. LangGraph orchestration and model-assisted extraction are future extensions. The sample intake is an internal draft. The inherited sources and litigation examples cover Italian law. Translated drafting templates retain their Italian jurisdiction, identifiers and citations. This localhost demo uses one lawyer workspace, temporary client invitations, and direct WebRTC. Production would require separate identities, matter-level authorization, retention controls and a remote call deployment with HTTPS and a relay.

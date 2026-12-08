# DTI demo — Video consultation to client intake

Judicex starts with the [original open-source matter workspace](https://github.com/JustVugg/judicex). The demo adds a private client link, a two-person WebRTC call, file upload into an existing matter, and a lawyer-reviewed intake draft. Use the setup below for either case. Follow [The Moved Fence](DTI_FARM_BOUNDARY_DEMO.md) for the farm scenario or the [manual transcript rehearsal](#manual-transcript-rehearsal) for the unpaid invoice.

## Intake design

Asha Rao invoiced Northstar Studio for design services. She uploads the [fictional invoice](../examples/dti_invoice.txt) and tells the lawyer what happened in her own words. The consultation ends with a reviewed fact summary in the matter. The lawyer can see which details came from the client and use the original upload to check them.

| Field | What it captures | Expected value | Follow-up when missing |
| --- | --- | --- | --- |
| Client name (`client`) | The person speaking with the lawyer | Asha Rao | What is your full name? |
| Other party (`other_party`) | The person or business that received the invoice | Northstar Studio | Who did you invoice? |
| Invoice amount (`amount`) | The invoice total with currency | 18,000 rupees | What amount and currency are on the invoice? |
| Invoice sent on (`sent_date`) | When the client says they sent the invoice | 12 November 2026 | On what date did you send the invoice? |
| Payment due on (`due_date`) | The payment date stated for this invoice | 30 November 2026 | What was the payment due date? |

The invoice amount captures the original total. A payment received or a remaining balance belongs in the lawyer's notes for this demo. The invoice sent date comes from the client's statement. An invoice's printed issue date can support the review, and the lawyer can ask when it was actually sent. The due date is the payment date described for this invoice.

### Review rules

- **Missing.** A field without a usable candidate stays blank and shows its follow-up question. An explicit date needs a day, month, and year.
- **Suggested.** One distinct candidate fills the draft input and shows its statement number. The lawyer can correct it after checking the statement and supporting file.
- **Conflicting.** Two distinct candidates stay visible with their statement numbers. An unedited input clears so the lawyer can resolve it. Any value the lawyer already entered stays in place for review. Two spellings of the same calendar date count as one candidate.
- **Saved.** The lawyer ends the call, reviews the values and notes, then saves the draft to the matter. Unresolved fields appear as `Pending` in the saved draft. The original client statements and the names of the uploads appear alongside the reviewed values.

The client checks the transcript and explicitly shares each statement. The lawyer can open the uploaded invoice from the consultation. A statement about a partial payment by itself leaves **Invoice amount** blank and explains why. Dates with ambiguous numeric ordering prompt the lawyer to confirm the day, month, and year.

### Acceptance checks

| Rehearsal step | Pass condition |
| --- | --- |
| Open the invitation and upload the sample invoice | The lawyer sees the file and can open it from the same matter. The client can join using the invitation. |
| Share statements 1 and 2 from the script below | Client name, other party, invoice amount, and sent date match the table. Each shows its source statement. Payment due stays blank and prompts the lawyer to ask. |
| Share statement 3 | Payment due suggests 30 November 2026 and cites statement 3. If the client repeats it as “November 30th, 2026,” there is still one due-date candidate. |
| Introduce the conflicting due date | The input clears and both dates appear with their statement numbers. The lawyer checks the upload and enters 30 November 2026. |
| End the call and save | The matter contains the uploaded invoice and a reviewed draft with the five expected values, supporting statements, and the lawyer's note. The conversation rehearsal passes through either local transcription or manual entry. |

## Start the demo

From a fresh checkout, with Python 3.11 or newer:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
JUDICEX_INTAKE_DEMO=1 JUDICEX_LOCAL_PASSWORD='dti-demo-only' \
  judicex web --db ./dti-demo.db --port 5051
```

Open [the lawyer intake workspace](http://127.0.0.1:5051/intake) in Firefox and sign in with `dti-demo-only`. For the invoice, select **Unpaid invoice** and create a matter titled **Asha Rao — unpaid invoice**. For the farm scenario, follow the [farm setup and script](DTI_FARM_BOUNDARY_DEMO.md#set-up-before-presenting). Use fictional details and a fresh demo database.

Run both roles on one computer with two Firefox windows, one regular and one private. Start with headphones or mute playback on one side to avoid feedback. Camera and microphone access require localhost or HTTPS. If WebRTC fails, uploads and manual text intake remain available. For live English captions, install and cache the [local speech model](#optional-local-transcription) before starting the server.

### Connect a phone over Tailscale

Use a private HTTPS [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) URL for the lawyer view and create the invitation from that page. The client can then open the same HTTPS origin on the phone. Both devices need access to the same tailnet.

If the direct WebRTC call stalls, start Judicex with `JUDICEX_INTAKE_RTC_CONFIG` set to a JSON `RTCConfiguration`. Provide an authenticated TURN relay reachable from both devices. For example:

```json
{
  "iceServers": [{
    "urls": "turns:relay.example.test:5349?transport=tcp",
    "username": "<relay-user>",
    "credential": "<relay-password>"
  }],
  "iceTransportPolicy": "relay",
  "bundlePolicy": "max-bundle"
}
```

Use credentials from your own relay. Judicex sends this configuration only to the signed-in lawyer and the client with a valid invitation. When an ICE server is configured, the browser requests a smaller video stream for the call.

### Optional Deepgram live transcription

Install the streaming extra and set `DEEPGRAM_API_KEY` in the Judicex server's private environment before starting it.

```bash
pip install -e '.[deepgram,intake]'
```

Both participants must consent before microphone audio goes to Deepgram Nova-3. Both screens show interim text while each person speaks. Judicex uses finalized captions for intake suggestions and the saved transcript. If the streaming service disconnects, Judicex switches the affected speaker to local transcription when the local model is available. Use fictional details for this demo.

### Optional local transcription

Install and cache the English speech model before presenting. Model setup downloads weights once. The intake transcription endpoint uses the local cache and runs on CPU.

```bash
pip install -e '.[intake]'
python -c 'from faster_whisper import WhisperModel; WhisperModel("small.en", device="cpu", compute_type="int8")'
```

Restart Judicex after installing the extra. The app prefers the cached English `small.en` model and can fall back to the cached `base.en` model. Choose a different local model or cache path with `JUDICEX_INTAKE_WHISPER_MODEL`. If local transcription is unavailable, enter the scripted statement in the text box and tell the audience you're using manual entry.

### Optional LangGraph workflow

**Ask next** shows up to three follow-ups and prioritizes conflicting fields. Ending the call changes the workflow to lawyer review, where the lawyer can edit the fields and save the draft. The built-in runner and the optional LangGraph runner use the same rules. Both run locally without an API key.

```bash
pip install -e '.[workflow]'
export JUDICEX_INTAKE_WORKFLOW=langgraph
```

Restart the demo from that shell. [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)

### Send the farm draft to your WhatsApp

Use the local WhatsApp MCP daemon with your own paired account and a direct self-chat. The daemon must be running on the Judicex host at `127.0.0.1:8787`, with its default `~/.whatsapp-mcp/transfers/uploads` directory. Keep the demo login enabled and sign in as the lawyer. Set the following on the Judicex server and restart it. Replace the example with your country code and phone number.

```bash
export JUDICEX_INTAKE_WHATSAPP_TO='919876543210@s.whatsapp.net'
curl --noproxy '*' -fsS http://127.0.0.1:8787/readyz
```

Use fictional case details and select **End call & send to WhatsApp** from the lawyer screen. After the final captions finish, the daemon sends one text document with the six form fields, statements or transcript, notes, upload names and source references. Make corrections and enter notes before using the send button. The lawyer can then save the reviewed draft to the matter. The regular **End call** button is available for rehearsals without WhatsApp. [Actor script](DTI_FARM_BOUNDARY_SCRIPT.md)

## Present both views

### Live transcription and form filling

1. Join the video call on both devices and check the consent box under **Live transcript** on each. Both screens show speaker-labelled captions. With Deepgram configured, interim text appears while the speaker is talking. Local transcription processes short audio clips on the demo server.
2. Speak naturally. The lawyer sees suggested values and their source statements as the client speaks. The next-question prompt highlights conflicting or missing information. An optional model uses both sides of the conversation to interpret short answers, with client statements as the source for filled fields.
3. Select **End call** to finish the last audio segments. Review and save the draft to the matter. The saved draft includes the transcript. The manual **Record my answer** and **Share statement** controls are available if live transcription is paused or unavailable.

### Lawyer Copilot and uploads

- **Ask next** shows up to three questions, with conflicts ahead of missing fields. **Intake form** shows suggestions, their source statements, and which values the lawyer has checked against the evidence. A new conflict clears the check for that field.
- **Copilot** answers a free-text query or one of the shortcuts using the draft, client uploads from this room, and the recent transcript when both participants consent. Use **Check draft** to compare the fields against the files, or **Draft summary** for a reviewable case summary. Open the cited file or transcript line to validate the answer.
- While Copilot is working, its activity panel shows which files it reads or extracts and when it starts writing. The answer appears as it arrives. Citations remain available after the answer completes.
- PDF, DOCX and text uploads reuse the matter's extracted text. For an image or scanned PDF, asking Copilot about the uploads runs local English OCR if Tesseract and its English language data are available. Scanned PDFs also require Poppler's `pdftoppm`. The demo reads the first six scan pages and labels partial or unreadable extracts.

To use Antigravity with EasyCLIProxyAPI, sign in with Google under the proxy’s **Antigravity** provider. On this laptop, the local proxy uses port 8317. Find the exact Gemini model ID available to the account:

```bash
curl --noproxy '*' -fsS http://127.0.0.1:8317/v1/models | jq -r '.data[].id'
```

If your proxy requires an API key, include its bearer token in that request and set `JUDICEX_INTAKE_AGENT_KEY` on the server. Set the model ID as listed and start or restart the Judicex process with these environment variables:

```bash
export JUDICEX_INTAKE_AGENT_URL=http://127.0.0.1:8317/v1
export JUDICEX_INTAKE_AGENT_MODEL='<model ID returned above>'
export JUDICEX_INTAKE_WORKFLOW=langgraph
```

Copilot waits 30 seconds for the model by default. A local model running on a laptop CPU can take longer, especially on its first request. Set `JUDICEX_INTAKE_AGENT_TIMEOUT` to a value in seconds, up to 600, such as `export JUDICEX_INTAKE_AGENT_TIMEOUT=180`.

Use fictional consultation details when using the demo with a hosted model. The proxy receives transcript text. Whisper processes microphone audio locally. Local form suggestions and follow-ups are available while the model is processing or if the proxy is unavailable. [CLIProxyAPI sign-in instructions](https://help.router-for.me/docker/docker)

### Manual transcript rehearsal

| Step | Lawyer | Client |
| --- | --- | --- |
| Connect | Choose or create the matter inline, create the invitation, and join with camera and mic | Open the copied link in a private window, upload `examples/dti_invoice.txt`, and join the call |
| Reconnect | If video stalls or fails, either participant can select **Reconnect video**. Select **Rejoin with camera and mic** after the restart. | Keep the same invitation open and select **Rejoin with camera and mic** once the lawyer has rejoined. Uploads and shared statements stay in the room. |
| Capture | Ask the client for their name and what happened | Check consent. Press **Record my answer**, speak one answer, and press **Stop and transcribe**. Check the text and press **Share statement**. Repeat per answer |
| Clarify | Watch the form populate with per-field review badges. Read the suggested follow-up for the empty due date | Share the due date in the third answer |
| Review | Preview or download the invoice from **Client uploads**, resolve any conflicting candidates, add notes, end the call, and save the reviewed draft (including source references) | See the call-end confirmation |

![Lawyer workspace showing the selected matter, saved draft, and source evidence for a disputed due date](screenshots/dti-lawyer-workspace.png)

![Client reviewing a typed statement before sharing it with the lawyer](screenshots/dti-client-statement.png)

Suggested client lines:

1. “My name is Asha Rao.”
2. “I sent the invoice to Northstar Studio on 12 November 2026 for 18,000 rupees.”
3. “Payment was due on 30 November 2026.”

To show a conflict, add “Payment was due on 5 December 2026.” The lawyer sees both candidates and their statement numbers with an empty due-date field. Compare with the uploaded invoice, enter **30 November 2026**, and add the note “Checked the payment due date against INV-DEMO-041.”

Use **Open matter documents** to see the saved draft and original upload together. The mic and camera controls affect each participant’s own media. Until the lawyer saves, the room and shared statements are kept in the demo server's memory for up to two hours. Only selected audio segments are sent to the local server for transcription. The WebRTC call itself is peer-to-peer.

## Rehearse before presenting

1. Open the [PowerPoint](Judicex_DTI.pptx) and introduce the client and lawyer views. Keep the two Firefox windows and the fictional invoice ready.
2. Switch to the demo after slide 4. Upload the invoice, join the call, and share the first two statements. Point out the suggested question for the missing due date.
3. Share both due dates. Let the audience see the conflict clear the suggested value. Open the invoice, confirm the date, end the call, and save under the matter.
4. Return to the deck and show how the team will measure time to a reviewed draft, field accuracy, and lawyer corrections.

Run the checks from the repository root with the demo's virtual environment activated. The Firefox rehearsal uses a disposable local database and simulated camera and microphone devices. It defaults to the invoice scenario; select the farm-boundary scenario with the land profile.

```bash
pip install -e '.[test]'
python -m unittest discover -s tests
python -m playwright install firefox
python -m scripts.rehearse_intake
python -m scripts.rehearse_intake --profile land
```

The land profile checks the six farm intake fields, competing Gat numbers 24 and 42, the lawyer's Check/Undo controls, attachment access, reconnecting with the same invitation, and saved draft recovery using typed statements. It does not test live speech recognition or Copilot. If WebRTC is unavailable, append `--text-only` to either scenario to check the intake and saved draft without joining or reconnecting video. This is a reduced check, not a full video rehearsal.

With the workflow and transcription extras installed and the Whisper weights cached, also try `python -m scripts.rehearse_intake --langgraph --speech-sample answer.wav`. Use a fictional sample saying “The payment was due on November 30, 2026.” The rehearsal checks the invite and attachment access, media controls, follow-up question, conflict, and final download.

## DTI work status

| Slot | Result |
| --- | --- |
| 1. Intake design | Complete. Scenario, fields, and [acceptance checks](#acceptance-checks). |
| 2. English UI | Complete. [PR #1](https://github.com/Dyfintie/judicex/pull/1). |
| 3. Lawyer workspace | Complete. Open the invoice and the selected matter from the live review. |
| 4. Client portal | Complete. [PR #3](https://github.com/Dyfintie/judicex/pull/3). |
| 5. Video call | Complete for the local demo. Two-participant video and mic, camera, and playback controls. |
| 6. Local transcription | Complete. [PR #2](https://github.com/Dyfintie/judicex/pull/2). |
| 7. Field extraction | Complete. [PR #4](https://github.com/Dyfintie/judicex/pull/4). |
| 8. Agent workflow | Complete for the demo. Follow-up prompts and an optional local LangGraph runner. |
| 9. QA and privacy | Complete for the demo. [Browser rehearsal](#rehearse-before-presenting) and automated access checks. |
| 10. Slides and rehearsal | Complete. [PowerPoint](Judicex_DTI.pptx) and [presenter sequence](#rehearse-before-presenting). |

## Scope

The demo uses a rules-based feedback loop for one intake schema and accepts statements one turn at a time. Model-assisted extraction remains a future extension. The sample intake is an internal draft. The inherited sources and litigation examples cover Italian law. Translated drafting templates retain their Italian jurisdiction, identifiers and citations. This localhost demo uses one lawyer workspace, temporary client invitations, and direct WebRTC. Production would require separate identities, matter-level authorization, retention controls and a remote call deployment with HTTPS and a relay.

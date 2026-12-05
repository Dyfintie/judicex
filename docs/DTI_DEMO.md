# DTI demo — Video consultation to client intake

Judicex starts with the [original open-source matter workspace](https://github.com/JustVugg/judicex). This demo adds a private client link, a two-person WebRTC call, file upload into an existing matter, and a reviewable intake draft for a fictional unpaid invoice.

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

The client checks the transcript and explicitly shares each statement. During this demo, document comparison is a lawyer review step. For the extraction handoff, a statement about a partial payment by itself should leave **Invoice amount** blank. The current prototype can suggest that payment as the invoice total, so this is a known case for the extraction owner to address.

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
| Capture | Ask the client for their name and what happened | Check consent. Press **Record my answer**, speak one answer, and press **Stop and transcribe**. Check the text and press **Share statement**. Repeat per answer |
| Clarify | Watch the form populate. Read the follow-up question next to the empty due date | Share the due date in the third answer |
| Review | End the call, check supporting statements, edit a field or add a note, and save the reviewed draft | See the call-end confirmation |

![Client reviewing a typed statement before sharing it with the lawyer](screenshots/dti-client-statement.png)

Suggested client lines:

1. “My name is Asha Rao.”
2. “I sent the invoice to Northstar Studio on 12 November 2026 for 18,000 rupees.”
3. “Payment was due on 30 November 2026.”

To show a conflict, add “Payment was due on 5 December 2026.” The lawyer sees both candidates and their statement numbers with an empty due-date field. Compare with the uploaded invoice, enter **30 November 2026**, and add the note “Checked the payment due date against INV-DEMO-041.”

The saved draft and original upload appear in the matter workspace. Until the lawyer saves, the room and shared statements are kept in the demo server's memory for up to two hours. Only selected audio segments are sent to the local server for transcription. The WebRTC call itself is peer-to-peer.

## Scope

The demo uses a rules-based feedback loop for one intake schema. It accepts statements one turn at a time. LangGraph orchestration and model-assisted extraction are future extensions. The sample intake is an internal draft. The inherited sources and litigation examples cover Italian law. Translated drafting templates retain their Italian jurisdiction, identifiers and citations. This localhost demo uses one lawyer workspace, temporary client invitations, and direct WebRTC. Production would require separate identities, matter-level authorization, retention controls and a remote call deployment with HTTPS and a relay.

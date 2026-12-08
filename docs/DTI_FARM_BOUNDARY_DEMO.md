# The moved fence · Judicex demo

**Eight minutes.** A farmer describes a boundary problem over a call. Judicex turns his spoken answers into a consultation draft while the lawyer checks what is missing and where each suggested value came from. The farmer never has to type his answers into a form.

Give both performers the [word-for-word actor script](DTI_FARM_BOUNDARY_SCRIPT.md). It includes the WhatsApp reveal and what to say when a caption or connection needs a second try.

## The case

Shivam Mall farms a plot in fictional **Jhalwapur village, Maharashtra**. He says a neighbour moved a fence inward. He first noticed it on **18 November 2026**. His papers identify his plot as **Gat number 42**. He wants someone to measure the field so he can understand where the boundary is. He has one sample handout and no measurement report.

The outcome on screen is a saved **lawyer-reviewed intake draft**. Treat the fence movement as Shivam's account. The handout helps confirm the parcel identifier. Establishing the boundary would require separate evidence. Maharashtra's official land-records portal lists record and measurement services such as 7/12 and e-Mojni. The demo uses a fictional handout and never opens a government application. [Maharashtra land-records portal](https://mahabhumi.gov.in/Mahabhumilink/)

## Set up before presenting

- From your checkout, follow the [DTI demo startup](DTI_DEMO.md#start-the-demo) and install the [English speech model](DTI_DEMO.md#optional-local-transcription) for live captions. Open [the local farm intake page](http://127.0.0.1:5051/intake?profile=land) as the lawyer and sign in with the password from your startup command.
- Use two Firefox windows on the same laptop, one regular for the lawyer and one private for Shivam, and wear headphones or mute playback on one side. For a laptop and phone, use your own [private Tailscale setup](DTI_DEMO.md#connect-a-phone-over-tailscale), then open the lawyer page on that HTTPS origin before creating the invitation. Two speakers make the story easier to follow.
- Keep [the fictional handout](../examples/dti_farm_boundary.txt) on the device playing Shivam. Keep the spoken lines below on a separate device or on paper.
- Select **Farm boundary dispute** in **Intake type**. Use **New matter** with the title **Shivam Mall — farm boundary dispute**, then select **Create matter**. Leave the optional client-name field blank so the audience can watch it fill from the conversation.
- Select **Create invitation**, then **Copy link**. Open the client link on the phone. Keep the invitation private. If you take a screenshot, crop out the address bar and the invitation field.
- Join with camera and mic on both screens, lawyer first. If you want the call to be voice-only on screen, turn off both cameras after joining and keep both microphones on. Use English and pause after each answer. The demo uses English speech recognition.
- Share the lawyer's screen. Keep the **Intake review** tab and bottom **Live transcript** in view. Show the phone once at the start so the audience sees the client has a call, upload controls, and captions.

## Live script

| Time | Lawyer | Farmer | Show on screen |
| --- | --- | --- | --- |
| 0:00–0:50 | “Shivam, tell me what happened in your own words. Is it okay if we transcribe this call so I can check my notes?” | “Yes.” | Both check consent under **Live transcript**. Wait for **Live transcription is on**. Point out that only the lawyer sees the draft. |
| 0:50–1:50 | “What is your full name, and which village is the field in?” | “My name is Shivam Mall. The village is Jhalwapur.” | **Client name** and **Village** populate after the caption arrives. Read one source statement under a field. |
| 1:50–2:40 | “What changed at the edge of your field?” | “My neighbour moved the fence into my field.” | **What changed** fills. Point out that this is the farmer's account. |
| 2:40–3:30 | “I see a question about the plot number. Do you remember what is printed on your papers?” | “I think it is Gat number 24.” | **Gat or survey number** can show 24 as a suggestion. Explain that you still need to check the paper. |
| 3:30–4:40 | “Could you share the note you have? Take a moment to read the number again.” | Uploads the fictional handout using **Share file with lawyer**, then says “The paper says Gat number 42.” | Show **Client uploads → Preview**. The form shows competing numbers when both were captured. Select **Use 42** after checking the handout, then select **Check** beside the parcel field. If the first number was missed, go straight to confirming 42. |
| 4:40–5:35 | “When did you first see that the boundary had changed?” | “I first noticed it on 18 November 2026.” | Give the caption a moment. Point out that the draft records when Shivam noticed the change. |
| 5:35–6:15 | “What would you like to happen next?” | “I want someone to measure the field.” | The requested outcome fills. Verify or correct any transcription errors. |
| 6:15–7:10 | In Copilot, ask “What parcel number does the handout show, and what evidence is still missing about the boundary?” | Waits on the phone. | Show Copilot reading the file, streaming the answer and linking to the source. Expect Gat 42 and a need to check the boundary evidence. Switch back to **Intake review**. |
| 7:10–8:00 | Select **End call**. Check the draft and add a note, then choose **Save reviewed draft to matter**. | Sees the consultation end. | Download the reviewed draft and briefly show the answers, transcript and source references. |

**Suggested lawyer note**

> Farmer reports that the fence was moved. The fictional handout lists Gat 42. The boundary location remains unconfirmed. Obtain the current land-record extract and any available boundary map or measurement record for review.

### If something goes wrong

- **Captions delayed** — pause for several seconds and wait for the line to appear. If a name or number is wrong, ask the farmer to repeat it as a whole sentence. The lawyer can correct the draft and keep the original statement visible.
- **Audio transcription unavailable** — expand **Share a statement manually**, check the statement consent box, and try **Record my answer**. If that also fails, paste the scripted line and select **Share statement**. Tell the audience you are using the text fallback.
- **Call drops** — select **Reconnect video**. The lawyer rejoins first, then the farmer uses the same client invitation. Uploaded files and shared statements remain in that room.
- **Copilot unavailable** — use the local intake suggestions and **Preview** the handout directly. You can still resolve the parcel number and save the draft. See [Copilot setup](DTI_DEMO.md#lawyer-copilot-and-uploads) to test with a model.
- **Wrong form** — return to the lawyer page, choose **Farm boundary dispute**, and create a new invitation. The intake type is set when the invitation is created.

**Opening line:** “Shivam can tell his story. He doesn't have to work out which boxes to fill.”

**Closing line:** “The lawyer has a draft linked to what Shivam said and what he shared, and can see exactly what still needs checking.”

## Review the walkthrough

Pull the latest `main` with `git switch main` and `git pull --ff-only origin main`. Read this guide through once, then run the script from a new matter and invitation.

- **Call and consent.** Confirm that both sides can hear each other. Verify captions stay off until both participants consent, then check speaker labels and caption accuracy on both screens.
- **Draft and questions.** Pause after Shivam gives his name and village. Check that the lawyer sees suggestions with source statements and that **Ask next** updates as answers arrive. Try withholding the date to see whether it stays empty and comes up as a follow-up.
- **Upload and correction.** Verify that the lawyer can preview and download the handout. Give 24 and then 42 in separate statements. Check that the competing values appear before the lawyer selects 42 against the handout. If speech recognition misses either number or captions “Gat” as “get,” ask the farmer to repeat the full sentence. Use typed statements if it still misses the word. Record what the caption showed and whether the typed statements surfaced both values. After choosing **Use 42**, select **Check** and verify that **Ask next** moves on to the next unanswered question. Select **Undo** to confirm the Gat question returns, then mark 42 **Checked** again.
- **Copilot.** Ask the scripted question and open its file citation. Check that it identifies Gat 42 and leaves the actual boundary unresolved. Record whether you tested with a model configured.
- **Reconnect and save.** If the video drops, use **Reconnect video** with the same invite and check that the upload and statements are still there. End the call and save the reviewed draft. Open the matter documents to check the upload and saved draft against the six scripted fields, transcript and lawyer's note. **Field size** and **How far the boundary moved** are not in the script, so they stay *Pending* and come last in **Ask next**. To try them, the farmer can add “My field is 2 acres” or “He moved the fence two feet into my field.”

For an automated desktop regression check, install the test extras and Firefox as described in [DTI demo checks](DTI_DEMO.md#rehearse-before-presenting), then run:

```bash
python -m scripts.rehearse_intake --profile land
```

The rehearsal uses two isolated Firefox contexts, simulated media and typed statements; it does not replace the live speech, phone or Copilot checks above. If video setup fails, rerun with `--text-only` for an explicitly reduced check that skips video and reconnect.

Use Codex or Antigravity in your checkout to trace a failing step or reproduce an issue. For example, give it this prompt.

> Read `docs/DTI_FARM_BOUNDARY_DEMO.md` and the linked startup instructions. Help me run the review checklist on my checkout. For each issue, record the steps, expected and observed results, and the relevant code. Keep browser and device results separate from automated checks.

Share the commit (`git rev-parse --short HEAD`), browser and device on both sides, the step you tested, and what you expected versus what happened. Include whether you used live audio or typed statements, whether a model was configured, and how often the issue reproduced. Hide invitation links and credentials in screenshots. If the walkthrough passes, report which steps and devices you verified.

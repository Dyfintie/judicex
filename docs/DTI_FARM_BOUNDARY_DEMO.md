# The moved fence · Judicex demo

**Eight minutes.** A farmer describes a boundary problem over a call. Judicex turns his spoken answers into a consultation draft while the lawyer checks what is missing and where each suggested value came from. The farmer never has to type his answers into a form.

## The case

Ramesh Patil farms a plot in fictional **Lotus village, Maharashtra**. He says a neighbour moved a fence inward. He first noticed it on **18 November 2026**. His papers identify his plot as **Gat number 42**. He wants someone to measure the field so he can understand where the boundary is. He has one sample handout and no measurement report.

The outcome on screen is a saved **lawyer-reviewed intake draft**. Treat the fence movement as Ramesh's account. The handout helps confirm the parcel identifier. Establishing the boundary would require separate evidence. Maharashtra's official land-records portal lists record and measurement services such as 7/12 and e-Mojni. The demo uses a fictional handout and never opens a government application. [Maharashtra land-records portal](https://mahabhumi.gov.in/Mahabhumilink/)

## Set up before presenting

- Use the laptop for the lawyer and a phone connected to the same Tailscale network for Ramesh. If presenting alone, use two separate Firefox windows, one private, and wear headphones to avoid feedback. Two speakers make the story easier to follow.
- Download [the fictional handout](../examples/dti_farm_boundary.txt) to the phone before the demo. Keep the spoken lines below on a separate device or on paper.
- Open the [lawyer demo over Tailscale](https://laptop.tail2224ad.ts.net:8444/intake?profile=land). For two windows on the same laptop, use the [local demo](http://localhost:5054/intake?profile=land). Sign in with the demo password `dti-demo-only` if prompted.
- Select **Farm boundary dispute** in **Intake type**. Use **New matter** with the title **Ramesh Patil — farm boundary dispute**. Leave the optional client-name field in the matter blank for the demonstration. The room's intake form starts empty.
- Select **Create invitation**, then **Copy link**. Open the client link on the phone. Keep the invitation private.
- Join with camera and mic on both screens, lawyer first. If you want the call to be voice-only on screen, turn off both cameras after joining and keep both microphones on. Use English and pause after each answer. The demo uses English speech recognition.
- Share the lawyer's screen. Keep the **Intake review** tab and bottom **Live transcript** in view. Show the phone once at the start so the audience sees the client has a call, upload controls, and captions.

## Live script

| Time | Lawyer | Farmer | Show on screen |
| --- | --- | --- | --- |
| 0:00–0:50 | “Ramesh, tell me what happened in your own words. Is it okay if we transcribe this call so I can check my notes?” | “Yes.” | Both check consent under **Live transcript**. Wait for **Live transcription is on**. Point out that only the lawyer sees the draft. |
| 0:50–1:50 | “What is your full name, and which village is the field in?” | “My name is Ramesh Patil. The village is Lotus.” | **Client name** and **Village** populate after the caption arrives. Read one source statement under a field. |
| 1:50–2:40 | “What changed at the edge of your field?” | “My neighbour moved the fence into my field.” | **What changed** fills. Point out that this is the farmer's account. |
| 2:40–3:30 | “I see a question about the plot number. Do you remember what is printed on your papers?” | “I think it is Gat number 24.” | **Gat or survey number** can show 24 as a suggestion. Explain that you still need to check the paper. |
| 3:30–4:40 | “Could you share the note you have? Take a moment to read the number again.” | Uploads the fictional handout using **Share file with lawyer**, then says “The paper says Gat number 42.” | Show **Client uploads → Preview**. The form shows competing numbers when both were captured. Select **Use 42** after checking the handout. If the first number was missed, go straight to confirming 42. |
| 4:40–5:35 | “When did you first see that the boundary had changed?” | “I first noticed it on 18 November 2026.” | Give the caption a moment. Point out that the draft records when Ramesh noticed the change. |
| 5:35–6:15 | “What would you like to happen next?” | “I want someone to measure the field.” | The requested outcome fills. Verify or correct any transcription errors. |
| 6:15–7:10 | In Copilot, ask “What parcel number does the handout show, and what evidence is still missing about the boundary?” | Waits on the phone. | Show Copilot reading the file, streaming the answer and linking to the source. Expect Gat 42 and a need to check the boundary evidence. Switch back to **Intake review**. |
| 7:10–8:00 | Select **End call**. Check the draft and add a note, then choose **Save reviewed draft to matter**. | Sees the consultation end. | Download the reviewed draft and briefly show the answers, transcript and source references. |

**Suggested lawyer note**

> Farmer reports that the fence was moved. The fictional handout lists Gat 42. The boundary location remains unconfirmed. Obtain the current land-record extract and any available boundary map or measurement record for review.

### If something goes wrong

- **Captions delayed** — pause for several seconds and wait for the line to appear. If a name or number is wrong, ask the farmer to repeat it as a whole sentence. The lawyer can correct the draft and keep the original statement visible.
- **Audio transcription unavailable** — expand **Share a statement manually**, check the statement consent box, and try **Record my answer**. If that also fails, paste the scripted line and select **Share statement**. Tell the audience you are using the text fallback.
- **Call drops** — select **Reconnect video**. The lawyer rejoins first, then the farmer uses the same client invitation. Uploaded files and shared statements remain in that room.
- **Copilot unavailable** — use the invoice-independent intake suggestions and **Preview** the handout directly. You can still resolve the parcel number and save the draft.
- **Wrong form** — return to the lawyer page, choose **Farm boundary dispute**, and create a new invitation. The intake type is set when the invitation is created.

**Opening line:** “Ramesh can tell his story. He doesn't have to work out which boxes to fill.”

**Closing line:** “The lawyer has a draft linked to what Ramesh said and what he shared, and can see exactly what still needs checking.”

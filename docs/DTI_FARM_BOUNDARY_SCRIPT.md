# The Moved Fence

**Actor script for a 9-minute Judicex demo**

**Lawyer** plays Advocate Varun Pandey. Sit at the laptop, keep **Intake review** and **Live transcript** visible, and share the lawyer screen with the audience.

**Farmer** plays Shivam Mall. Use the client screen on a phone or in a separate Firefox window. Keep the [fictional handout](../examples/dti_farm_boundary.txt) ready to upload. Keep the script somewhere you can read it without covering the call.

## Before going on stage

1. Start with a fresh matter titled **Shivam Mall — farm boundary dispute**. Leave its client name blank. Choose **Farm boundary dispute**, create the invitation and pass it privately to the farmer.
2. Check that the lawyer can see **End call & send to WhatsApp**. If the button is missing after the room opens, check the [server setup](DTI_DEMO.md#send-the-farm-draft-to-your-whatsapp). Have the lawyer's **Message yourself** chat ready on another screen or tab. Turn off message previews while screen sharing.
3. Check English transcription and audio before the rehearsal. Use headphones. The lawyer joins first, then the farmer. Read one sentence at a time, speak numbers clearly, and let the caption land before the next person speaks.

## 0:00–1:00 · Join and agree to captions

**Lawyer** — “Namaste, Mr. Mall. I'm Varun Pandey, the lawyer. Can you hear me clearly?”

**Farmer** — “Yes, I can hear you. I brought the paper, but I wasn't sure what to write in the form.”

**Lawyer** — “You can just tell me what happened. May we turn on captions so I can check the notes against your exact words? For this fictional rehearsal, I'll also send the intake draft and our transcript to my own WhatsApp at the end.”

**Farmer** — “Yes, that's fine.”

*Both actors select the consent checkbox under **Live transcript**. Wait for **Live transcription is on**. Show the audience both screens once. Return to the lawyer view for the rest of the call.*

## 1:00–2:00 · Name and village

**Lawyer** — “Let's start with your full name.”

**Farmer** — “My name is Shivam Mall.”

*Pause for the caption and **Client name**.*

**Lawyer** — “Which village is your field in?”

**Farmer** — “The village is Jhalwapur.”

*Pause for **Village**. The lawyer points to the caption and its source under the field. Leave the remaining fields visible.*

## 2:00–3:00 · The problem in the farmer's own words

**Lawyer** — “Tell me what changed at the edge of the field.”

**Farmer** — “My neighbour moved the fence into my field.”

**Lawyer** — “I’ll write down what you saw. Did you see the fence being moved, or did you come across it after it had changed?”

**Farmer** — “I saw the fence in a different place when I went to the field. I did not see anyone move it.”

*Show **What changed**. Explain to the audience that it records Shivam's account. The second answer adds context to the transcript.*

## 3:00–4:40 · The wrong number and the handout

**Lawyer** — “The draft still needs your plot number. Do you remember the Gat number on your paper?”

**Farmer** — “I think it is Gat number twenty-four.”

*Pause for **24** to appear. Keep the number unchecked.*

**Lawyer** — “Let's check the paper. Could you use **Share file with lawyer** to send the handout?”

*The farmer selects and shares `dti_farm_boundary.txt`. The lawyer opens **Client uploads** and selects **Preview**. Return to the form after checking the number.*

**Farmer** — “I can see it now. The paper says Gat number forty-two.”

**Lawyer** — “I see forty-two on the handout as well. I'll use forty-two for this draft.”

*Show the competing transcript values and select **Use 42**, then **Check** if you want to show the field's checked state. If speech recognition missed one number, ask for a repeat. In a text-fallback run, share the two sentences separately with digit values `24` and `42`.*

## 4:40–6:00 · Date and what Shivam wants

**Lawyer** — “When did you first notice the change?”

**Farmer** — “I first noticed it on 18 November 2026.”

*Pause for **First noticed on**. If the date is misheard, repeat it or correct the field, then read back what was entered.*

**Lawyer** — “What would you like to happen next?”

**Farmer** — “I want someone to measure the field.”

**Lawyer** — “Do you have a measurement report or map showing where the boundary was?”

**Farmer** — “No. This is the only paper I brought today.”

*Keep this last answer as transcript context. It explains why the exact boundary remains an open question.*

## 6:00–7:30 · Check the evidence and read back

*If Copilot is configured, open its tab and type “What Gat number does the handout show, and what evidence about the boundary do we still need?” Open the citation and compare it with the actual handout. Otherwise open the file preview directly.*

**Lawyer** — “I have Shivam Mall, Jhalwapur village, Gat 42, and 18 November 2026 as the day you noticed the fence had changed. You'd like someone to measure the field. Have I got that right?”

**Farmer** — “Yes, that's right.”

*In **Intake review**, correct any misheard values and enter the following under **Lawyer notes** before ending the call.*

> Shivam reports finding the fence in a different position and did not see it being moved. The fictional handout lists Gat 42. The boundary location remains unconfirmed. Request a current land-record extract and any available map or measurement record for review.

## 7:30–9:00 · End the call and reveal the WhatsApp document

**Lawyer** — “Thanks, Mr. Mall. I have enough for an intake draft. The actual boundary still needs checking. I'll end the call now.”

**Farmer** — “Thank you. It was easier to tell you what happened.”

*Wait for the farmer's last caption. Select **End call & send to WhatsApp** on the lawyer screen. The room finishes any remaining captions and shows the send status. Open your own chat and open `judicex-farm-intake.txt`. Show the first six fields, then scroll to the transcript and source references. Save the reviewed draft to the matter once you've checked it.*

| Field | Expected value |
| --- | --- |
| Client name | Shivam Mall |
| Village | Jhalwapur |
| Gat or survey number | 42 |
| What changed | Farmer reports that the neighbour moved the fence into the field |
| First noticed on | 18 November 2026 |
| What the farmer wants | Have the field measured |

**Lawyer to audience** — “Shivam only had to speak and share the handout. I have a draft with the form, our conversation, and what I used to resolve the conflicting plot number.”

*If the bridge cannot confirm the send, check your chat before taking another action. Continue with **Save reviewed draft to matter** and **Download reviewed draft** so the audience can see the same details in Judicex. For caption or video problems, follow the [walkthrough fallback steps](DTI_FARM_BOUNDARY_DEMO.md#if-something-goes-wrong).*

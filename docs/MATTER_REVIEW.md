# Matter review tools

Open the matter dashboard and choose **Open matter review tools**, or visit `/matter-review`. Select a matter at the top. Its sources and review decisions are scoped to that matter.

## Rehearsal

1. In **Northstar showcase**, create a fictional matter. Each click creates a separate labeled matter; existing matters are not modified.
2. In **Timeline**, review extracted dates and save an event. Edit or delete it and open its source.
3. In **Evidence map**, inspect the conflicting payment statements. Add a claim, choose its relationship and document, and paste an exact quote. Missing evidence needs no source.
4. In **Citation explorer**, open the fictional guidance (explicitly not legal authority) or an imported source, select a draft, quote a passage and explain its relevance.
5. In **Draft review**, load a draft, save a proposed revision, review the line comparison, choose which proposed lines to keep, and approve or reject. Download approved text. Decisions cannot be overwritten.
6. In **What changed?**, inspect source changes and mark the displayed snapshot reviewed. Later changes appear in the next brief.
7. In **Deadline radar**, inspect a date's source and confirm the title, date and reviewer before adding it to the timeline. These are date candidates, not calculated statutory deadlines.
8. In **Client follow-up**, edit the checklist generated from missing evidence, approve it and copy the saved message. Sending is manual.
9. In **Health check**, inspect conflicts, unsupported claims, missing fields and draft-review gaps. These checks do not establish legal completeness.
10. In **Voice evidence**, upload audio, correct timestamped segments, and save a reviewed transcript. It becomes a source document; matching extracted facts carry segment timestamps. A typed fallback has no invented timestamps.

## Voice setup and limits

The voice upload uses the existing local `speech_model()` adapter. Install the intake optional dependencies and pre-download the model configured by `JUDICEX_INTAKE_WHISPER_MODEL` (default `small.en`). Models load locally; the review feature does not download or call a hosted transcription service. Audio is limited to 20 MB and stored in `review_audio` beside the database. Back up that directory together with the database; deleting a matter does not currently erase its audio files from disk.

Review names are self-reported under the existing local-password authentication. They are not verified accounts or digital signatures. Draft comparison is by line position; larger rearrangements should be reviewed as a complete revision. Source links and quoted text are checked on save. The health report detects removed or changed evidence quotes.

## Verification

`python -m unittest discover -s tests -p test_matter_review.py -v`

The API suite covers source isolation, invalid inputs, persistence, immutable decisions, checkpoint changes, repeated deadline confirmation, citation quotes, voice review with a controlled speech adapter, unavailable-model handling, and authentication. Browser checks use fictional matters and mocked speech only; actual model accuracy depends on the installed local model and recording.

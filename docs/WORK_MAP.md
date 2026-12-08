# Judicex contribution map

[Open the clickable diagram](diagrams/judicex-work-map.svg)

GitHub status verified 8 December 2026. Open means implemented and submitted, not merged. Earlier closed Neo-Brutalist proposals are excluded from delivered work.

```mermaid
flowchart TB
  root["Shubham · Judicex contributions"]
  subgraph segment0["English & intake quality"]
    s0["English & intake quality"]
    s0 --> n0_0["#1 English intake demo<br/>#12 Full parcel numbers<br/>#13 Pending source statements"]
    s0 --> n0_3["#14 Linux test command<br/>#15 Invite-aware uploads<br/>#16 Transcript citation navigation"]
    s0 --> n0_6["#17 Workspace English copy<br/>#18 Export & OCR text<br/>#19 Upload & PDF labels"]
    s0 --> n0_9["#20 Draft warnings & citations<br/>#21 Source import descriptions<br/>#22 Source-check warnings"]
  end
  root --> s0
  subgraph segment1["Themes, UI & motion"]
    s1["Themes, UI & motion"]
    s1 --> n1_0["#30 Persistent theme selector<br/>#31 Classic + nine theme cards<br/>#34 Accessible UI animations"]
    s1 --> n1_3["#35 Smooth transitions<br/>#36 Remove heading banner<br/>#47 Earlier composer border proposal"]
    s1 --> n1_6["#58 Editorial review design<br/>#59 Theme-aware composer border<br/>#60 Wordmark hover polish"]
    s1 --> n1_9["#61 Review link + shared theme"]
  end
  root --> s1
  subgraph segment2["Chat architecture & reliability"]
    s2["Chat architecture & reliability"]
    s2 --> n2_0["#23 Hide empty chat sessions<br/>#37 Recent conversation cache<br/>#38 Optimistic sends & retries"]
    s2 --> n2_3["#39 Paginated message history<br/>#40 Cross-tab cache invalidation<br/>#41 Provider cache hints & usage"]
    s2 --> n2_6["#42 Retry / logout race checks<br/>#70 Draft & workspace recovery"]
  end
  root --> s2
  subgraph segment3["Matter review & evidence"]
    s3["Matter review & evidence"]
    s3 --> n3_0["#48 Source-linked timeline<br/>#49 Claim / evidence map<br/>#50 Citation explorer"]
    s3 --> n3_3["#51 Draft diff & approvals<br/>#52 What changed? brief<br/>#53 Deadline candidate review"]
    s3 --> n3_6["#54 Client follow-up builder<br/>#55 Matter health checks<br/>#56 Voice evidence & timestamps"]
    s3 --> n3_9["#64 Split-screen evidence reader<br/>#67 Document version comparison"]
  end
  root --> s3
  subgraph segment4["Productivity & navigation"]
    s4["Productivity & navigation"]
    s4 --> n4_0["#63 Ctrl+K command palette<br/>#65 Timeline / notebook undo<br/>#66 Source-linked notebook"]
    s4 --> n4_3["#68 Review inbox<br/>#69 Resume-work home<br/>#71 Print / save PDF case brief"]
  end
  root --> s4
  subgraph segment5["Demo, showcase & rehearsal"]
    s5["Demo, showcase & rehearsal"]
    s5 --> n5_0["#57 Fictional matter demo<br/>#72 Mira Sen populated profile<br/>#73 Guided presentation + QA"]
  end
  root --> s5
```

## Feature PRs and status

### English & intake quality

- [#1: DTI task 2: Finish English copy for the intake demo](https://github.com/Dyfintie/judicex/pull/1) — merged
- [#12: Preserve full parcel numbers in farm intake suggestions](https://github.com/Dyfintie/judicex/pull/12) — merged
- [#13: Keep source statements when a lawyer leaves a suggestion pending](https://github.com/Dyfintie/judicex/pull/13) — merged
- [#14: Make the documented test command runnable on Linux](https://github.com/Dyfintie/judicex/pull/14) — merged
- [#15: Disable uploads when the client opens intake without an invitation](https://github.com/Dyfintie/judicex/pull/15) — merged
- [#16: Reveal Copilot transcript citations without losing the consultation URL](https://github.com/Dyfintie/judicex/pull/16) — merged
- [#17: Translate workspace controls, status messages and activity labels](https://github.com/Dyfintie/judicex/pull/17) — merged
- [#18: Translate export text and OCR feedback](https://github.com/Dyfintie/judicex/pull/18) — merged
- [#19: Translate file upload descriptions and PDF page markers](https://github.com/Dyfintie/judicex/pull/19) — merged
- [#20: Translate drafting warnings and the statutory citations heading](https://github.com/Dyfintie/judicex/pull/20) — merged
- [#21: Translate source collection descriptions and import feedback](https://github.com/Dyfintie/judicex/pull/21) — merged
- [#22: Translate warnings from legal source checks](https://github.com/Dyfintie/judicex/pull/22) — merged

### Themes, UI & motion

- [#30: Add persistent workspace theme selector with Classic default and daisyUI palettes](https://github.com/Dyfintie/judicex/pull/30) — merged
- [#31: Add theme palette cards with Classic default and nine themes](https://github.com/Dyfintie/judicex/pull/31) — merged
- [#34: Add accessible workspace animations and interaction feedback](https://github.com/Dyfintie/judicex/pull/34) — merged
- [#35: Smooth workspace transitions using Animate UI motion guidance](https://github.com/Dyfintie/judicex/pull/35) — merged
- [#36: Remove chat heading background while preserving Judicex text](https://github.com/Dyfintie/judicex/pull/36) — merged
- [#47: Remove chat composer outline and outer border](https://github.com/Dyfintie/judicex/pull/47) — merged
- [#58: Design: editorial case-file layout for matter review](https://github.com/Dyfintie/judicex/pull/58) — merged
- [#59: Fix: theme-aware chat border without nested focus outlines](https://github.com/Dyfintie/judicex/pull/59) — merged
- [#60: Fix: subtle theme-aware hover for sidebar wordmark](https://github.com/Dyfintie/judicex/pull/60) — merged
- [#61: Add sidebar matter review access and match workspace theme](https://github.com/Dyfintie/judicex/pull/61) — merged

### Chat architecture & reliability

- [#23: Keep empty new chats out of history](https://github.com/Dyfintie/judicex/pull/23) — merged
- [#37: Cache recent conversations for instant chat switching](https://github.com/Dyfintie/judicex/pull/37) — merged
- [#38: Make chat sends optimistic and safely retryable](https://github.com/Dyfintie/judicex/pull/38) — merged
- [#39: Load recent chat messages first and paginate older history](https://github.com/Dyfintie/judicex/pull/39) — merged
- [#40: Invalidate chat caches across edits, deletion, logout, and tabs](https://github.com/Dyfintie/judicex/pull/40) — merged
- [#41: Add provider-aware OpenAI prompt-cache hints and usage capture](https://github.com/Dyfintie/judicex/pull/41) — merged
- [#42: Verify chat caching and harden session retry and logout races](https://github.com/Dyfintie/judicex/pull/42) — merged
- [#70: Recover chat drafts and matter review context](https://github.com/Dyfintie/judicex/pull/70) — merged

### Matter review & evidence

- [#48: Add editable source-linked matter timeline](https://github.com/Dyfintie/judicex/pull/48) — merged
- [#49: Add source-linked claim and evidence map](https://github.com/Dyfintie/judicex/pull/49) — merged
- [#50: Add legal citation explorer with source passages and draft rationale](https://github.com/Dyfintie/judicex/pull/50) — merged
- [#51: Add draft revision comparison and recorded review decisions](https://github.com/Dyfintie/judicex/pull/51) — merged
- [#52: Add matter change brief with reviewed snapshots](https://github.com/Dyfintie/judicex/pull/52) — merged
- [#53: Add deadline candidate review and explicit lawyer confirmation](https://github.com/Dyfintie/judicex/pull/53) — merged
- [#54: Add reviewed client follow-up checklist builder](https://github.com/Dyfintie/judicex/pull/54) — merged
- [#55: Add actionable matter health and review checks](https://github.com/Dyfintie/judicex/pull/55) — merged
- [#56: Add voice-note transcription review and timestamped evidence](https://github.com/Dyfintie/judicex/pull/56) — merged
- [#64: Add split-screen draft and evidence reading](https://github.com/Dyfintie/judicex/pull/64) — merged
- [#67: Compare document versions with highlighted text changes](https://github.com/Dyfintie/judicex/pull/67) — merged

### Productivity & navigation

- [#63: Add a keyboard command palette for workspace navigation](https://github.com/Dyfintie/judicex/pull/63) — merged
- [#65: Add persistent conflict-aware review undo](https://github.com/Dyfintie/judicex/pull/65) — merged
- [#66: Add source-linked matter notebooks](https://github.com/Dyfintie/judicex/pull/66) — merged
- [#68: Bring pending reviews into a matter-aware inbox](https://github.com/Dyfintie/judicex/pull/68) — merged
- [#69: Add a resume-work home screen](https://github.com/Dyfintie/judicex/pull/69) — merged
- [#71: Add a printable case brief with PDF save flow](https://github.com/Dyfintie/judicex/pull/71) — merged

### Demo, showcase & rehearsal

- [#57: Add fictional demo mode for the matter review workflow](https://github.com/Dyfintie/judicex/pull/57) — merged
- [#72: Populate a fictional Mira Sen showcase profile](https://github.com/Dyfintie/judicex/pull/72) — merged
- [#73: Add guided presentation mode and validate productivity showcase](https://github.com/Dyfintie/judicex/pull/73) — merged

### Closed experiments

Neo-Brutalist proposals #24, #25, #27, #28, and #29 are closed; do not present these as shipped features.

## Showcase

Open `/workspace-home`, choose **Demo showcase**, then **Load Mira Sen showcase** and **Start walkthrough**. The profile is fictional local sample data, not a separate login account.

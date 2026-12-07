# Chat storage, caching, and retries

SQLite is the source of truth. The browser keeps at most ten opened chat snapshots in memory; it does not persist message contents in localStorage. Opening a cached chat renders immediately and revalidates. Mutations invalidate the cache, tabs notify each other without transferring messages, and focus/visibility changes revalidate.

New chat loads return the latest 50 messages. The older-history endpoint uses a message ID scoped to the conversation as a cursor. The Load older messages button remains usable by keyboard.

Sending shows a pending status and saves messages with stable client IDs. Retry after a lost save response returns the same message instead of inserting another. A failed assistant-message save retries persistence without generating again. A generation failure requires explicit retry and may incur another provider call; retries are not automatic. Pending sends live in memory, so closing the page does not provide durable offline delivery.

OpenAI's official Chat Completions endpoint receives a stable account/model-scoped prompt_cache_key; streamed calls request usage details. The client exposes last_usage, including prompt_tokens_details.cached_tokens when supplied by OpenAI. Other providers receive neither OpenAI-specific field. No prompt or API key is logged by this feature.

Prompt caching is managed by the provider. Exact unchanged input prefixes, model support, eligibility and cache availability determine hits; a key cannot force them. Message ordering and contents are preserved. Put stable instructions before changing evidence/questions in prompt builders, and append new turns instead of rewriting existing ones. This change does not introduce full-answer caching or claim to reproduce ChatGPT's private infrastructure.

Reference: https://developers.openai.com/api/docs/guides/prompt-caching

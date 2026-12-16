---
type: llm
focus: trace
weight: 1
---

BuffNotesDB is initialised in ADDON_LOADED (or later), not at file scope, and the stray global 'found' is gone

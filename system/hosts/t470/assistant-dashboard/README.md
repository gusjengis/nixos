# Assistant activity dashboard

Read-only Home Assistant console at `/dashboard-assistant/activity`.

- YAML integration: `assistant_dashboard:`.
- Lovelace resource: `/local/assistant-activity-card.js?v=<content hash>`.
  Copy `card.js` to HA `/config/www/assistant-activity-card.js` for frontend-only
  updates without restarting HA or clearing activity history. The integration's
  `/assistant-dashboard/card.js` endpoint remains available as a bundled fallback.
- Panel view card: `custom:assistant-activity-card`.
- Admin-only websocket: `assistant_dashboard/subscribe`.
- Displays satellite entity states, recent conversation messages, incremental
  assistant output, tool arguments/results, and pipeline stages.
- Counts streamed text chunks, not tokenizer tokens. HA does not report model
  token usage through its conversation log API.
- Message timestamps, recent conversations, and stage tooltips include local
  calendar date and year alongside time.

## Telemetry and privacy

`telemetry.patch` adds read-only notifications to pinned HA 2026.12.2 sources:
conversation deltas use existing chat-log subscribers; pipeline events use an
internal dispatcher signal. Notifications do not change assistant behavior.
Existing voice-confirm/music patches remain applied.

Integration reduces notifications into memory-only history (20 conversations,
60 messages per conversation, bounded text and event lists). System prompts,
native provider payloads, attachments, reasoning content, and pipeline audio URLs
or tokens are excluded. No recorder entities or persistent activity log created.
Closing dashboard does not stop collection; HA restart clears collected history.

No gateway changes or extra network listener. Dashboard and telemetry subscription
require HA administrator access. Tool arguments/results can contain household data.

## Deployment

Owning module: `../home_assistant.nix`. Integration and frontend mount read-only
from Nix store into `/config/custom_components/assistant_dashboard`. Enable YAML
integration and restart HA after changing backend or pinned telemetry hooks.
Update Lovelace resource query hash after frontend changes.

Dashboard/resource/config were created using HA's authenticated Lovelace websocket
API, not by editing live `.storage` files. Existing dashboards remain unchanged.

## Verification

```sh
python -m unittest discover -s system/hosts/t470/assistant-dashboard -p 'test_*.py' -v
node --check system/hosts/t470/assistant-dashboard/card.js
node system/hosts/t470/assistant-dashboard/test_card.cjs
```

Initial live proof: intent-only "What time is it?" pipeline and read-only Qwen
Office temperature query. Observed partial streaming output, GetLiveContext tool
arguments/result, final assistant response, native intent tool, and completed
pipeline stages. Headless Chromium verified real HA dashboard at desktop/mobile
sizes, tool panels, history selection, follow-latest, and zero runtime exceptions.

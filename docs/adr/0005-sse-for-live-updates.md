# 0005: Push live state over Server-Sent Events

**Status:** accepted

## Context
The UI must show an injected fault within 2 seconds. Options: client polling, WebSocket, SSE.

## Decision
`GET /stream` sends the full snapshot as an SSE `state` event every validation cycle
(~4 per second). Commands (faults, scenarios) stay plain REST.

## Consequences
- Data only flows server -> browser, which is exactly SSE's shape. The browser's built-in
  `EventSource` reconnects by itself, with no client library.
- Full snapshots (a few KB for six devices) avoid diff/patch logic. This would not scale to
  thousands of devices without deltas.
- The browser connects to the API directly rather than through a Next.js proxy, because
  proxies often buffer SSE.

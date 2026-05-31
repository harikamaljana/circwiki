from fastapi import WebSocket


class ConnectionManager:
    def __init__(self):
        self._subscriptions: dict[str, set[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, match_id: str) -> None:
        await websocket.accept()
        self._subscriptions.setdefault(match_id, set()).add(websocket)

    def disconnect(self, websocket: WebSocket, match_id: str) -> None:
        subs = self._subscriptions.get(match_id, set())
        subs.discard(websocket)
        if not subs:
            self._subscriptions.pop(match_id, None)

    async def broadcast(self, match_id: str, message: dict) -> None:
        subscribers = self._subscriptions.get(match_id, set()).copy()
        for ws in subscribers:
            try:
                await ws.send_json(message)
            except Exception:
                self.disconnect(ws, match_id)


manager = ConnectionManager()

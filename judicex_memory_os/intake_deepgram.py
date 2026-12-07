"""Server-side Deepgram connection for one consenting speaker."""

import json
from threading import Thread
from time import monotonic
from urllib.parse import urlencode


class DeepgramStream:
    def __init__(self, api_key, rate, on_result, on_close):
        from websockets.sync.client import connect

        params = urlencode({
            "model": "nova-3", "language": "en", "encoding": "linear16",
            "sample_rate": rate, "channels": 1, "interim_results": "true",
            "smart_format": "true", "endpointing": 250,
        })
        self.socket = connect(
            f"wss://api.deepgram.com/v1/listen?{params}",
            additional_headers={"Authorization": f"Token {api_key}"},
            open_timeout=4, close_timeout=1,
        )
        self.rate = rate
        self.last_audio = monotonic()
        self.reader = Thread(target=self._read, args=(on_result, on_close), daemon=True)

    def start(self):
        self.reader.start()

    def _read(self, on_result, on_close):
        try:
            while True:
                try:
                    message = json.loads(self.socket.recv(timeout=5))
                except TimeoutError:
                    # A quiet speaker can keep sending silence without receiving results.
                    if monotonic() - self.last_audio < 12:
                        continue
                    break
                if message.get("type") == "Results":
                    alternatives = message.get("channel", {}).get("alternatives", [])
                    if alternatives:
                        on_result(alternatives[0].get("transcript", "").strip()[:1200], message.get("is_final") is True)
        except Exception:
            # Connection failures switch the room to local captions. Never log provider payloads.
            pass
        finally:
            self.socket.close()
            on_close()

    def send(self, pcm):
        self.socket.send(pcm)
        self.last_audio = monotonic()

    def close(self):
        self.socket.close()

    def finish(self):
        try:
            self.socket.send('{"type":"CloseStream"}')
        except Exception:
            self.close()

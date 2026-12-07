"""Server-side Deepgram connection for one consenting speaker."""

import json
import os
from threading import Event, Thread
from time import monotonic
from urllib.parse import urlencode


class DeepgramStream:
    def __init__(self, api_key, rate, on_result, on_close):
        from websockets.sync.client import connect

        language = os.getenv("JUDICEX_DEEPGRAM_LANGUAGE", "").strip() or "multi"
        options = {
            "model": "nova-3", "language": language, "encoding": "linear16",
            "sample_rate": rate, "channels": 1, "interim_results": "true",
            "smart_format": "true", "endpointing": 450,
        }
        if language == "multi":
            options["language_hint"] = ["en", "hi"]
        params = urlencode(options, doseq=True)
        self.socket = connect(
            f"wss://api.deepgram.com/v1/listen?{params}",
            additional_headers={"Authorization": f"Token {api_key}"},
            open_timeout=4, close_timeout=1,
        )
        self.rate = rate
        self.last_audio = monotonic()
        self.finalized = Event()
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
                        on_result(alternatives[0].get("transcript", "").strip(), message.get("is_final") is True)
                    if message.get("from_finalize"):
                        self.finalized.set()
        except Exception:
            # Connection failures switch the room to local captions. Never log provider payloads.
            pass
        finally:
            self.finalized.set()
            self.socket.close()
            on_close()

    def send(self, pcm):
        self.socket.send(pcm)
        self.last_audio = monotonic()

    def close(self):
        self.socket.close()

    def finalize(self):
        self.finalized.clear()
        self.socket.send('{"type":"Finalize"}')
        return self.finalized

    def finish(self):
        try:
            self.socket.send('{"type":"CloseStream"}')
        except Exception:
            self.close()

"""ARIS eyes: the vision model, called so that nothing ever has to wait long for it.

- ask(): every vision model gets a chance at almost the same time and the first good answer wins, inside
  one short deadline (config operator.vision_wait_s, 20 s) instead of 75 s per model.
- watch(): while the blind tools (hands.py) are already working, keeps calling the vision model again in the
  background with a tiny made-up picture, so ARIS knows whether it can switch over. The real screen is not
  sent until the switch happens.
"""
import base64
import queue
import re
import threading
import time
import urllib.error

from screen import png_bytes

# a plain grey square: enough to find out if image requests get through
TINY = "data:image/png;base64," + base64.b64encode(png_bytes(bytes([128]) * (64 * 64 * 3), 64, 64)).decode()


class VisionDown(RuntimeError):
    pass


def plain(errors):
    """One sentence the owner can read, from whatever the models said."""
    text = " ".join(errors).lower()
    if "safety screening" in text:
        return "NVIDIA's image checking is down right now, so its models can't look at the screen."
    if "429" in text:
        return "NVIDIA's request limit is used up for the moment, so its models can't look at the screen."
    if "401" in text or "403" in text:
        return "NVIDIA didn't accept the key for its image models."
    return "NVIDIA's image models aren't answering right now."


class Eyes:
    def __init__(self, cloud, limit=20, stagger=3, retry=20, local=None):
        """local(messages) -> text: used instead of NVIDIA when a local vision model is set."""
        self.cloud, self.limit, self.stagger, self.retry, self.local = cloud, limit, stagger, retry, local
        self.up, self.again, self.why = threading.Event(), threading.Event(), ""

    def models(self):
        """Only models meant for pictures: the general backups can't see and would just waste the wait."""
        names = self.cloud.c["roles"].get("vision") or []
        return [m for m in self.cloud.wanted("vision") if any(n in m for n in names)][:3]

    def ask(self, messages, limit=None, max_tokens=4096):
        if self.local:
            return self.local(messages)
        if not self.cloud.active:
            raise VisionDown("NVIDIA models are turned off, and no local vision model is set.")
        limit = limit or self.limit
        out, stop, errors, end = queue.Queue(), threading.Event(), [], time.time() + limit
        try:
            models = self.models()
        except Exception as e:
            raise VisionDown(plain([str(e)]))
        if not models:
            raise VisionDown("NVIDIA doesn't list any model that can see right now.")

        def one(model):
            text = ""
            try:
                self.cloud.wait_turn()
                if stop.is_set():
                    return
                for d in self.cloud.sse({"model": model, "messages": messages, "temperature": 0.2, "max_tokens": max_tokens}, None, limit):
                    if stop.is_set():
                        return
                    if d.get("choices"):
                        text += (d["choices"][0].get("delta") or {}).get("content") or ""
                text = re.sub(r"<think>.*?(</think>|$)", "", text, flags=re.S).strip()
                out.put((True, text) if text else (False, f"{model}: empty answer"))
            except urllib.error.HTTPError as e:
                try:
                    body = e.read()[:300].decode("utf-8", "replace")
                except Exception:
                    body = ""
                out.put((False, f"{model}: error {e.code} {body}"))
            except Exception as e:
                out.put((False, f"{model}: {e}"))

        started, last = 0, 0.0
        try:
            while time.time() < end:
                # the next model starts when the ones before failed, or haven't answered after a few seconds
                if started < len(models) and (len(errors) >= started or time.time() - last >= self.stagger):
                    threading.Thread(target=one, args=(models[started],), daemon=True).start()
                    started, last = started + 1, time.time()
                try:
                    ok, text = out.get(timeout=0.1)
                except queue.Empty:
                    continue
                if ok:
                    self.up.set()
                    return text
                errors.append(text)
                if len(errors) == len(models):
                    break
        finally:
            stop.set()
        self.up.clear()
        self.why = plain(errors)
        raise VisionDown(self.why)

    def ready(self, wait, stop=None):
        """Is vision up? If not, calls it again right now and waits for that answer, `wait` seconds at most."""
        if self.why:  # the last try failed; if there is no answer yet, the first try is still running
            self.why = ""
            self.again.set()
        end = time.time() + wait
        while not self.up.is_set() and not self.why and time.time() < end and not (stop and stop.is_set()):
            time.sleep(0.05)
        return self.up.is_set()

    def watch(self, stop):
        """Starts trying in the background until vision answers or `stop` is set. Returns at once."""
        def go():
            msg = [{"role": "user", "content": [{"type": "text", "text": "Reply with the word ok."},
                                                {"type": "image_url", "image_url": {"url": TINY}}]}]
            while not stop.is_set():
                try:
                    self.ask(msg, max_tokens=512)
                    return
                except Exception as e:
                    self.why = str(e)
                self.again.wait(self.retry)
                self.again.clear()
        self.up.clear()
        threading.Thread(target=go, daemon=True).start()

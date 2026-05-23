import sys
import time
import threading

class Spinner:
    """
    A thread-safe context manager that displays a smooth, premium
    terminal loading animation (spinner) in a background daemon thread.
    Uses ASCII chars to prevent encoding issues on Windows consoles.
    """
    def __init__(self, message="Thinking..."):
        self.message = message
        self.spinner_chars = ["|", "/", "-", "\\"]
        self.stop_running = threading.Event()
        self.thread = None

    def _spin(self):
        idx = 0
        while not self.stop_running.is_set():
            try:
                sys.stdout.write(f"\r  {self.spinner_chars[idx]} {self.message}")
                sys.stdout.flush()
            except Exception:
                pass
            idx = (idx + 1) % len(self.spinner_chars)
            time.sleep(0.1)
        # Clean up the line when the context exits
        line_len = len(self.message) + 10
        try:
            sys.stdout.write("\r" + " " * line_len + "\r")
            sys.stdout.flush()
        except Exception:
            pass

    def __enter__(self):
        self.stop_running.clear()
        self.thread = threading.Thread(target=self._spin, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop_running.set()
        if self.thread:
            self.thread.join()

"""USB endoscope access through OpenCV. The camera is independent of the Arduino."""
import sys
import threading

import cv2

# DirectShow opens USB cameras faster and more reliably on Windows
_BACKEND = cv2.CAP_DSHOW if sys.platform.startswith("win") else cv2.CAP_ANY


class Camera:
    def __init__(self, index=0):
        self.index = index
        self.cap = None
        self.lock = threading.Lock()

    @property
    def is_open(self):
        return bool(self.cap and self.cap.isOpened())

    def detect(self, max_index=5):
        """Probe camera indices 0..max_index-1 and return the ones that deliver a frame.

        The camera that is currently open is reported without being reopened.
        """
        found = []
        for i in range(max_index):
            if self.is_open and i == self.index:
                found.append(i)
                continue
            cap = cv2.VideoCapture(i, _BACKEND)
            try:
                if cap.isOpened() and cap.read()[0]:
                    found.append(i)
            finally:
                cap.release()
        return found

    def open(self, index=None):
        with self.lock:
            if index is not None and index != self.index:
                self._release()
                self.index = index
            if self.is_open:
                return True
            self.cap = cv2.VideoCapture(self.index, _BACKEND)
            return self.is_open

    def close(self):
        with self.lock:
            self._release()

    def _release(self):
        if self.cap:
            self.cap.release()
        self.cap = None

    def jpeg(self):
        with self.lock:
            if not self.is_open:
                return None
            ok, frame = self.cap.read()
            if not ok:
                return None
            ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            return buf.tobytes() if ok else None

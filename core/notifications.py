# core/notifications.py
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass
from django.core.mail import send_mail

logger = logging.getLogger(__name__)


@dataclass
class EmailJob:
    subject: str
    message: str
    recipient_email: str
    from_email: str = "noreply@sporticks.edu"
    attempts: int = 0
    max_retries: int = 3


class NotificationQueueWorker:
    """
    OS + DSA: Thread-safe FIFO queue (collections.deque) synchronized by a
    Mutex (threading.Lock) with a background Consumer daemon thread.
    Releases the mutex before I/O (send_mail) to prevent lock contention/deadlocks.
    """
    def __init__(self):
        self._queue = deque()
        self._mutex = threading.Lock()
        self._has_items = threading.Condition(self._mutex)
        self._worker_started = False

    def _ensure_worker_running(self):
        if not self._worker_started:
            worker = threading.Thread(target=self._consume_loop, daemon=True, name="NotificationConsumer")
            worker.start()
            self._worker_started = True

    def enqueue_email(self, *, subject: str, message: str, recipient_email: str):
        """Producer entry point: O(1) enqueue inside mutex critical section."""
        job = EmailJob(
            subject=subject,
            message=message,
            recipient_email=recipient_email,
        )
        with self._has_items:
            self._ensure_worker_running()
            self._queue.append(job)
            self._has_items.notify()

    def _consume_loop(self):
        """Consumer loop: dequeues one job under mutex, sends outside mutex."""
        while True:
            with self._has_items:
                while not self._queue:
                    self._has_items.wait()
                job = self._queue.popleft()  # O(1) FIFO dequeue

            # Critical section exited BEFORE slow network/email I/O
            self._deliver_with_retry(job)

    def _deliver_with_retry(self, job: EmailJob):
        while job.attempts < job.max_retries:
            job.attempts += 1
            try:
                send_mail(
                    subject=job.subject,
                    message=job.message,
                    from_email=job.from_email,
                    recipient_list=[job.recipient_email],
                    fail_silently=False,
                )
                return
            except Exception as exc:
                logger.warning(
                    "Email delivery attempt %d/%d failed for %s: %s",
                    job.attempts, job.max_retries, job.recipient_email, exc
                )
                if job.attempts < job.max_retries:
                    time.sleep(0.5 * job.attempts)

        logger.error("Terminal email failure after %d attempts for %s", job.max_retries, job.recipient_email)


# Singleton in-process notification queue
notification_worker = NotificationQueueWorker()
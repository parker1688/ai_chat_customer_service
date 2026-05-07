import threading
from collections import deque


class ConversationQueue:

    def __init__(self):

        self.queue = deque()
        self.lock = threading.Lock()

    def push(self, conversation_id):

        with self.lock:

            if conversation_id not in self.queue:
                self.queue.append(conversation_id)

    def pop(self):

        with self.lock:

            if not self.queue:
                return None

            return self.queue.popleft()

    def size(self):

        with self.lock:
            return len(self.queue)


conversation_queue = ConversationQueue()
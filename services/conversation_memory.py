class ConversationMemory:

    def __init__(self):

        self.memory = {}

    def add(self, conversation_id, role, content):

        if conversation_id not in self.memory:
            self.memory[conversation_id] = []

        self.memory[conversation_id].append({
            "role": role,
            "content": content
        })

        # 只保留最近10条
        self.memory[conversation_id] = self.memory[conversation_id][-10:]


    def get(self, conversation_id):

        return self.memory.get(conversation_id, [])
        

conversation_memory = ConversationMemory()
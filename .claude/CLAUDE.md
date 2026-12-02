# react-native-discovery
What type of app are you building: Bot agent
Language and tech stack: Python
Who are the target users: Business users
Data storage: PostgreSQL (pgvector for agent memory/embeddings)
Any constraints: (not specified)

# AI strategy
Use Haiku for simple tasks; Sonnet for main dev; Opus for complex arch or if Sonnet fails 2x.
Keep context low: Grep before Read, targeted reads only.

# Rules
Concise responses. No overengineering. No unrequested extras.
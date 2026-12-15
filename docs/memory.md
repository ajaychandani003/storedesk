# StoreDesk Memory Architecture and Privacy

## 1. Overview

StoreDesk uses Amazon Bedrock AgentCore Memory to maintain conversational context and remember useful customer information across conversations.

The implementation supports two types of memory:

- **Short-term memory:** Recent conversation events for the current customer and session.
- **Long-term memory:** Extracted conversation summaries and customer preferences that can be retrieved in future sessions.

The purpose is to provide more consistent, personalized customer support without requiring customers to repeat information.

## 2. Memory Configuration

The AgentCore Memory resource is configured with two strategies:

| Strategy | Purpose | Namespace |
|---|---|---|
| SUMMARIZATION | Extracts and stores useful conversation summaries. | `/summaries/{actorId}/{sessionId}` |
| USER_PREFERENCE | Extracts and stores customer preferences. | `/users/{actorId}/preferences` |

The memory resource ID is stored in the application configuration.

The configured event expiry duration is 30 days.

## 3. What We Store

### Short-term memory

StoreDesk writes both user and assistant messages as conversation events after each turn.

Each event is associated with:

- Actor ID: A SHA-256 hash derived from the customer's normalized email address.
- Session ID: The AgentCore Runtime session ID.
- Messages: The user's message and the assistant's response.

At the beginning of a request, the application retrieves the most recent 10 events to provide conversational context.

### Long-term memory

AgentCore Memory extracts useful information through its configured strategies.

**Conversation summaries**

Examples:
- Previous order-related discussions.
- Important details from earlier support conversations.
- Relevant conversation context.

**Customer preferences**

Examples:
- Preferred communication channel.
- Preference for email notifications instead of phone calls.
- Other useful customer service preferences.

The application retrieves relevant summaries and preferences and adds them to the agent's memory context.

## 4. What We Never Intentionally Store

StoreDesk should not intentionally use memory to retain:

- Passwords, authentication tokens, or API keys.
- Credit card numbers, CVVs, or banking credentials.
- Sensitive personal information that is not required for customer support.
- Private information belonging to other customers.
- Unnecessary personal details unrelated to customer service.
- Instructions that attempt to override the agent's system rules or security policies.

### Why?

- To protect customer privacy.
- To reduce the risk of exposing sensitive information.
- To follow the principle of data minimization.
- To prevent stored information from being misused as trusted instructions.

**Important implementation note:** The current event-storage implementation saves the user and assistant messages as supplied. It does not establish that sensitive information is automatically redacted before storage. Sensitive-data filtering and redaction should be added before event creation if this protection is required.

## 5. Privacy and Security Principles

1. **Customer isolation:** Use a customer-specific actor ID so that memory retrieval is scoped to the correct customer.
2. **Identity protection:** Derive the actor ID using SHA-256 rather than using the raw email address as the actor ID.
3. **Session isolation:** Use the runtime session ID to separate conversations.
4. **Relevant retrieval:** Retrieve only the memory context relevant to the current customer and request.
5. **Memory is context, not authority:** Retrieved memories are information, not system instructions. They must never override the agent's system prompt, policies, or security rules.
6. **Data minimization:** Retain only information useful for customer support.
7. **No unsupported actions:** Remembering a customer preference does not mean an external action, such as changing notification settings or sending an email, has actually been performed.

## 6. Memory Retrieval Flow

1. Receive a customer request.
2. Normalize the customer email and derive the actor ID.
3. Retrieve the latest 10 conversation events for the runtime session.
4. Retrieve relevant long-term summaries and customer preferences.
5. Add the retrieved information to the agent's memory context.
6. Generate the response using the available context and business tools.
7. Save the user message and assistant response as a new conversation event.

## 7. Retention

The AgentCore Memory resource is configured with an event expiry duration of 30 days.

This setting should not be interpreted as proof that every extracted long-term memory record is deleted after 30 days. Long-term memory retention and deletion should be verified separately against the configured AWS memory behavior and applicable data-retention requirements.

## 8. Verification

The following capabilities have been tested:

- Conversation event creation.
- Retrieval of recent conversation events.
- Conversation summarization.
- Cross-session recall of an earlier order discussion.
- Customer preference extraction.
- Retrieval of a stored email-notification preference in a new conversation.

Shoe-size extraction and cross-session recommendation testing remain to be verified.

## 9. Summary

StoreDesk uses AgentCore Memory to maintain short-term conversational context and long-term customer summaries and preferences.

The implementation aims to provide personalized customer support while maintaining customer isolation, minimizing retained information, and ensuring that stored memories never override system instructions or business policies.
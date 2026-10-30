"""
GlobalChatbot — Slack Integration Example

This script creates a simple Slack bot that forwards messages to the
GlobalChatbot API and posts the answers back to Slack.

SETUP:
1. Create a Slack App at https://api.slack.com/apps
2. Enable "Socket Mode" and "Event Subscriptions"
3. Subscribe to bot events: message.im, app_mention
4. Install the app to your workspace
5. Set environment variables:
   - SLACK_BOT_TOKEN: Bot User OAuth Token (xoxb-...)
   - SLACK_APP_TOKEN: App-Level Token (xapp-...)
   - CHATBOT_API_URL: Your GlobalChatbot API URL
   - CHATBOT_API_KEY: Your GlobalChatbot API key

INSTALL:
    pip install slack-bolt requests

RUN:
    python slack_integration.py
"""

import os
import requests
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

# --- Configuration ---
CHATBOT_API_URL = os.environ.get("CHATBOT_API_URL", "http://localhost:8000")
CHATBOT_API_KEY = os.environ.get("CHATBOT_API_KEY", "globalchatbot-default-key-change-me")

app = App(token=os.environ["SLACK_BOT_TOKEN"])


def query_chatbot(question: str) -> str:
    """Send a question to the GlobalChatbot API and return the answer."""
    try:
        response = requests.post(
            f"{CHATBOT_API_URL}/chat",
            json={"query": question},
            headers={
                "X-API-Key": CHATBOT_API_KEY,
                "Content-Type": "application/json",
            },
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        
        answer = data["answer"]
        
        # Append sources
        if data.get("sources"):
            sources = "\n".join(
                f"  📄 {s['file']} (relevance: {s['relevance_score']})"
                for s in data["sources"]
            )
            answer += f"\n\n*Sources:*\n{sources}"
        
        return answer
    except Exception as e:
        return f"⚠️ Error contacting the chatbot: {str(e)}"


@app.event("app_mention")
def handle_mention(event, say):
    """Handle @mentions in channels."""
    text = event.get("text", "").strip()
    # Remove the bot mention from the text
    question = " ".join(text.split()[1:]) if " " in text else text
    
    if question:
        answer = query_chatbot(question)
        say(answer, thread_ts=event.get("ts"))
    else:
        say("Please ask me a question! 🤔", thread_ts=event.get("ts"))


@app.event("message")
def handle_dm(event, say):
    """Handle direct messages."""
    # Ignore bot messages to prevent loops
    if event.get("bot_id"):
        return
    
    question = event.get("text", "").strip()
    if question:
        answer = query_chatbot(question)
        say(answer)


if __name__ == "__main__":
    print("⚡ GlobalChatbot Slack Bot starting...")
    handler = SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"])
    handler.start()

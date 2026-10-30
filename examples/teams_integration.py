"""
GlobalChatbot — Microsoft Teams Integration Example

This script creates a Microsoft Teams bot that forwards messages to the
GlobalChatbot API and posts answers back.

SETUP:
1. Register a bot at https://dev.botframework.com/bots/new
2. Create an Azure Bot resource
3. Set environment variables:
   - TEAMS_APP_ID: Bot's Microsoft App ID
   - TEAMS_APP_PASSWORD: Bot's Microsoft App Password
   - CHATBOT_API_URL: Your GlobalChatbot API URL
   - CHATBOT_API_KEY: Your GlobalChatbot API key

INSTALL:
    pip install botbuilder-core botbuilder-schema aiohttp requests

RUN:
    python teams_integration.py
"""

import os
import requests
from aiohttp import web
from botbuilder.core import (
    BotFrameworkAdapter,
    BotFrameworkAdapterSettings,
    TurnContext,
)
from botbuilder.schema import Activity

# --- Configuration ---
CHATBOT_API_URL = os.environ.get("CHATBOT_API_URL", "http://localhost:8000")
CHATBOT_API_KEY = os.environ.get("CHATBOT_API_KEY", "globalchatbot-default-key-change-me")

settings = BotFrameworkAdapterSettings(
    app_id=os.environ.get("TEAMS_APP_ID", ""),
    app_password=os.environ.get("TEAMS_APP_PASSWORD", ""),
)
adapter = BotFrameworkAdapter(settings)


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
        
        if data.get("sources"):
            sources = "\n".join(
                f"  📄 {s['file']} (relevance: {s['relevance_score']})"
                for s in data["sources"]
            )
            answer += f"\n\n**Sources:**\n{sources}"
        
        return answer
    except Exception as e:
        return f"⚠️ Error contacting the chatbot: {str(e)}"


async def on_message(turn_context: TurnContext):
    """Handle incoming messages from Teams."""
    question = turn_context.activity.text.strip()
    
    if question:
        answer = query_chatbot(question)
        await turn_context.send_activity(Activity(type="message", text=answer))
    else:
        await turn_context.send_activity(
            Activity(type="message", text="Please ask me a question! 🤔")
        )


async def messages(req: web.Request) -> web.Response:
    """Main webhook endpoint for Teams messages."""
    body = await req.json()
    activity = Activity().deserialize(body)
    auth_header = req.headers.get("Authorization", "")
    
    await adapter.process_activity(activity, auth_header, on_message)
    return web.Response(status=200)


app_web = web.Application()
app_web.router.add_post("/api/messages", messages)

if __name__ == "__main__":
    print("⚡ GlobalChatbot Teams Bot starting on port 3978...")
    web.run_app(app_web, port=3978)

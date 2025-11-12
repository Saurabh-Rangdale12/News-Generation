import os
import asyncio
import traceback
from dotenv import load_dotenv

import datetime
import feedparser
import requests
from bs4 import BeautifulSoup

import praw
import vertexai
from google.adk.agents import LlmAgent
from google.adk.sessions import InMemorySessionService
from google.adk.runners import Runner
from google.adk.artifacts.in_memory_artifact_service import InMemoryArtifactService
from google.genai import types as genai_types

# ✅ Correct imports for tools
from google.adk.tools import FunctionTool
from google.adk.tools.agent_tool import AgentTool

from typing import Optional




# --- 1. Load Configuration and Initialize Libraries ---
load_dotenv()

PROJECT_ID = os.getenv("GOOGLE_CLOUD_PROJECT")
LOCATION = os.getenv("GOOGLE_CLOUD_LOCATION")
GEMINI_MODEL = os.getenv("GEMINI_MODEL")

if not all([PROJECT_ID, LOCATION, GEMINI_MODEL]):
    raise ValueError(
        "Missing required environment variables. "
        "Please check your .env file for GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION, and GEMINI_MODEL."
    )

print(f"Configuration loaded for project '{PROJECT_ID}' in location '{LOCATION}'...")

# Initialize Vertex AI
vertexai.init(project=PROJECT_ID, location=LOCATION)

# --- 2. Reddit Setup ---
reddit = praw.Reddit(
    client_id=os.getenv("REDDIT_CLIENT_ID"),
    client_secret=os.getenv("REDDIT_CLIENT_SECRET"),
    user_agent="social-news-agent"
)


# --- 3. Define Custom Tools (Scraping) ---
def fetch_x_trending_topics(category: Optional[str] = None) -> dict:
    """
    Scrape trending topics from X (Twitter) via trends24.in.
    - If category is None → return general top 5.
    - If category is provided → return only matching topics (case-insensitive).
    - If no match → return message saying no related trends.
    """
    url = "https://trends24.in/india/"
    response = requests.get(url, timeout=10)
    if response.status_code != 200:
        return {"category": category or "general", "topics": ["Error fetching trends"]}

    soup = BeautifulSoup(response.text, "html.parser")
    all_trends = [li.get_text(strip=True) for li in soup.select("ol.trend-card__list li a")]

    if not category:
        # General top 5
        return {"category": "general", "topics": all_trends[:5]}

    # Filter by keyword
    filtered = [t for t in all_trends if category.lower() in t.lower()]
    if not filtered:
        return {"category": category, "topics": [f"No trending topics found on X for '{category}'"]}
    
    return {"category": category, "topics": filtered[:5]}

# ---------------- Reddit Additions ---------------- #
def fetch_reddit_trending_topics(category: Optional[str] = None) -> dict:
    """
    Fetch trending posts from Reddit.
    - If category is None → use 'all' (general trends).
    - If category matches a subreddit → fetch from that subreddit.
    - Otherwise → fallback to Reddit search.
    """
    try:
        topics = []
        if not category:  # No category provided
            subreddit = reddit.subreddit("all")
            for submission in subreddit.hot(limit=5):
                topics.append(submission.title)
            return {"category": "general", "topics": topics}

        # Try subreddit first
        try:
            subreddit = reddit.subreddit(category)
            for submission in subreddit.hot(limit=5):
                topics.append(submission.title)
        except Exception:
            # If subreddit doesn't exist, fallback to search
            for submission in reddit.subreddit("all").search(category, limit=5, sort="hot"):
                topics.append(submission.title)

        return {"category": category, "topics": topics or [f"No trending topics found for {category}"]}
    except Exception as e:
        return {"category": category or "general", "topics": [f"Error fetching Reddit topics: {str(e)}"]}



def fetch_combined_articles(topic: str, timeframe: str = "any") -> dict:
    """
    Fetch related news articles (Google News + Reddit) for a given topic.
    timeframe can be: "any", "day", "week", "month"
    """
    combined_articles = []
    query = topic.replace("#", "")

    # --- Google News (RSS) ---
    try:
        if timeframe == "day":
            url = f"https://news.google.com/rss/search?q={query}+when:1d"
        elif timeframe == "week":
            url = f"https://news.google.com/rss/search?q={query}+when:7d"
        elif timeframe == "month":
            url = f"https://news.google.com/rss/search?q={query}+when:1m"
        else:
            url = f"https://news.google.com/rss/search?q={query}"

        feed = feedparser.parse(url)

        for entry in feed.entries[:5]:
            combined_articles.append({
                "source": "Google News",
                "title": entry.title,
                "snippet": entry.summary,
                "link": entry.link,
                "date": getattr(entry, "published", "Unknown date")   # ✅ capture date
            })

    except Exception as e:
        combined_articles.append({
            "source": "Google News",
            "title": f"Error: {str(e)}",
            "snippet": "",
            "link": ""
        })

    # --- Reddit ---
    try:
        subreddit = reddit.subreddit("popular")
        for submission in subreddit.search(query, limit=5, sort="relevance", time_filter=timeframe if timeframe in ["day","week","month"] else "all"):
            combined_articles.append({
                "source": "Reddit",
                "title": submission.title,
                "snippet": "",
                "link": f"https://www.reddit.com{submission.permalink}",
                "date": datetime.utcfromtimestamp(submission.created_utc).strftime("%Y-%m-%d")
            })

    except Exception as e:
        combined_articles.append({
            "source": "Reddit",
            "title": f"Error: {str(e)}",
            "snippet": "",
            "link": ""
        })

    return {"articles": combined_articles}


# ✅ Wrap functions as FunctionTools
fetch_trending_topics_tool = FunctionTool(func=fetch_x_trending_topics)
fetch_combined_info_tool = FunctionTool(func=fetch_combined_articles)

fetch_reddit_info_tool = FunctionTool(func=fetch_reddit_trending_topics)


# --- 4. Function That Calls the Agent ---
def call_agent(runner: Runner, session_id: str, query: str) -> str:
    """Sends a query to the agent and processes the response events."""
    try:
        content = genai_types.Content(role="user", parts=[genai_types.Part(text=query)])
        events = runner.run(
            session_id=session_id, user_id="user-123", new_message=content
        )

        full_response = []
        for event in events:
            if event.content is None:
                continue
            for part in event.content.parts:
                if hasattr(part, "text") and part.text:
                    full_response.append(part.text)
                elif hasattr(part, "function_call") and part.function_call:
                    fn = part.function_call
                    print(f"🔧 Function call: {fn.name} with args: {fn.args}")
                elif hasattr(part, "function_response") and part.function_response:
                    fr = part.function_response
                    print(f"📜 Function response from {fr.name}: {str(fr.response)[:200]}...")

        return "\n".join(full_response) or "No textual response from the agent."

    except Exception as e:
        error_details = traceback.format_exc()
        print(f"🔍 DEBUG: Full error traceback:\n{error_details}")
        return f"❌ An error occurred while running the agent: {str(e)}"


# --- 5. Interactive Chat Function ---
def chat_with_agent(runner: Runner, session_id: str):
    """Handles the user-facing interactive command-line chat."""
    print("\n🤖 Social News Agent is ready! Type 'quit' to exit.")
    print("Example: 'Generate a news article about trends on X.'\n")

    while True:
        try:
            user_input = input("You: ").strip()
            if user_input.lower() in ['quit', 'exit', 'q']:
                print("Goodbye! 👋")
                break
            if not user_input:
                continue
            print("\n🤖 Processing your request...")
            response = call_agent(runner, session_id, user_input)
            print(f"\nAgent: {response}\n" + "-" * 50)
        except KeyboardInterrupt:
            print("\n\nGoodbye! 👋")
            break
        except Exception as e:
            print(f"\n❌ An unexpected error occurred in the chat loop: {str(e)}")


# --- 6. Main Function ---
def main():
    """Initializes all agents and services, then starts the chat session."""

    # --- Define Specialized Agents ---
    social_media_agent = LlmAgent(
        model=GEMINI_MODEL, name="social_media_agent",
        instruction="Identify the most significant trending topics from X (Twitter) and Reddit Both 5-5 from both. And list them bullet point wise",
        tools=[fetch_trending_topics_tool, fetch_reddit_info_tool],
    )

    content_extraction_agent = LlmAgent(
        model=GEMINI_MODEL, name="content_extraction_agent",
        instruction="""Gather and summarize key news articles and Reddit posts about a topic.
    The tool accepts arguments: 
    - request: topic text
    - timeframe: one of ['any', 'day', 'week', 'month']

    If the user query contains phrases like 'today', 'past week', 'last 7 days', map it to timeframe='week'.
    If 'past month' or 'last 30 days', map to timeframe='month'.
    If 'today' or 'latest', map to timeframe='day'.
    Otherwise, default to 'any'.""",
        tools=[fetch_combined_info_tool],
    )


    news_article_agent = LlmAgent(
        model=GEMINI_MODEL, name="news_article_agent",
        instruction="""Write a professional news article from the provided facts, news articles, and Reddit discussions. 
    Always include specific event dates mentioned in the sources. 
    When summarizing, clearly reference dates (e.g., 'On Sept 12, 2024, India announced...').
    If a date is missing, use the article’s publish date.""",
    )


    # ✅ Wrap agents as tools so orchestrator can call them
    social_media_agent_tool = AgentTool(agent=social_media_agent)
    content_extraction_agent_tool = AgentTool(agent=content_extraction_agent)
    news_article_agent_tool = AgentTool(agent=news_article_agent)

    # --- Define Orchestrator Agent ---
    orchestrator_agent = LlmAgent(
        model=GEMINI_MODEL, name="orchestrator_agent",
        instruction="""You are an editor-in-chief's assistant. You have several tools.

    1. **List Trends Task:** If the user asks to "list trending topics", call the 'social_media_agent' tool ONCE. 
        - Present results in **compact Markdown format**.
        - Don't insert blank lines unneccessary.
        - Always use **bold headers** exactly as:  
        **X (Twitter):**  
        **Reddit:**  
        - Don't insert blank lines unneccessary.
        - Place the bullet list **immediately below the header** (no extra blank lines).  
        - Use a single dash (`-`) for each topic.  
        - If no topics are found, show one bullet:  
        `- No trending topics found on X for '<category>'`  

    2. **Full Report Task:** If the user asks to "create a news article", "write a report on <topic>", or similar:
        a. Identify if the user gave a specific topic. 
        b. Detect timeframe hints in the query (e.g., 'today', 'past week', 'past month').
        c. Call 'content_extraction_agent' with {request: <topic>, timeframe: <detected timeframe>}.
        d. Pass the results to 'news_article_agent' to write the final article.""",
        tools=[social_media_agent_tool, content_extraction_agent_tool, news_article_agent_tool],
    )

    # --- Initialize ADK Services and Runner ---
    session_service = InMemorySessionService()
    artifact_service = InMemoryArtifactService()
    session = asyncio.run(
        session_service.create_session(app_name="social_news_agent", user_id="user-123")
    )

    runner = Runner(
        app_name="social_news_agent", agent=orchestrator_agent,
        session_service=session_service, artifact_service=artifact_service,
    )

    print("\n🚀 Social News Agent initialized successfully!")

    # --- Start the Interactive Chat ---
    chat_with_agent(runner, session.id)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"A critical error occurred during startup: {e}")




# --- Expose a helper function for Streamlit ---
def run_agent_query(query: str) -> str:
    # Parse query
    parts = {k.strip(): v.strip() for k, v in [line.split(":", 1) for line in query.split("\n") if ":" in line]}
    task = parts.get("Task")
    topic = parts.get("Topic", "general news")
    timeframe = parts.get("Timeframe", "any")

    session_service = InMemorySessionService()
    artifact_service = InMemoryArtifactService()
    session = asyncio.run(
        session_service.create_session(app_name="social_news_agent", user_id="user-123")
    )

    # Agents
    social_media_agent = LlmAgent(
        model=GEMINI_MODEL, name="social_media_agent",
        instruction="Identify the most significant trending topics from X (Twitter) and Reddit Both 5-5 from both. And list them bullet point wise",
        tools=[fetch_trending_topics_tool, fetch_reddit_info_tool],
    )

    content_extraction_agent = LlmAgent(
        model=GEMINI_MODEL, name="content_extraction_agent",
        instruction="Gather and summarize key news articles and Reddit posts about a topic...",
        tools=[fetch_combined_info_tool],
    )

    # 🔥 FIX: inject actual topic + timeframe
    news_article_agent = LlmAgent(
        model=GEMINI_MODEL, name="news_article_agent",
        instruction=f"""
        Write a professional, structured **news article** (not a summary or commentary) 
        about the topic: "{topic}" in the timeframe: "{timeframe}".

        The article must include:
        - A headline
        - A dateline (CITY – DATE)
        - 3–5 paragraphs of narrative with context, events, and quotes (if relevant).
        - Formal journalistic tone.

        Output only the article text, no meta commentary.
        """,
    )

    # Tools + orchestrator
    social_media_agent_tool = AgentTool(agent=social_media_agent)
    content_extraction_agent_tool = AgentTool(agent=content_extraction_agent)
    news_article_agent_tool = AgentTool(agent=news_article_agent)

    orchestrator_agent = LlmAgent(
        model=GEMINI_MODEL, name="orchestrator_agent",
        instruction="""You are an editor-in-chief's assistant. You have several tools.

 1. **List Trends Task:** If the user asks to "list trending topics", call the 'social_media_agent' tool ONCE. 
        - Present results in **compact Markdown format**.  
        - Always use **bold headers** exactly as:  
        **X (Twitter):**  
        **Reddit:**  
        - Place the bullet list **immediately below the header** (no extra blank lines).  
        - Use a single dash (`-`) for each topic.  
        - If no topics are found, show one bullet:  
        `- No trending topics found on X for '<category>'`  

    2. **Full Report Task:** If the user asks to "create a news article", "write a report on <topic>", or similar:
        a. Identify if the user gave a specific topic. 
        b. Detect timeframe hints in the query (e.g., 'today', 'past week', 'past month').
        c. Call 'content_extraction_agent' with {request: <topic>, timeframe: <detected timeframe>}.
        d. Pass the results to 'news_article_agent' to write the final article.""",
        tools=[social_media_agent_tool, content_extraction_agent_tool, news_article_agent_tool],
    )

    runner = Runner(
        app_name="social_news_agent", agent=orchestrator_agent,
        session_service=session_service, artifact_service=artifact_service,
    )

    return call_agent(runner, session.id, query)

import logging
import os
from typing import Optional
import requests
import feedparser
import praw
from bs4 import BeautifulSoup

from google.adk.agents import LlmAgent
from google.adk.tools import FunctionTool
from google.adk.tools.agent_tool import AgentTool

logger = logging.getLogger(__name__)

# --- Reddit Setup ---
reddit_client = None

def get_reddit_client():
    """
    Lazy-load the Reddit client using environment variables.
    
    Returns:
        praw.Reddit: Authenticated Reddit client.
    """
    global reddit_client
    if reddit_client is None:
        reddit_client = praw.Reddit(
            client_id=os.getenv("REDDIT_CLIENT_ID"),
            client_secret=os.getenv("REDDIT_CLIENT_SECRET"),
            user_agent="social-news-agent"
        )
    return reddit_client

# --- Tool functions with original docstrings ---

def fetch_x_trending_topics(region: Optional[str] = None, category: Optional[str] = None) -> dict:
    """
    Fetch trending topics from the X (Twitter) Trends24 website.

    Args:
        region (Optional[str]): Geographic region (default: "india").
        category (Optional[str]): Optional keyword filter.

    Returns:
        dict: {
            "region": str,
            "category": str,
            "topics": list of trending topics (up to 5)
        }
    """
    try:
        slug = region.lower().replace(" ", "-") if region else "india"
        url = f"https://trends24.in/{slug}/"
        resp = requests.get(url, timeout=10)
        if resp.status_code != 200:
            return {
                "region": region or "india",
                "category": category or "general",
                "topics": ["Error fetching trends"]
            }

        soup = BeautifulSoup(resp.text, "html.parser")
        topics = [li.get_text(strip=True) for li in soup.select("ol.trend-card__list li a")]

        if not category:
            return {"region": region or "india", "category": "general", "topics": topics[:5]}

        filtered = [t for t in topics if category.lower() in t.lower()]
        return {"region": region or "india", "category": category, "topics": filtered[:5] or [f"No trending topics for {category}"]}

    except Exception as e:
        logger.error(f"fetch_x_trending_topics error: {e}")
        return {"region": region or "india", "category": category or "general", "topics": [f"Error: {str(e)}"]}

def fetch_reddit_trending_topics(region: Optional[str] = None, category: Optional[str] = None) -> dict:
    """
    Fetch trending topics from Reddit.

    Args:
        region (Optional[str]): Subreddit name (e.g., "india").
        category (Optional[str]): Category or keyword to search for.

    Returns:
        dict: {
            "region": str,
            "category": str,
            "topics": list of trending post titles
        }
    """
    try:
        reddit = get_reddit_client()
        topics = []

        if not region and not category:
            # Default: global trending
            for sub in reddit.subreddit("all").hot(limit=5):
                topics.append(sub.title)
            return {"region": "global", "category": "general", "topics": topics}

        if region:
            try:
                for sub in reddit.subreddit(region).hot(limit=5):
                    topics.append(sub.title)
                return {"region": region, "category": category or "general", "topics": topics}
            except Exception:
                return {"region": region, "category": category or "general", "topics": [f"No subreddit for {region}"]}

        if category:
            try:
                for sub in reddit.subreddit(category).hot(limit=5):
                    topics.append(sub.title)
            except Exception:
                for sub in reddit.subreddit("all").search(category, limit=5, sort="hot"):
                    topics.append(sub.title)
            return {"region": "global", "category": category, "topics": topics or [f"No trending for {category}"]}

    except Exception as e:
        logger.error(f"fetch_reddit_trending_topics error: {e}")
        return {"region": region or "global", "category": category or "general", "topics": [f"Error: {str(e)}"]}

# --- Wrap tools ---
fetch_trending_topics_tool = FunctionTool(func=fetch_x_trending_topics)
fetch_reddit_info_tool = FunctionTool(func=fetch_reddit_trending_topics)

# --- Define specialized agents with original instructions and docstrings ---

social_media_agent = LlmAgent(
    model="gemini-2.5-flash",
    name="social_media_agent",
    instruction="""You are a social media monitoring assistant.  

Your role:  
- Identify the most significant trending topics from X (Twitter) and Reddit.  
- Collect **5 topics from X** and **5 topics from Reddit**.  
- Present them clearly in bullet-point format.  
- Always include region and category context if available.
""",
    tools=[fetch_trending_topics_tool, fetch_reddit_info_tool],
)

content_extraction_agent = LlmAgent(
    model="gemini-2.5-flash",
    name="content_extraction_agent",
    instruction="""You are a content extraction and summarization assistant.  

Responsibilities:  
- Gather and summarize key news articles, Google Search results, and Reddit posts about a requested topic.  
- Always include Reddit results if found.  
- Mention all sources explicitly.  
- Detect timeframes in the user’s query (e.g., "last week", "today") and prioritize accordingly.
""",
)

news_article_agent = LlmAgent(
    model="gemini-2.5-flash",
    name="news_article_agent",
    instruction="""You are a professional journalist agent.  

Responsibilities:  
- Write a professional news article from provided facts and summaries.  
- Maintain a clear, neutral, and formal tone.  
- Always include specific event dates when available.  
- Ensure the article flows logically from introduction to conclusion.
""",
)

# --- Wrap agents as tools ---
social_media_agent_tool = AgentTool(agent=social_media_agent)
content_extraction_agent_tool = AgentTool(agent=content_extraction_agent)
news_article_agent_tool = AgentTool(agent=news_article_agent)

# --- Orchestrator (root agent) with original instructions ---
root_agent = LlmAgent(
    model="gemini-2.5-flash",
    name="orchestrator_agent",
    instruction="""You are the Editor-in-Chief’s orchestrator agent.  

You coordinate specialized agents to handle user requests:  

1. **List Trends Task**  
   - If the user asks to "list trending topics", call the `social_media_agent`.  
   - Collect 5 topics from X and 5 from Reddit.  

2. **Full Report Task**  
   - If the user asks to "create a news article", first call `content_extraction_agent` to gather facts.  
   - Then call `news_article_agent` to write the final article.  

3. **Research Task**  
   - If the user asks to "research <topic>", call `content_extraction_agent`.  
   - Return structured summaries from multiple sources.  

Make sure to always return clear, structured outputs for the user.
""",
    tools=[social_media_agent_tool, content_extraction_agent_tool, news_article_agent_tool],
)

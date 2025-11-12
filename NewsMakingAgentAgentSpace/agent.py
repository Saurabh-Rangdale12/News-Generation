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
import urllib.parse
import time
import logging

logger = logging.getLogger(__name__)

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

# --- 3. Enhanced Google Search with proper error handling ---
def fetch_google_search_results(query: str, limit: int = 5):
    """
    Enhanced Google Search using requests with proper headers and error handling.
    Falls back to DuckDuckGo if Google blocks requests.
    Returns a dictionary with search results.
    """
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    }
    
    search_results = []
    
    try:
        # Method 1: Try Google Search
        encoded_query = urllib.parse.quote_plus(query)
        google_url = f"https://www.google.com/search?q={encoded_query}&num={limit}"
        
        response = requests.get(google_url, headers=headers, timeout=10)
        
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "html.parser")
            
            # Extract search results from Google
            results = soup.find_all("div", class_="g")
            
            for i, result in enumerate(results[:limit]):
                try:
                    # Extract title
                    title_elem = result.find("h3")
                    title = title_elem.get_text(strip=True) if title_elem else "No title"
                    
                    # Extract link
                    link_elem = result.find("a")
                    link = link_elem.get("href") if link_elem else ""
                    
                    # Extract snippet
                    snippet_elem = result.find("span", {"data-st": True}) or result.find("div", class_="VwiC3b")
                    snippet = snippet_elem.get_text(strip=True) if snippet_elem else ""
                    
                    if title and link:
                        search_results.append({
                            "title": title,
                            "snippet": snippet,
                            "link": link,
                            "source": "Google Search"
                        })
                        
                except Exception as e:
                    logger.warning(f"Error parsing search result {i}: {e}")
                    continue
        
        # If Google didn't return results, try DuckDuckGo as fallback
        if not search_results:
            return fetch_duckduckgo_results(query, limit)
            
        return {"source": "Google Search", "results": search_results}
        
    except Exception as e:
        logger.error(f"Google search failed: {e}")
        # Fallback to DuckDuckGo
        return fetch_duckduckgo_results(query, limit)

def fetch_duckduckgo_results(query: str, limit: int = 5):
    """
    Fallback search using DuckDuckGo API (more reliable for programmatic access)
    Returns a dictionary with search results.
    """
    try:
        # DuckDuckGo Instant Answer API
        encoded_query = urllib.parse.quote_plus(query)
        ddg_url = f"https://api.duckduckgo.com/?q={encoded_query}&format=json&no_redirect=1&no_html=1"
        
        response = requests.get(ddg_url, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            results = []
            
            # Extract from RelatedTopics
            for item in data.get("RelatedTopics", [])[:limit]:
                if isinstance(item, dict) and "Text" in item:
                    results.append({
                        "title": item.get("Text", "")[:100] + "..." if len(item.get("Text", "")) > 100 else item.get("Text", ""),
                        "snippet": item.get("Text", ""),
                        "link": item.get("FirstURL", ""),
                        "source": "DuckDuckGo"
                    })
            
            # If no related topics, create a simple result
            if not results and data.get("Abstract"):
                results.append({
                    "title": query.title(),
                    "snippet": data.get("Abstract", ""),
                    "link": data.get("AbstractURL", ""),
                    "source": "DuckDuckGo"
                })
            
            return {"source": "DuckDuckGo Search", "results": results}
        else:
            return {"source": "Search", "results": [{"title": "Search temporarily unavailable", "snippet": "", "link": "", "source": "Error"}]}
            
    except Exception as e:
        logger.error(f"DuckDuckGo search failed: {e}")
        return {"source": "Search", "results": [{"title": f"Search error: {str(e)}", "snippet": "", "link": "", "source": "Error"}]}

# --- 4. Enhanced Google News with better RSS parsing ---
def fetch_google_news_rss(query: str, timeframe: str = "any", limit: int = 5):
    """
    Enhanced Google News RSS feed parser with better error handling and timeframe support
    Returns a list of news articles.
    """
    try:
        # Clean query for URL encoding
        clean_query = query.replace("#", "").strip()
        encoded_query = urllib.parse.quote_plus(clean_query)
        
        # Build URL based on timeframe
        base_url = "https://news.google.com/rss/search"
        
        if timeframe == "day":
            url = f"{base_url}?q={encoded_query}+when:1d&hl=en-US&gl=US&ceid=US:en"
        elif timeframe == "week":
            url = f"{base_url}?q={encoded_query}+when:7d&hl=en-US&gl=US&ceid=US:en"
        elif timeframe == "month":
            url = f"{base_url}?q={encoded_query}+when:1m&hl=en-US&gl=US&ceid=US:en"
        else:
            url = f"{base_url}?q={encoded_query}&hl=en-US&gl=US&ceid=US:en"
        
        print(f"🔗 Fetching Google News: {url}")
        
        # Add headers to avoid blocking
        headers = {
            "User-Agent": "Mozilla/5.0 (compatible; NewsBot/1.0)"
        }
        
        # Parse RSS feed
        feed = feedparser.parse(url, request_headers=headers)
        
        if feed.bozo:
            print(f"⚠️  RSS feed parsing warning: {feed.bozo_exception}")
        
        articles = []
        entries = feed.entries[:limit] if feed.entries else []
        
        for entry in entries:
            try:
                # Extract publication date
                pub_date = "Unknown date"
                if hasattr(entry, "published"):
                    pub_date = entry.published
                elif hasattr(entry, "published_parsed") and entry.published_parsed:
                    pub_date = time.strftime("%Y-%m-%d", entry.published_parsed)
                
                articles.append({
                    "source": "Google News",
                    "title": getattr(entry, "title", "No title"),
                    "snippet": getattr(entry, "summary", "")[:300] + "..." if len(getattr(entry, "summary", "")) > 300 else getattr(entry, "summary", ""),
                    "link": getattr(entry, "link", ""),
                    "date": pub_date
                })
                
            except Exception as e:
                logger.warning(f"Error processing news entry: {e}")
                continue
        
        if not articles:
            print(f"⚠️  No articles found for query: {query}")
        else:
            print(f"✅ Found {len(articles)} news articles")
            
        return articles
        
    except Exception as e:
        logger.error(f"Google News RSS fetch failed: {e}")
        return [{
            "source": "Google News",
            "title": f"Error fetching news: {str(e)}",
            "snippet": "",
            "link": "",
            "date": "Error"
        }]

# --- 5. Updated Combined Articles Function ---
def fetch_combined_articles(request: str, timeframe: str = "any"):
    """
    Enhanced function to fetch articles from multiple sources with better error handling.
    
    Parameters:
    - request: The topic to search for
    - timeframe: Time period for search ('any', 'day', 'week', 'month')
    
    Returns a dictionary containing articles from multiple sources.
    """
    combined_articles = []
    query = request.replace("#", "").strip()
    
    print(f"🔍 Searching for: '{query}' with timeframe: {timeframe}")
    
    # --- Google News (RSS) ---
    news_articles = fetch_google_news_rss(query, timeframe, limit=5)
    combined_articles.extend(news_articles)
    
    # --- Google Search Results ---
    try:
        search_results = fetch_google_search_results(query, limit=3)
        for result in search_results.get("results", []):
            combined_articles.append({
                "source": result.get("source", "Google Search"),
                "title": result.get("title", ""),
                "snippet": result.get("snippet", ""),
                "link": result.get("link", ""),
                "date": "Latest"
            })
    except Exception as e:
        logger.error(f"Google Search integration failed: {e}")
        combined_articles.append({
            "source": "Google Search",
            "title": f"Search Error: {str(e)}",
            "snippet": "",
            "link": "",
            "date": "Error"
        })
    
    # --- Reddit ---
    try:
        reddit_timeframe_map = {
            "day": "day",
            "week": "week", 
            "month": "month",
            "any": "all"
        }
        reddit_time = reddit_timeframe_map.get(timeframe, "all")
        
        subreddit = reddit.subreddit("all")
        for submission in subreddit.search(query, limit=3, sort="relevance", time_filter=reddit_time):
            combined_articles.append({
                "source": "Reddit",
                "title": submission.title,
                "snippet": submission.selftext[:200] + "..." if len(submission.selftext) > 200 else submission.selftext,
                "link": f"https://www.reddit.com{submission.permalink}",
                "date": datetime.datetime.utcfromtimestamp(submission.created_utc).strftime("%Y-%m-%d")
            })
    except Exception as e:
        logger.error(f"Reddit search failed: {e}")
        combined_articles.append({
            "source": "Reddit",
            "title": f"Reddit Error: {str(e)}",
            "snippet": "",
            "link": "",
            "date": "Error"
        })
    
    print(f"✅ Total articles found: {len(combined_articles)}")
    return {"articles": combined_articles}

# --- 6. Existing X and Reddit trending functions (unchanged) ---
def fetch_x_trending_topics(region: Optional[str] = None, category: Optional[str] = None) -> dict:
    """
    Scrape trending topics from X (Twitter) via trends24.in.
    """
    slug = region.lower().replace(" ", "-") if region else "india"
    url = f"https://trends24.in/{slug}/"

    try:
        response = requests.get(url, timeout=10)
        if response.status_code != 200:
            return {
                "region": region or "india",
                "category": category or "general",
                "topics": ["Error fetching trends (invalid region or site issue)"]
            }

        soup = BeautifulSoup(response.text, "html.parser")
        all_trends = [li.get_text(strip=True) for li in soup.select("ol.trend-card__list li a")]

        if not category:
            return {"region": region or "india", "category": "general", "topics": all_trends[:5]}

        # Filter by keyword
        filtered = [t for t in all_trends if category.lower() in t.lower()]
        if not filtered:
            return {
                "region": region or "india",
                "category": category,
                "topics": [f"No trending topics found on X for '{category}'"]
            }

        return {"region": region or "india", "category": category, "topics": filtered[:5]}

    except Exception as e:
        return {
            "region": region or "india",
            "category": category or "general",
            "topics": [f"Error: {str(e)}"]
        }

def fetch_reddit_trending_topics(region: Optional[str] = None, category: Optional[str] = None) -> dict:
    """
    Fetch trending posts from Reddit.
    """
    try:
        topics = []

        if not region and not category:
            subreddit = reddit.subreddit("all")
            for submission in subreddit.hot(limit=5):
                topics.append(submission.title)
            return {"region": "global", "category": "general", "topics": topics}

        if region and category:
            try:
                subreddit = reddit.subreddit(region)
                for submission in subreddit.hot(limit=20):
                    if category.lower() in submission.title.lower():
                        topics.append(submission.title)
                if topics:
                    return {"region": region, "category": category, "topics": topics[:5]}
            except Exception:
                pass

            try:
                subreddit = reddit.subreddit(category)
                for submission in subreddit.hot(limit=5):
                    topics.append(submission.title)
                if topics:
                    return {"region": region, "category": category, "topics": topics}
            except Exception:
                pass

            for submission in reddit.subreddit("all").search(f"{region} {category}", limit=5, sort="hot"):
                topics.append(submission.title)
            return {"region": region, "category": category, "topics": topics or [f"No trending topics for {region} on {category}"]}

        if region:
            try:
                subreddit = reddit.subreddit(region)
                for submission in subreddit.hot(limit=5):
                    topics.append(submission.title)
                return {"region": region, "category": "general", "topics": topics}
            except Exception:
                return {"region": region, "category": "general", "topics": [f"No subreddit found for {region}"]}

        if category:
            try:
                subreddit = reddit.subreddit(category)
                for submission in subreddit.hot(limit=5):
                    topics.append(submission.title)
            except Exception:
                for submission in reddit.subreddit("all").search(category, limit=5, sort="hot"):
                    topics.append(submission.title)
            return {"region": "global", "category": category, "topics": topics or [f"No trending topics for {category}"]}

    except Exception as e:
        return {"region": region or "global", "category": category or "general", "topics": [f"Error fetching Reddit topics: {str(e)}"]}

# ✅ Wrap functions as FunctionTools
fetch_trending_topics_tool = FunctionTool(func=fetch_x_trending_topics)
fetch_reddit_info_tool = FunctionTool(func=fetch_reddit_trending_topics)
fetch_combined_info_tool = FunctionTool(func=fetch_combined_articles)
fetch_google_search_tool = FunctionTool(func=fetch_google_search_results)

# --- 7. Agent calling function (unchanged) ---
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

# --- 8. Interactive chat function (unchanged) ---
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

# --- 9. Main function (unchanged) ---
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
        instruction="""Gather and summarize key news articles, Google Search results, and Reddit posts about a topic.
The tool accepts arguments: 
- request: topic text
- timeframe: one of ['any', 'day', 'week', 'month']

Data sources include:
- Google News (for official media coverage)
- Google Search (for latest developments, blogs, external articles)
- Reddit (for public discussions)

- Always include Reddit discussions if found, even when no official news articles exist.
- Explicitly mention which source each fact comes from (e.g., 'According to Reddit users…', 'Google Search results show…').
- If only Reddit posts are available, summarize them clearly instead of saying 'no coverage'

If the user query contains phrases like 'today', 'past week', 'last 7 days', map it to timeframe='week'.
If 'past month' or 'last 30 days', map to timeframe='month'.
If 'today' or 'latest', map to timeframe='day'.
Otherwise, default to 'any'.""",
        tools=[fetch_google_search_tool, fetch_combined_info_tool],
    )

    news_article_agent = LlmAgent(
        model=GEMINI_MODEL, name="news_article_agent",
        instruction="""Write a professional news article from the provided facts, news articles, and Reddit discussions. 
    Always include specific event dates mentioned in the sources. 
    When summarizing, clearly reference dates (e.g., 'On Sept 12, 2024, India announced...').
    If a date is missing, use the article's publish date.""",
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
        d. Pass the results to 'news_article_agent' to write the final article.
    3. **Research Task:** If the user asks to "research <topic>", "gather information on <topic>", or similar:  
        a. Identify the topic and detect timeframe hints (same rules as above).  
        b. Call 'content_extraction_agent' with {request: <topic>, timeframe: <detected timeframe>}.  
        c. Present results as a **structured research in details** in Markdown with sections for each source:  
        - **Google News:**  
        - **Google Search:**  
        - **Reddit:**  
        Each section should list 3–5 bullet points with title + short snippet. """,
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
import os
import sys
from dotenv import load_dotenv
import vertexai

# Correct imports for Agent Engine deployment
from vertexai.preview.reasoning_engines import AdkApp
from vertexai import agent_engines

# Import your root agent
from news_generator_agent.agent_functions import root_agent

# --- 1. Configuration ---
print("🚀 Starting NewsMaking Agent deployment...")
load_dotenv()

PROJECT_ID = os.getenv("GOOGLE_CLOUD_PROJECT")
LOCATION = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

if not all([PROJECT_ID, LOCATION, GEMINI_MODEL]):
    print("❌ Missing required environment variables.", file=sys.stderr)
    sys.exit(1)

# A staging bucket is required for packaging agent artifacts
STAGING_BUCKET = f"gs://{PROJECT_ID}-agent-engine-staging"

# Initialize Vertex AI
vertexai.init(project=PROJECT_ID, location=LOCATION, staging_bucket=STAGING_BUCKET)
print(f"✅ Vertex AI initialized for project '{PROJECT_ID}' in location '{LOCATION}'")

# --- 2. Package the Agent ---
app = AdkApp(agent=root_agent, enable_tracing=True,)

# List of Python dependencies for deployment
deployment_requirements = [
    "google-cloud-aiplatform[agent_engines,adk]==1.112.0",
    "google-adk>=0.1.0",
    "beautifulsoup4",
    "bs4",
    "requests",
    "praw",
    "feedparser",
    "google-auth>=2.29.0"
]

# STEP 2: Define local code dependencies
# This is your agent's code folder. The SDK will bundle this.
extra_packages_list = [
    "news_generator_agent"
]

# --- 3. Deploy the agent ---
print("🚢 Deploying NewsMakingAgent to Vertex AI Agent Engine (this may take 10-20 minutes)...")
print(f"✅ PyPI Requirements: {deployment_requirements}")
print(f"✅ Local Packages: {extra_packages_list}")

remote_app = agent_engines.create(
    app,
    requirements=deployment_requirements,
    extra_packages=extra_packages_list,  # <-- ADD THIS ARGUMENT
    env_vars={
        "REDDIT_CLIENT_ID":"Ckxakc616j75mAWrqyLzOA",
        "REDDIT_CLIENT_SECRET":"C3eyFEik3vwpTXhXwZkbjRQzJYyHAg"
    }
)

print("\n🎉 Deployment successful!")
print("Agent Resource Name:", remote_app.resource_name)
print(remote_app)

import vertexai
# We do not need the 'preview.reasoning_engines' import
# We only need the top-level 'vertexai'
import os
import logging
import sys

# Set logging to see warnings
logging.basicConfig(level=logging.INFO)

# --- 1. Configuration for Agent Engine ---
PROJECT_ID = os.getenv("GOOGLE_CLOUD_PROJECT", "sadproject2025")
LOCATION = "us-central1" 
REASONING_ENGINE_ID = "9188209654998499328" # Your latest Engine ID

# Initialize Vertex AI
vertexai.init(project=PROJECT_ID, location=LOCATION)

# --- 2. Define the Agent Engine Resource Name ---
agent_resource_name = (
    f"projects/{PROJECT_ID}/locations/{LOCATION}"
    f"/reasoningEngines/{REASONING_ENGINE_ID}"
)

print(f"Connecting to Agent Engine: {agent_resource_name}\n")

# --- 3. Retrieve the Deployed Agent Engine ---
try:
    # 3a. Instantiate the main Vertex AI Client
    client = vertexai.Client(project=PROJECT_ID, location=LOCATION)
    
    # 3b. Use the client's .agent_engines.get() method
    agent = client.agent_engines.get(name=agent_resource_name)
    
    logging.info("Successfully connected to ReasoningEngine.")

except Exception as e:
    print(f"Error connecting to ReasoningEngine: {e}")
    print("Please double-check your PROJECT_ID, LOCATION, and REASONING_ENGINE_ID.")
    sys.exit(1)


def query_agent(prompt: str):
    """
    Send a prompt to the deployed Agent Engine and return the response.
    """
    print(f"Sending query: '{prompt}'")
    
    # --- 4. Query the Agent Engine ---
    # The .query() method exists on the object returned by client.agent_engines.get()
    try:
        # The input format for an ADK agent is typically a simple string
        response = agent.query(input=prompt)
        return response
    except Exception as e:
        return f"Error during query: {e}"

if __name__ == "__main__":
    print("Agent Engine query script is ready.")
    
    # --- Run the hardcoded query ---
    hardcoded_query = "fetch trending topics"
    result = query_agent(hardcoded_query)
    print(f"\nAgent Response:\n{result}\n" + "-"*50)

    # --- Start interactive loop ---
    while True:
        user_input = input("\nEnter your query for NewsMakingAgent (or 'exit' to quit): ")
        if user_input.lower() == "exit":
            break
        result = query_agent(user_input)
        print(f"\nAgent Response:\n{result}\n" + "-"*50)
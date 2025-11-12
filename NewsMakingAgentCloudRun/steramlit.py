# ui.py
import streamlit as st
from agent import run_agent_query as run_agent

# Page config
st.set_page_config(
    page_title="News Generator Agent",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# Enhanced CSS with vivid professional colors
st.markdown("""
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
        
        * {
            font-family: 'Inter', sans-serif;
        }
        
        .main > div {
            padding-top: 2rem;
        }
        
        /* Keep default Streamlit background */
        
        .output-box {
            background: linear-gradient(145deg, #ffffff, #f8fafc);
            padding: 25px;
            border-radius: 16px;
            min-height: 500px;
            max-height: 650px;
            overflow-y: auto;
            border: 2px solid #667eea;
            box-shadow: 
                0 10px 25px rgba(102, 126, 234, 0.15),
                inset 0 1px 0 rgba(255,255,255,0.8);
            white-space: pre-wrap;
            color: #1a202c;
            font-size: 15px;
            line-height: 1.7;
        }
        
        .title {
            font-size: 42px;
            font-weight: 700;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 50%, #f093fb 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
            margin-bottom: 8px;
            text-align: center;
            letter-spacing: -0.5px;
            text-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }
        
        .sub-title {
            font-size: 18px;
            color: #64748b;
            text-align: center;
            margin-bottom: 40px;
            font-weight: 400;
        }
        
        .section-title {
            font-size: 22px;
            font-weight: 600;
            background: linear-gradient(135deg, #667eea, #764ba2);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            margin-bottom: 20px;
            margin-top: 0;
            padding: 15px 0;
            position: relative;
        }
        
        .section-title:after {
            content: '';
            position: absolute;
            bottom: 0;
            left: 0;
            width: 60px;
            height: 3px;
            background: linear-gradient(135deg, #667eea, #764ba2);
            border-radius: 2px;
        }
        
        /* Target the first column container for config panel styling */
        div[data-testid="column"]:first-child > div > div > div {
            background: linear-gradient(145deg, #ffffff, #f8fafc);
            border-radius: 16px;
            padding: 25px;
            box-shadow: 
                0 8px 20px rgba(102, 126, 234, 0.1),
                inset 0 1px 0 rgba(255,255,255,0.8);
            border: 1px solid #e2e8f0;
        }
        
        .stButton>button {
            width: 100%;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            font-size: 16px;
            font-weight: 600;
            border-radius: 12px;
            padding: 14px 20px;
            transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
            border: none;
            box-shadow: 
                0 8px 25px rgba(102, 126, 234, 0.4),
                inset 0 1px 0 rgba(255,255,255,0.2);
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }
        
        .stButton>button:hover {
            background: linear-gradient(135deg, #5a67d8 0%, #6b46c1 100%);
            transform: translateY(-2px);
            box-shadow: 
                0 12px 35px rgba(102, 126, 234, 0.5),
                inset 0 1px 0 rgba(255,255,255,0.2);
        }
        
        .stButton>button:active {
            transform: translateY(0);
        }
        
        /* Enhanced Input Styling */
        .stTextInput>div>div>input {
            border-radius: 10px;
            border: 2px solid #e2e8f0;
            background: linear-gradient(145deg, #ffffff, #f8fafc);
            color: #1a202c;
            font-size: 14px;
            padding: 12px 16px;
            transition: all 0.3s ease;
            box-shadow: 0 2px 4px rgba(0,0,0,0.04);
        }
        
        .stTextInput>div>div>input:focus {
            border-color: #667eea;
            box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.1);
            outline: none;
        }
        
        .stSelectbox>div>div>select {
            border-radius: 10px;
            border: 2px solid #e2e8f0;
            background: linear-gradient(145deg, #ffffff, #f8fafc);
            color: #1a202c;
            font-size: 14px;
            padding: 12px 16px;
            transition: all 0.3s ease;
            box-shadow: 0 2px 4px rgba(0,0,0,0.04);
        }
        
        .stSelectbox>div>div>select:focus {
            border-color: #667eea;
            box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.1);
            outline: none;
        }
        
        /* Form styling */
        .stForm {
            border: none;
            box-shadow: none;
            background: transparent;
        }
        
        /* Loading spinner enhancement */
        .stSpinner > div {
            border-top-color: #667eea !important;
        }
        
        /* Scrollbar styling */
        .output-box::-webkit-scrollbar {
            width: 8px;
        }
        
        .output-box::-webkit-scrollbar-track {
            background: #f1f5f9;
            border-radius: 4px;
        }
        
        .output-box::-webkit-scrollbar-thumb {
            background: linear-gradient(135deg, #667eea, #764ba2);
            border-radius: 4px;
        }
        
        .output-box::-webkit-scrollbar-thumb:hover {
            background: linear-gradient(135deg, #5a67d8, #6b46c1);
        }
        
        /* Labels styling */
        .stTextInput>label, .stSelectbox>label {
            color: #374151 !important;
            font-weight: 500 !important;
            font-size: 14px !important;
            margin-bottom: 8px !important;
        }
        
        /* Responsive design */
        @media (max-width: 768px) {
            .title {
                font-size: 32px;
            }
            .section-title {
                font-size: 20px;
            }
            .config-panel, .output-box {
                padding: 20px;
            }
        }
    </style>
""", unsafe_allow_html=True)

# ---- HEADER ----
st.markdown("<div class='title'>📰 News Generator Agent</div>", unsafe_allow_html=True)
st.markdown("<div class='sub-title'>Generate professional articles and Reddit insights with AI-powered intelligence</div>", unsafe_allow_html=True)

# Two-column layout with custom spacing
col1, col2 = st.columns([1, 2], gap="large")

# --- LEFT COLUMN ---
with col1:
    # Create a container and apply styling via CSS class targeting
    config_container = st.container()
    with config_container:
        st.markdown("<div class='section-title'>⚙️ Configure Agent</div>", unsafe_allow_html=True)

        with st.form("input_form"):
            task = st.selectbox(
                "Task", 
                ["Create a news article", "Fetch Trending Topics"],
                help="Choose the type of content you want to generate"
            )
            
            topic = st.text_input(
                "Topic", 
                placeholder="e.g. Health, AI trends, Technology",
                help="Enter the main topic or subject area"
            )
            
            timeframe = st.selectbox(
                "Timeframe", 
                ["current", "past week", "past month"],
                help="Select the time period for content generation"
            )
            
            submitted = st.form_submit_button("🚀 Generate Content")

# --- RIGHT COLUMN ---
with col2:
    st.markdown("<div class='section-title'>📊 Generated Insights</div>", unsafe_allow_html=True)
    output_placeholder = st.empty()

    if submitted:
        with st.spinner("⏳ Generating insights..."):
            query = f"Task: {task}\nTopic: {topic}\nTimeframe: {timeframe}"
            result = run_agent(query)

        with output_placeholder.container():
            cleaned = result.strip()
            st.markdown(f"<div class='output-box'>{cleaned}</div>", unsafe_allow_html=True)
    else:
        with output_placeholder.container():
            st.markdown("""
                <div class='output-box'>
                    <div style='text-align: center; padding: 50px 0; color: #64748b;'>
                        <div style='font-size: 48px; margin-bottom: 20px;'>🎯</div>
                        <div style='font-size: 18px; font-weight: 500; margin-bottom: 10px;'>Ready to Generate</div>
                        <div style='font-size: 14px;'>Configure your settings and run the agent to see results here.</div>
                    </div>
                </div>
            """, unsafe_allow_html=True)
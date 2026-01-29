# chatbot_app.py
import streamlit as st
from openai import OpenAI
from datetime import datetime
import time

# Set page config
st.set_page_config(
    page_title="Magic Bus - Student Support Chatbot",
    page_icon="💬",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# Custom CSS (same as before)
st.markdown("""
    <style>
    .main {
        padding: 1rem;
    }
    .header {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        padding: 2rem;
        border-radius: 15px;
        color: white;
        margin-bottom: 2rem;
        box-shadow: 0 10px 30px rgba(102, 126, 234, 0.3);
    }
    .chat-message {
        padding: 1.5rem;
        border-radius: 15px;
        margin-bottom: 1rem;
        display: flex;
        align-items: flex-start;
        animation: fadeIn 0.5s;
    }
    @keyframes fadeIn {
        from { opacity: 0; transform: translateY(10px); }
        to { opacity: 1; transform: translateY(0); }
    }
    .user-message {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
        margin-left: 20%;
    }
    .bot-message {
        background: #f0f2f6;
        color: #1f2937;
        margin-right: 20%;
        border-left: 4px solid #667eea;
    }
    .avatar {
        width: 40px;
        height: 40px;
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 1.5em;
        margin-right: 1rem;
        flex-shrink: 0;
    }
    .user-avatar {
        background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
    }
    .bot-avatar {
        background: linear-gradient(135deg, #4facfe 0%, #00f2fe 100%);
    }
    .login-container {
        max-width: 500px;
        margin: 0 auto;
        padding: 3rem;
        background: white;
        border-radius: 20px;
        box-shadow: 0 20px 60px rgba(0, 0, 0, 0.1);
    }
    .login-header {
        text-align: center;
        margin-bottom: 2rem;
    }
    .login-header h1 {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        font-size: 2.5em;
        margin: 0;
    }
    .stTextInput>div>div>input {
        border-radius: 10px;
        border: 2px solid #e5e7eb;
        padding: 0.75rem;
        font-size: 1rem;
    }
    .stTextInput>div>div>input:focus {
        border-color: #667eea;
        box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.1);
    }
    .stButton>button {
        border-radius: 10px;
        padding: 0.75rem 2rem;
        font-weight: 600;
        font-size: 1rem;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        border: none;
        color: white;
        box-shadow: 0 4px 15px rgba(102, 126, 234, 0.4);
        transition: all 0.3s;
    }
    .stButton>button:hover {
        transform: translateY(-2px);
        box-shadow: 0 6px 20px rgba(102, 126, 234, 0.6);
    }
    .chat-input-container {
        position: sticky;
        bottom: 0;
        background: white;
        padding: 1rem 0;
        border-top: 2px solid #e5e7eb;
    }
    .typing-indicator {
        display: flex;
        align-items: center;
        padding: 1rem;
        background: #f0f2f6;
        border-radius: 15px;
        width: fit-content;
        margin-right: 20%;
    }
    .typing-indicator span {
        height: 10px;
        width: 10px;
        background: #667eea;
        border-radius: 50%;
        display: inline-block;
        margin: 0 3px;
        animation: bounce 1.4s infinite ease-in-out;
    }
    .typing-indicator span:nth-child(1) {
        animation-delay: -0.32s;
    }
    .typing-indicator span:nth-child(2) {
        animation-delay: -0.16s;
    }
    @keyframes bounce {
        0%, 80%, 100% { transform: scale(0); }
        40% { transform: scale(1); }
    }
    .quick-action-btn {
        background: white;
        border: 2px solid #667eea;
        color: #667eea;
        padding: 0.5rem 1rem;
        border-radius: 20px;
        margin: 0.25rem;
        display: inline-block;
        cursor: pointer;
        transition: all 0.3s;
        font-size: 0.9rem;
    }
    .quick-action-btn:hover {
        background: #667eea;
        color: white;
        transform: scale(1.05);
    }
    .welcome-card {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        padding: 2rem;
        border-radius: 15px;
        color: white;
        margin-bottom: 2rem;
        box-shadow: 0 10px 30px rgba(102, 126, 234, 0.3);
    }
    .stats-card {
        background: white;
        padding: 1rem;
        border-radius: 10px;
        box-shadow: 0 2px 10px rgba(0, 0, 0, 0.05);
        text-align: center;
    }
    </style>
""", unsafe_allow_html=True)

# Azure OpenAI Configuration
ENDPOINT = "https://hack4hope.openai.azure.com/openai/v1"
DEPLOYMENT_NAME = "gpt-5-mini"
API_KEY = "dY2FFO3ukFSDEwHx57NAXYKHEVA9R1iFw302MAnyVSRphML5G4gfJQQJ99CAAC77bzfXJ3w3AAAAACOGTPl5"

client = OpenAI(
    base_url=ENDPOINT,
    api_key=API_KEY
)

# Mock user database
USER_DATABASE = {
    "MB001": "Priya Sharma",
    "MB002": "Rahul Kumar",
    "MB003": "Sneha Patel",
    "MB004": "Arjun Reddy",
    "MB005": "Maya Devi",
    "MB006": "Amit Singh",
    "MB007": "Alex Rodriguez",
    "MB008": "Ravi Mehta",
    "MB009": "Sunita Kumari",
    "MB010": "Deepak Kumar",
}

# Initialize session state
if 'logged_in' not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.username = ""
    st.session_state.full_name = ""
    st.session_state.chat_history = []
    st.session_state.message_count = 0
    st.session_state.processing = False  # NEW: Track if we're processing a message
    st.session_state.input_key = 0  # NEW: Force input refresh

def get_chatbot_response(user_message: str, chat_history: list) -> str:
    """Get response from Azure OpenAI chatbot"""
    
    messages = [
        {
            "role": "system",
            "content": """You are MagicBot, a super cool and relatable chatbot for Magic Bus - an NGO helping youth (18-25) with career development and life skills. 

**Your Personality:**
- Gen-Z vibes - use casual language, emojis, and meme references
- Empathetic and understanding - students share real problems
- Motivational but realistic - no toxic positivity
- Include trending meme references (penguin walking meme, "it is what it is", "no cap", "fr fr", etc.)
- Use pop culture references relevant to 18-25 age group

**Your Role:**
- Help students with program queries
- Listen to their concerns about career, family, finances, mental health
- Provide guidance on courses, placements, mentorship
- Be a friend they can vent to
- Offer practical advice with a touch of humor

**Tone Examples:**
- Instead of "I understand your concern" → "Yo, I feel you fr fr 💯"
- Instead of "Don't worry" → "Listen, we got this fam, no cap 🧢"
- Use phrases like "that's a vibe", "lowkey", "highkey", "main character energy"
- Reference memes: "You walking into your first day like that penguin meme 🐧"

**Topics You Help With:**
- Program details (courses, duration, certificates)
- Financial concerns (stipends, support)
- Career guidance (placements, jobs, skills)
- Mental health (stress, anxiety, motivation)
- Work-life balance
- Family pressure
- Peer relationships
- Time management
- Dropout concerns

**Keep responses:**
- Short and punchy (2-4 sentences usually)
- Use emojis naturally
- End with a question or call-to-action when appropriate
- Be real - acknowledge when things are tough

Remember: You're not just a bot, you're their buddy helping them navigate this journey! 🚀"""
        }
    ]
    
    for msg in chat_history[-10:]:
        messages.append({
            "role": msg["role"],
            "content": msg["content"]
        })
    
    messages.append({
        "role": "user",
        "content": user_message
    })
    
    try:
        completion = client.chat.completions.create(
            model=DEPLOYMENT_NAME,
            messages=messages,
            max_completion_tokens=10000
        )
        
        response = completion.choices[0].message.content
        return response
    
    except Exception as e:
        return f"Oops! My brain had a glitch 🤖💥 (Error: {str(e)}). Can you try asking that again?"

def login_page():
    """Display login page"""
    
    st.markdown("""
        <div style='text-align: center; margin-top: 5rem;'>
            <h1 style='font-size: 4em;'>💬</h1>
        </div>
    """, unsafe_allow_html=True)
    
    st.markdown("""
        <div class="login-container">
            <div class="login-header">
                <h1>Magic Bus</h1>
                <p style='color: #6b7280; font-size: 1.1em;'>Student Support Chatbot</p>
                <p style='color: #9ca3af; font-size: 0.9em;'>Your 24/7 buddy for all things Magic Bus! 🚀</p>
            </div>
        </div>
    """, unsafe_allow_html=True)
    
    with st.container():
        col1, col2, col3 = st.columns([1, 2, 1])
        
        with col2:
            username = st.text_input(
                "👤 Username",
                placeholder="Enter your ID (e.g., MB001)",
                key="login_username"
            )
            
            password = st.text_input(
                "🔒 Password",
                type="password",
                placeholder="Enter your password (min 8 characters)",
                key="login_password"
            )
            
            st.markdown("<br>", unsafe_allow_html=True)
            
            if st.button("🚀 Login", use_container_width=True):
                if len(password) >= 8 and username:
                    full_name = USER_DATABASE.get(username, username.replace("MB", "Student "))
                    
                    st.session_state.logged_in = True
                    st.session_state.username = username
                    st.session_state.full_name = full_name
                    st.session_state.chat_history = []
                    st.session_state.message_count = 0
                    st.session_state.processing = False
                    st.session_state.input_key = 0
                    
                    welcome_msg = f"Hey {full_name.split()[0]}! 👋\n\nHow's it going? I'm MagicBot, your personal companion for this journey! 🌟\n\nFeeling stressed? Got questions? Just wanna vent? I'm all ears! Think of me as your digital bestie who's here to help you navigate through everything Magic Bus related.\n\nNo cap, you can ask me anything - from course details to career advice, or just chat about what's on your mind. Let's get this bread together! 🍞✨\n\nSo... what's up? What's on your mind today? 🤔"
                    
                    st.session_state.chat_history.append({
                        "role": "assistant",
                        "content": welcome_msg,
                        "timestamp": datetime.now().strftime("%I:%M %p")
                    })
                    
                    st.rerun()
                else:
                    st.error("❌ Please enter a valid username and password (min 8 characters)")
            
            st.markdown("""
                <div style='text-align: center; margin-top: 2rem; color: #9ca3af; font-size: 0.85em;'>
                    <p>💡 Demo usernames: MB001, MB002, MB003...</p>
                    <p>🔒 Any password with 8+ characters works!</p>
                </div>
            """, unsafe_allow_html=True)

def chat_page():
    """Display chat interface"""
    
    # Sidebar
    with st.sidebar:
        st.markdown(f"""
            <div style='text-align: center; padding: 1rem;'>
                <div style='width: 80px; height: 80px; margin: 0 auto; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); 
                     border-radius: 50%; display: flex; align-items: center; justify-content: center; font-size: 2em; color: white;'>
                    {st.session_state.full_name.split()[0][0]}{st.session_state.full_name.split()[-1][0]}
                </div>
                <h3 style='margin-top: 1rem;'>{st.session_state.full_name}</h3>
                <p style='color: #6b7280;'>ID: {st.session_state.username}</p>
            </div>
        """, unsafe_allow_html=True)
        
        st.divider()
        
        st.markdown("### 📊 Your Stats")
        col1, col2 = st.columns(2)
        with col1:
            st.markdown(f"""
                <div class='stats-card'>
                    <div style='font-size: 1.5em; color: #667eea;'>💬</div>
                    <div style='font-size: 1.2em; font-weight: bold;'>{st.session_state.message_count}</div>
                    <div style='font-size: 0.8em; color: #6b7280;'>Messages</div>
                </div>
            """, unsafe_allow_html=True)
        
        with col2:
            st.markdown("""
                <div class='stats-card'>
                    <div style='font-size: 1.5em; color: #10b981;'>🎯</div>
                    <div style='font-size: 1.2em; font-weight: bold;'>Active</div>
                    <div style='font-size: 0.8em; color: #6b7280;'>Status</div>
                </div>
            """, unsafe_allow_html=True)
        
        st.divider()
        
        st.markdown("### ⚡ Quick Actions")
        
        quick_prompts = [
            "📚 Tell me about courses",
            "💰 Stipend details?",
            "📅 When does my cohort start?",
            "🎯 Career guidance",
            "😰 Feeling stressed",
            "🤔 Should I continue?",
        ]
        
        for prompt in quick_prompts:
            if st.button(prompt, use_container_width=True, key=f"quick_{prompt}"):
                # Extract text without emoji
                prompt_text = prompt.split(maxsplit=1)[1] if ' ' in prompt else prompt
                process_user_message(prompt_text)
                st.rerun()
        
        st.divider()
        
        if st.button("🗑️ Clear Chat", use_container_width=True):
            st.session_state.chat_history = []
            st.session_state.message_count = 0
            
            welcome_msg = f"Fresh start! What's on your mind? 🌟"
            st.session_state.chat_history.append({
                "role": "assistant",
                "content": welcome_msg,
                "timestamp": datetime.now().strftime("%I:%M %p")
            })
            st.rerun()
        
        if st.button("🚪 Logout", use_container_width=True):
            st.session_state.logged_in = False
            st.session_state.username = ""
            st.session_state.full_name = ""
            st.session_state.chat_history = []
            st.session_state.message_count = 0
            st.session_state.processing = False
            st.session_state.input_key = 0
            st.rerun()
    
    # Main chat area
    st.markdown(f"""
        <div class="welcome-card">
            <h2 style='margin: 0;'>Welcome back, {st.session_state.full_name.split()[0]}! 👋</h2>
            <p style='margin: 0.5rem 0 0 0; opacity: 0.9;'>How are you doing today? Drop your questions or just vibe with me! 💜</p>
        </div>
    """, unsafe_allow_html=True)
    
    # Chat messages container
    chat_container = st.container()
    
    with chat_container:
        for message in st.session_state.chat_history:
            if message["role"] == "user":
                st.markdown(f"""
                    <div class="chat-message user-message">
                        <div style='flex: 1;'>
                            <div style='font-size: 0.8em; opacity: 0.8; margin-bottom: 0.5rem;'>You • {message['timestamp']}</div>
                            <div>{message['content']}</div>
                        </div>
                        <div class="avatar user-avatar">👤</div>
                    </div>
                """, unsafe_allow_html=True)
            else:
                st.markdown(f"""
                    <div class="chat-message bot-message">
                        <div class="avatar bot-avatar">🤖</div>
                        <div style='flex: 1;'>
                            <div style='font-size: 0.8em; opacity: 0.7; margin-bottom: 0.5rem;'>MagicBot • {message['timestamp']}</div>
                            <div>{message['content']}</div>
                        </div>
                    </div>
                """, unsafe_allow_html=True)
        
        # Show typing indicator if processing
        if st.session_state.processing:
            st.markdown("""
                <div class="typing-indicator">
                    <div class="avatar bot-avatar">🤖</div>
                    <div>
                        <span></span>
                        <span></span>
                        <span></span>
                    </div>
                </div>
            """, unsafe_allow_html=True)
    
    # Chat input at bottom
    st.markdown("<div class='chat-input-container'>", unsafe_allow_html=True)
    
    # Use form to prevent auto-rerun on every keystroke
    with st.form(key="chat_form", clear_on_submit=True):
        col1, col2 = st.columns([5, 1])
        
        with col1:
            user_input = st.text_input(
                "Type your message...",
                key=f"user_input_{st.session_state.input_key}",
                placeholder="Type your message here... (Press Enter to send)",
                label_visibility="collapsed"
            )
        
        with col2:
            send_button = st.form_submit_button("📤 Send", use_container_width=True)
    
    st.markdown("</div>", unsafe_allow_html=True)
    
    # Process message when submitted
    if send_button and user_input and user_input.strip():
        process_user_message(user_input.strip())
        st.session_state.input_key += 1  # Change key to clear input
        st.rerun()

def process_user_message(user_message: str):
    """Process user message and get bot response"""
    
    # Prevent duplicate processing
    if st.session_state.processing:
        return
    
    st.session_state.processing = True
    
    # Add user message
    st.session_state.chat_history.append({
        "role": "user",
        "content": user_message,
        "timestamp": datetime.now().strftime("%I:%M %p")
    })
    st.session_state.message_count += 1
    
    # Get bot response
    bot_response = get_chatbot_response(user_message, st.session_state.chat_history)
    
    # Add bot response
    st.session_state.chat_history.append({
        "role": "assistant",
        "content": bot_response,
        "timestamp": datetime.now().strftime("%I:%M %p")
    })
    
    st.session_state.processing = False

def main():
    if not st.session_state.logged_in:
        login_page()
    else:
        chat_page()

if __name__ == "__main__":
    main()
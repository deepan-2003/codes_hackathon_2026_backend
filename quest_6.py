# app.py
import streamlit as st
import pandas as pd
from datetime import datetime
import time
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from io import BytesIO
import json
import base64
from deep_translator import GoogleTranslator
from functools import lru_cache

# Set page config
st.set_page_config(
    page_title="Magic Bus - Candidate Assessment",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# Custom CSS
st.markdown("""
    <style>
    .main {
        padding: 2rem;
    }
    .header {
        background: linear-gradient(135deg, #1e3a5f 0%, #0ea5e9 100%);
        padding: 2rem;
        border-radius: 10px;
        color: white;
        margin-bottom: 2rem;
    }
    .question-container {
        background: #f8f9fa;
        padding: 1.5rem;
        border-radius: 8px;
        margin: 1rem 0;
        border-left: 4px solid #0ea5e9;
    }
    .progress-bar {
        background: #e0e0e0;
        border-radius: 10px;
        height: 8px;
        margin: 1rem 0;
    }
    .progress-fill {
        background: linear-gradient(90deg, #0ea5e9, #22c55e);
        height: 100%;
        border-radius: 10px;
    }
    .success-message {
        background: #d4edda;
        border: 1px solid #c3e6cb;
        color: #155724;
        padding: 1rem;
        border-radius: 5px;
        margin: 1rem 0;
    }
    .info-box {
        background: #d1ecf1;
        border: 1px solid #bee5eb;
        color: #0c5460;
        padding: 1rem;
        border-radius: 5px;
        margin: 1rem 0;
    }
    .risk-low {
        background: #d4edda;
        border: 2px solid #28a745;
        color: #155724;
        padding: 1.5rem;
        border-radius: 8px;
        margin: 1rem 0;
    }
    .risk-moderate {
        background: #fff3cd;
        border: 2px solid #ffc107;
        color: #856404;
        padding: 1.5rem;
        border-radius: 8px;
        margin: 1rem 0;
    }
    .risk-high {
        background: #f8d7da;
        border: 2px solid #f5c6cb;
        color: #721c24;
        padding: 1.5rem;
        border-radius: 8px;
        margin: 1rem 0;
    }
    .risk-critical {
        background: #f5c6cb;
        border: 2px solid #dc3545;
        color: #721c24;
        padding: 1.5rem;
        border-radius: 8px;
        margin: 1rem 0;
    }
    .language-selector {
        position: fixed;
        top: 60px;
        right: 20px;
        z-index: 999;
    }
    .scenario-badge {
        background: #fff3cd;
        border: 2px solid #ffc107;
        padding: 1rem;
        border-radius: 8px;
        margin: 1rem 0;
    }
    .document-upload-box {
        background: #e8f5e9;
        border: 2px solid #4caf50;
        padding: 1rem;
        border-radius: 8px;
        margin: 1rem 0;
    }
    .personal-info-card {
        background: #f3e5f5;
        border: 2px solid #9c27b0;
        padding: 1.5rem;
        border-radius: 8px;
        margin: 1rem 0;
    }
    .aadhar-upload-box {
        background: #fff3e0;
        border: 2px solid #ff9800;
        padding: 1rem;
        border-radius: 8px;
        margin: 1rem 0;
    }
    </style>
""", unsafe_allow_html=True)

# Language codes mapping
LANGUAGE_CODES = {
    "English": "en",
    "Hindi": "hi",
    "Tamil": "ta",
    "Telugu": "te",
    "Kannada": "kn"
}

# Cached translation function to avoid repeated API calls
@lru_cache(maxsize=2000)
def translate_text(text, target_lang):
    """Translate text with caching and emoji preservation"""
    if target_lang == "English" or not text or text.strip() == "":
        return text
    
    # List of common emojis to preserve
    emojis = ["🎓", "🚀", "💡", "🤝", "🎯", "💼", "🏢", "🌟", "🌍", 
              "🔥", "💪", "👍", "🤔", "⏸️", "❌", "📅", "⚖️", 
              "🔄", "😰", "👨‍👩‍👧‍👦", "👥", "🤷", "😔", "👨‍🏫", "💻", 
              "📚", "💰", "⚠️", "😟", "🆘", "🏆", "💵", "🌱", "❤️",
              "🔍", "📞", "🚪", "📈", "✅", "🤐", "🙏",
              "👂", "😠", "😊", "💬", "🏥", "🙋", "⬅️", "➡️",
              "📊", "📌", "📋", "💾", "📥", "📄", "♿", "🏳️‍🌈",
              "👨‍👧", "🔷", "📤", "🟢", "🟡", "🟠", "🔴"]
    
    try:
        # Extract emoji prefix
        emoji_prefix = ""
        clean_text = text
        
        for emoji in emojis:
            if text.startswith(emoji):
                emoji_prefix = emoji + " "
                clean_text = text[len(emoji):].strip()
                break
        
        # Don't translate if text is too short or only contains special characters
        if len(clean_text.strip()) < 2:
            return text
        
        # Get language code
        lang_code = LANGUAGE_CODES.get(target_lang, "en")
        
        # Translate
        translator = GoogleTranslator(source='en', target=lang_code)
        translated = translator.translate(clean_text)
        
        return emoji_prefix + translated
    
    except Exception as e:
        # If translation fails, return original text
        print(f"Translation error: {e}")
        return text

# Base English translations
BASE_TRANSLATIONS = {
    "app_title": "🎓 Magic Bus - Candidate Assessment",
    "app_subtitle": "Help us understand you better and find the perfect learning path for your success!",
    "lets_start": "📝 Let's Get Started!",
    "intro_text": "We'd love to know who you are. This helps us personalize your experience.",
    "name_label": "What's your name?",
    "name_placeholder": "Enter your full name",
    "phone_label": "What's your phone number?",
    "phone_placeholder": "Enter your 10-digit phone number",
    "aadhar_label": "📄 Upload Aadhar Card",
    "aadhar_instruction": "Please upload your Aadhar card (PDF, JPG, JPEG, PNG - Max 5MB)",
    "education_label": "📚 Educational Qualifications",
    "education_placeholder": "e.g., B.Tech Computer Science, 12th Pass, Diploma in...",
    "skills_label": "💼 Skills",
    "skills_placeholder": "e.g., Python, Communication, Excel, Digital Marketing...",
    "interests_label": "🌟 Other Interests (apart from your domain)",
    "interests_placeholder": "e.g., Photography, Music, Social Work, Sports...",
    "category_label": "Select Your Category",
    "category_first_gen": "📚 First Generation Learner",
    "category_lgbtq": "🏳️‍🌈 LGBTQ+",
    "category_disability": "♿ Person with Disability",
    "category_single_parent": "👨‍👧 Single Parent",
    "category_economically_backward": "💰 Economically Backward",
    "category_other": "🔷 Other",
    "upload_documents": "📤 Upload Supporting Documents",
    "upload_instruction": "Please upload relevant certificates/proof documents (PDF, JPG, PNG - Max 5MB)",
    "upload_success": "✅ Document uploaded successfully!",
    "aadhar_upload_success": "✅ Aadhar card uploaded successfully!",
    "personal_info_title": "👤 Personal Information",
    "start_btn": "Start Assessment",
    "error_message": "❌ Please enter your name and a valid phone number (at least 10 digits)",
    "aadhar_error": "❌ Please upload your Aadhar card",
    "education_error": "❌ Please enter your educational qualifications",
    "category_error": "❌ Please select a category",
    "document_error": "❌ Please upload supporting documents",
    "question_label": "Question",
    "progress_label": "Progress",
    "time_elapsed": "Time Elapsed",
    "select_answer": "Select your answer:",
    "prev_btn": "⬅️ Previous",
    "next_btn": "Next ➡️",
    "error_select": "❌ Please select an answer before proceeding",
    "completed_all": "🎉 You've completed all questions!",
    "view_results": "📊 View Results",
    "start_over": "🔄 Start Over",
    "results_title": "📊 Your Assessment Results",
    "risk_assessment": "Dropout Risk Assessment",
    "recommendation": "📌 Recommendation",
    "recommended_cohort": "🎯 Recommended Cohort",
    "cohort_desc": "Based on your responses, this cohort aligns best with your learning style, goals, and support needs.",
    "detailed_analysis": "📈 Detailed Analysis",
    "total_time": "Total Time",
    "avg_per_question": "Avg per Question",
    "questions_answered": "Questions Answered",
    "completion_rate": "Completion Rate",
    "response_summary": "📋 Your Responses",
    "export_section": "💾 Export Your Results",
    "download_excel": "📥 Download as Excel",
    "download_csv": "📥 Download as CSV",
    "next_steps": "🚀 Next Steps",
    "assessment_complete": "✅ Your assessment is complete!",
    "next_steps_text": """Here's what happens next:
1. Your results have been saved and will be reviewed by our team
2. You'll receive a personalized onboarding plan within 24 hours
3. You'll be assigned a mentor based on your profile
4. Your cohort will start on the scheduled date

**Questions?** Contact us at support@magicbus.org or call +91-XXXXX-XXXXX""",
    "new_assessment": "🔄 Start New Assessment",
    "q_category": "Category",
    "q_response": "Your Response",
    "q_time": "Time (sec)",
    "low_risk": "🟢 LOW RISK",
    "moderate_risk": "🟡 MODERATE RISK",
    "high_risk": "🟠 HIGH RISK",
    "critical_risk": "🔴 CRITICAL RISK",
    "low_risk_rec": "Excellent! You're well-prepared for success. Focus on maintaining momentum and helping peers.",
    "moderate_risk_rec": "Good potential! Work on strengthening your commitment and building a stronger support system.",
    "high_risk_rec": "Attention needed! Consider additional mentorship and support programs. We're here to help!",
    "critical_risk_rec": "Urgent support needed. We recommend 1-on-1 mentoring, regular check-ins, and personalized support.",
    "scenario_questions": "🎯 Scenario-Based Questions",
    "scenario_intro": "Let's understand how you handle real-life situations. These questions help us provide better support.",
    
    # Questions
    "q1": "Why do you want to join Magic Bus?",
    "q1_o1": "🚀 To build a career and earn better income",
    "q1_o2": "💡 To learn new skills and grow personally",
    "q1_o3": "🤝 To make a social impact in my community",
    "q1_o4": "🎯 All of the above",
    
    "q2": "Where do you see yourself in the next 10 years?",
    "q2_o1": "💼 Working in a stable corporate job with good salary",
    "q2_o2": "🏢 Running my own business or startup",
    "q2_o3": "🌟 Leading a team and making strategic decisions",
    "q2_o4": "🌍 Making a positive impact on society through my work",
    
    "q3": "How committed are you to completing this program?",
    "q3_o1": "🔥 100% committed, nothing will stop me",
    "q3_o2": "💪 Very committed, but life happens sometimes",
    "q3_o3": "👍 Somewhat committed, depends on circumstances",
    "q3_o4": "🤔 Not sure yet, still exploring",
    
    "q4": "When faced with a difficult challenge, what do you typically do?",
    "q4_o1": "💪 Push through and find solutions no matter what",
    "q4_o2": "🤝 Seek help from mentors or peers",
    "q4_o3": "⏸️ Take a break and come back to it later",
    "q4_o4": "❌ Give up and move on to something easier",
    
    "q5": "How do you manage your time between work, studies, and personal life?",
    "q5_o1": "📅 I have a structured plan and follow it strictly",
    "q5_o2": "⚖️ I balance things well, adapting as needed",
    "q5_o3": "🔄 I struggle but manage to juggle everything",
    "q5_o4": "😰 I find it very difficult to manage everything",
    
    "q6": "What's your support system like?",
    "q6_o1": "👨‍👩‍👧‍👦 Strong family support and encouragement",
    "q6_o2": "👥 Good friends and mentors who motivate me",
    "q6_o3": "🤷 Limited support, mostly self-reliant",
    "q6_o4": "😔 Facing family/personal challenges",
    
    "q7": "How do you prefer to learn?",
    "q7_o1": "👨‍🏫 Classroom/structured learning with instructors",
    "q7_o2": "💻 Online self-paced learning",
    "q7_o3": "🤝 Hands-on projects and practical experience",
    "q7_o4": "📚 Mix of everything depending on the topic",
    
    "q8": "What's your current financial situation?",
    "q8_o1": "💰 Financially stable, no major concerns",
    "q8_o2": "⚠️ Managing okay, but tight budget",
    "q8_o3": "😟 Struggling financially, need support",
    "q8_o4": "🆘 In financial crisis, urgent help needed",
    
    "q9": "What motivates you the most?",
    "q9_o1": "🏆 Recognition and achievement",
    "q9_o2": "💵 Financial rewards and stability",
    "q9_o3": "🌱 Personal growth and self-improvement",
    "q9_o4": "❤️ Helping others and making a difference",
    
    "q10": "If you face an obstacle in your learning journey, what would you do?",
    "q10_o1": "🔍 Research solutions and try different approaches",
    "q10_o2": "📞 Reach out to instructors/mentors immediately",
    "q10_o3": "⏸️ Pause and think about whether to continue",
    "q10_o4": "🚪 Consider dropping out and trying something else",
    
    "q11": "What's your primary career goal?",
    "q11_o1": "🚀 Quick job placement and income",
    "q11_o2": "📈 Long-term career growth and skill development",
    "q11_o3": "🎓 Further education/higher qualifications",
    "q11_o4": "🤷 Still exploring, not sure yet",
    
    "q12": "How consistent are you with your goals and commitments?",
    "q12_o1": "🎯 Very consistent, I follow through always",
    "q12_o2": "✅ Mostly consistent, occasional lapses",
    "q12_o3": "🔄 Inconsistent, I start many things but don't finish",
    "q12_o4": "😔 Struggle with consistency",
    
    "q13": "How comfortable are you working in groups and collaborating?",
    "q13_o1": "🌟 Love teamwork and group projects",
    "q13_o2": "👍 Comfortable, prefer it sometimes",
    "q13_o3": "🤐 Prefer working alone",
    "q13_o4": "😰 Anxious in group settings",
    
    "q14": "How do you handle feedback and criticism?",
    "q14_o1": "🙏 Welcome it, helps me improve",
    "q14_o2": "👂 Accept it, though sometimes it hurts",
    "q14_o3": "🤔 Take it with a grain of salt",
    "q14_o4": "😠 Get defensive or discouraged",
    
    "q15": "What does success mean to you?",
    "q15_o1": "💼 Good job, stable income, comfortable life",
    "q15_o2": "🏆 Being the best at what I do",
    "q15_o3": "🌍 Making a positive impact on society",
    "q15_o4": "😊 Being happy and fulfilled in life",
    
    "q16": "Scenario: Sana is in her 3rd month of the program. She's doing well academically but her father lost his job. Her family is facing financial difficulties. What should Sana do to minimize the impact on her learning?",
    "q16_o1": "🆘 Immediately drop out and find a job to support the family",
    "q16_o2": "💬 Talk to her mentor about the situation and explore financial aid options",
    "q16_o3": "⏸️ Take a break from the program temporarily to sort out family issues",
    "q16_o4": "🤝 Continue the program while finding part-time work to help the family",
    
    "q17": "Scenario: Arjun is struggling with the technical concepts in the program. He's feeling overwhelmed and considering quitting. His friends are also not supportive of his learning journey. How should Arjun handle this?",
    "q17_o1": "❌ Quit the program and find an easier path",
    "q17_o2": "🤐 Struggle alone without telling anyone about his difficulties",
    "q17_o3": "🙋 Speak to instructors, join study groups, and find supportive peers",
    "q17_o4": "😔 Continue silently and hope things improve on their own",
    
    "q18": "Scenario: Priya got an unexpected job offer from a company with good salary right in the middle of the program. The job starts in 2 weeks. She's unsure whether to take the job or complete the program first. What's the best approach?",
    "q18_o1": "💼 Immediately accept the job, practical experience is more valuable",
    "q18_o2": "📞 Negotiate with the employer for a later start date and complete the program",
    "q18_o3": "🤔 Discuss with mentors about the long-term benefits of completing the program",
    "q18_o4": "🚪 Reject the offer and focus entirely on the program",
    
    "q19": "Scenario: Vikram is doing great in the program but has health issues that sometimes prevent him from attending classes. He's worried about falling behind. What should he do?",
    "q19_o1": "😔 Silently struggle and hope his health improves",
    "q19_o2": "🏥 Inform instructors about his health situation and explore flexible learning options",
    "q19_o3": "❌ Drop out to focus on his health",
    "q19_o4": "📚 Try to catch up on his own without any support",
    
    "q20": "Scenario: Neha is excelling in the program and has been offered a leadership role in a community project. However, it will require extra time commitment. She's worried it might affect her program performance. How should she decide?",
    "q20_o1": "❌ Reject the opportunity to focus entirely on the program",
    "q20_o2": "💪 Accept it and manage both responsibilities with proper planning",
    "q20_o3": "🤝 Discuss with mentors to understand if she can balance both effectively",
    "q20_o4": "⏸️ Ask for a deferment on the opportunity until after the program",
    
    # Category document requirements
    "doc_req_first_gen": "Upload: Parent's Education Certificate / Income Proof / Family Declaration",
    "doc_req_lgbtq": "Upload: Identity Proof / Support Letter from NGO (if applicable)",
    "doc_req_disability": "Upload: Disability Certificate / Medical Report",
    "doc_req_single_parent": "Upload: Single Parent Certificate / Child Birth Certificate / Income Proof",
    "doc_req_economically_backward": "Upload: Income Certificate / BPL Card / EWS Certificate",
    "doc_req_other": "Upload: Relevant Supporting Documents",
    
    # Additional labels
    "basic_info": "Basic Information",
    "identity_verification": "Identity Verification",
    "educational_background": "Educational Background",
    "required_for": "Required for",
}

def get_translation(key):
    """Get translated text based on current language"""
    lang = st.session_state.language
    
    # Get English text
    english_text = BASE_TRANSLATIONS.get(key, key)
    
    # If English, return as is
    if lang == "English":
        return english_text
    
    # Translate to target language
    return translate_text(english_text, lang)

# Category Document Requirements with translation keys
def get_category_doc_requirement(category):
    """Get document requirement for a category in current language"""
    category_key_map = {
        "First Generation Learner": "doc_req_first_gen",
        "LGBTQ+": "doc_req_lgbtq",
        "Person with Disability": "doc_req_disability",
        "Single Parent": "doc_req_single_parent",
        "Economically Backward": "doc_req_economically_backward",
        "Other": "doc_req_other"
    }
    
    # Extract category name without emoji
    clean_category = category.split(maxsplit=1)[1] if len(category.split()) > 1 else category
    key = category_key_map.get(clean_category, "doc_req_other")
    
    return get_translation(key)

# Initialize session state
if 'current_question' not in st.session_state:
    st.session_state.current_question = 0
    st.session_state.responses = {}
    st.session_state.time_per_question = {}
    st.session_state.question_start_time = None
    st.session_state.form_submitted = False
    st.session_state.user_name = ""
    st.session_state.user_phone = ""
    st.session_state.user_aadhar_file = None
    st.session_state.aadhar_filename = ""
    st.session_state.user_education = ""
    st.session_state.user_skills = ""
    st.session_state.user_interests = ""
    st.session_state.user_category = ""
    st.session_state.uploaded_document = None
    st.session_state.document_filename = ""
    st.session_state.personal_info_submitted = False
    st.session_state.assessment_start_time = None
    st.session_state.language = "English"

def get_questionnaire():
    """Get questionnaire with current language translations"""
    questions = []
    
    for i in range(1, 21):
        question_data = {
            "id": i,
            "category": BASE_TRANSLATIONS.get(f"q{i}_category", "General"),
            "question": get_translation(f"q{i}"),
            "options": [
                get_translation(f"q{i}_o1"),
                get_translation(f"q{i}_o2"),
                get_translation(f"q{i}_o3"),
                get_translation(f"q{i}_o4")
            ]
        }
        questions.append(question_data)
    
    # Set proper categories for questions
    categories = ["Personal Motivation", "Future Vision", "Commitment Level", "Challenge Response",
                  "Time Management", "Support System", "Learning Style", "Financial Situation",
                  "Motivation Type", "Obstacle Handling", "Career Goals", "Consistency",
                  "Social Engagement", "Feedback Reception", "Long-term Vision",
                  "Real-Life Scenario", "Real-Life Scenario", "Real-Life Scenario",
                  "Real-Life Scenario", "Real-Life Scenario"]
    
    for i, q in enumerate(questions):
        q["category"] = categories[i]
    
    return questions

# Dropout Risk Scoring
RISK_SCORING = {
    1: {"🚀": 2, "💡": 1, "🤝": 1, "🎯": 0},
    2: {"💼": 1, "🏢": 0, "🌟": 0, "🌍": 0},
    3: {"🔥": 0, "💪": 1, "👍": 2, "🤔": 3},
    4: {"💪": 0, "🤝": 1, "⏸️": 2, "❌": 3},
    5: {"📅": 0, "⚖️": 1, "🔄": 2, "😰": 3},
    6: {"👨‍👩‍👧‍👦": 0, "👥": 1, "🤷": 2, "😔": 3},
    7: {"👨‍🏫": 0, "💻": 1, "🤝": 0, "📚": 0},
    8: {"💰": 0, "⚠️": 1, "😟": 2, "🆘": 3},
    9: {"🏆": 1, "💵": 2, "🌱": 0, "❤️": 0},
    10: {"🔍": 0, "📞": 1, "⏸️": 2, "🚪": 3},
    11: {"🚀": 2, "📈": 0, "🎓": 1, "🤷": 3},
    12: {"🎯": 0, "✅": 1, "🔄": 2, "😔": 3},
    13: {"🌟": 0, "👍": 0, "🤐": 2, "😰": 3},
    14: {"🙏": 0, "👂": 1, "🤔": 2, "😠": 3},
    15: {"💼": 1, "🏆": 1, "🌍": 0, "😊": 0},
    16: {"🆘": 3, "💬": 0, "⏸️": 2, "🤝": 1},
    17: {"❌": 3, "🤐": 2, "🙋": 0, "😔": 2},
    18: {"💼": 2, "📞": 0, "🤔": 1, "🚪": 1},
    19: {"😔": 3, "🏥": 0, "❌": 3, "📚": 2},
    20: {"❌": 1, "💪": 0, "🤝": 0, "⏸️": 1},
}

def calculate_dropout_risk():
    """Calculate dropout risk score"""
    all_questions = get_questionnaire()
    total_score = 0
    max_score = 0
    
    for q_id in range(1, len(all_questions) + 1):
        if q_id in st.session_state.responses:
            response = st.session_state.responses[q_id]
            emoji = response.split()[0] if response else ""
            score = RISK_SCORING.get(q_id, {}).get(emoji, 1)
            total_score += score
            max_score += 3
    
    risk_percentage = (total_score / max_score * 100) if max_score > 0 else 0
    
    if risk_percentage < 25:
        risk_level = get_translation("low_risk")
        recommendation = get_translation("low_risk_rec")
        color_class = "risk-low"
    elif risk_percentage < 50:
        risk_level = get_translation("moderate_risk")
        recommendation = get_translation("moderate_risk_rec")
        color_class = "risk-moderate"
    elif risk_percentage < 75:
        risk_level = get_translation("high_risk")
        recommendation = get_translation("high_risk_rec")
        color_class = "risk-high"
    else:
        risk_level = get_translation("critical_risk")
        recommendation = get_translation("critical_risk_rec")
        color_class = "risk-critical"
    
    return risk_percentage, risk_level, recommendation, color_class

def get_cohort_recommendation():
    """Get recommended cohort based on responses"""
    responses = st.session_state.responses
    
    tech_score = 0
    leadership_score = 0
    support_score = 0
    
    if 7 in responses:
        if "💻" in responses[7] or "🤝" in responses[7]:
            tech_score += 2
    
    if 9 in responses:
        if "💵" in responses[9]:
            tech_score += 2
        elif "❤️" in responses[9]:
            support_score += 2
        elif "🏆" in responses[9]:
            leadership_score += 2
    
    if 11 in responses:
        if "🚀" in responses[11]:
            tech_score += 2
        elif "📈" in responses[11]:
            leadership_score += 2
    
    if 13 in responses:
        if "🌟" in responses[13]:
            leadership_score += 2
        elif "👍" in responses[13]:
            support_score += 1
    
    scores = {
        "Tech Basics - Evening": tech_score,
        "Leadership Development - Morning": leadership_score,
        "Community Support Program - Weekend": support_score
    }
    
    recommended_cohort = max(scores, key=scores.get)
    return recommended_cohort

def export_to_excel():
    """Export responses to Excel with formatting"""
    all_questions = get_questionnaire()
    risk_percentage, risk_level, recommendation, _ = calculate_dropout_risk()
    cohort = get_cohort_recommendation()
    
    rows = []
    for q_id, question_data in enumerate(all_questions, 1):
        row = {
            "Q#": q_id,
            "Category": question_data["category"],
            "Question": question_data["question"],
            "Response": st.session_state.responses.get(q_id, "Not answered"),
            "Time (sec)": st.session_state.time_per_question.get(q_id, 0),
        }
        rows.append(row)
    
    df = pd.DataFrame(rows)
    
    output = BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Responses', index=False)
        
        summary_data = {
            "Metric": [
                "Respondent Name",
                "Phone Number",
                "Aadhar Document",
                "Educational Qualifications",
                "Skills",
                "Other Interests",
                "Category",
                "Supporting Document",
                "Assessment Date & Time",
                "Language",
                "Total Questions",
                "Questions Answered",
                "Total Time (minutes)",
                "Average Time per Question (seconds)",
                "Dropout Risk Score (%)",
                "Risk Level",
                "Recommended Cohort",
                "Recommendation"
            ],
            "Value": [
                st.session_state.user_name,
                st.session_state.user_phone,
                st.session_state.aadhar_filename if st.session_state.user_aadhar_file else "Not uploaded",
                st.session_state.user_education,
                st.session_state.user_skills,
                st.session_state.user_interests,
                st.session_state.user_category,
                st.session_state.document_filename if st.session_state.uploaded_document else "Not uploaded",
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                st.session_state.language,
                len(all_questions),
                len(st.session_state.responses),
                round(sum(st.session_state.time_per_question.values()) / 60, 2),
                round(sum(st.session_state.time_per_question.values()) / len(st.session_state.time_per_question) if st.session_state.time_per_question else 0, 1),
                f"{risk_percentage:.1f}",
                risk_level,
                cohort,
                recommendation
            ]
        }
        summary_df = pd.DataFrame(summary_data)
        summary_df.to_excel(writer, sheet_name='Summary', index=False)
        
        workbook = writer.book
        
        summary_sheet = writer.sheets['Summary']
        header_fill = PatternFill(start_color="1e3a5f", end_color="1e3a5f", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF", size=12)
        
        for cell in summary_sheet[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        
        summary_sheet.column_dimensions['A'].width = 35
        summary_sheet.column_dimensions['B'].width = 50
        
        responses_sheet = writer.sheets['Responses']
        for cell in responses_sheet[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        
        responses_sheet.column_dimensions['A'].width = 5
        responses_sheet.column_dimensions['B'].width = 20
        responses_sheet.column_dimensions['C'].width = 50
        responses_sheet.column_dimensions['D'].width = 60
        responses_sheet.column_dimensions['E'].width = 12
        
        thin_border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )
        
        for row in responses_sheet.iter_rows(min_row=1, max_row=len(df)+1, min_col=1, max_col=5):
            for cell in row:
                cell.border = thin_border
                cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        
        for row in summary_sheet.iter_rows(min_row=1, max_row=len(summary_data["Metric"])+1, min_col=1, max_col=2):
            for cell in row:
                cell.border = thin_border
                cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    
    output.seek(0)
    return output

def main():
    # Language selector at top
    col1, col2, col3 = st.columns([3, 1, 1])
    with col3:
        available_languages = list(LANGUAGE_CODES.keys())
        language = st.selectbox(
            "🌐 Language",
            available_languages,
            key="lang_select",
            index=available_languages.index(st.session_state.language) 
                  if st.session_state.language in available_languages else 0
        )
        if language != st.session_state.language:
            st.session_state.language = language
            st.rerun()
    
    # Header
    st.markdown(f"""
        <div class="header">
            <h1>{get_translation('app_title')}</h1>
            <p>{get_translation('app_subtitle')}</p>
        </div>
    """, unsafe_allow_html=True)
    
    if not st.session_state.personal_info_submitted:
        st.markdown(f"### {get_translation('lets_start')}")
        st.markdown(get_translation('intro_text'))
        
        # Section 1: Basic Information
        st.markdown(f"#### 👤 {get_translation('basic_info')}")
        col1, col2 = st.columns(2)
        
        with col1:
            name = st.text_input(
                get_translation('name_label'),
                placeholder=get_translation('name_placeholder'),
                key="name_input"
            )
        
        with col2:
            phone = st.text_input(
                get_translation('phone_label'),
                placeholder=get_translation('phone_placeholder'),
                key="phone_input"
            )
        
        # Section 2: Aadhar Upload
        st.divider()
        st.markdown(f"#### 📄 {get_translation('identity_verification')}")
        st.markdown(f"""
            <div class="aadhar-upload-box">
                <h4>{get_translation('aadhar_label')}</h4>
                <p style='color: #666; font-size: 0.9em;'>{get_translation('aadhar_instruction')}</p>
            </div>
        """, unsafe_allow_html=True)
        
        aadhar_file = st.file_uploader(
            "Upload Aadhar",
            type=['pdf', 'jpg', 'jpeg', 'png'],
            key="aadhar_upload",
            label_visibility="collapsed"
        )
        
        if aadhar_file is not None:
            st.success(f"{get_translation('aadhar_upload_success')} - {aadhar_file.name}")
        
        # Section 3: Educational Background
        st.divider()
        st.markdown(f"#### 🎓 {get_translation('educational_background')}")
        
        education = st.text_area(
            get_translation('education_label'),
            placeholder=get_translation('education_placeholder'),
            key="education_input",
            height=80
        )
        
        col1, col2 = st.columns(2)
        
        with col1:
            skills = st.text_area(
                get_translation('skills_label'),
                placeholder=get_translation('skills_placeholder'),
                key="skills_input",
                height=80
            )
        
        with col2:
            interests = st.text_area(
                get_translation('interests_label'),
                placeholder=get_translation('interests_placeholder'),
                key="interests_input",
                height=80
            )
        
        # Section 4: Category Selection
        st.divider()
        st.markdown(f"#### {get_translation('category_label')}")
        
        category_options = [
            get_translation('category_first_gen'),
            get_translation('category_lgbtq'),
            get_translation('category_disability'),
            get_translation('category_single_parent'),
            get_translation('category_economically_backward'),
            get_translation('category_other')
        ]
        
        category = st.selectbox(
            get_translation('category_label'),
            options=[""] + category_options,
            key="category_select",
            label_visibility="collapsed"
        )
        
        # Section 5: Supporting Documents
        uploaded_file = None
        if category and category != "":
            st.markdown("---")
            st.markdown(f"""
                <div class="document-upload-box">
                    <h4>{get_translation('upload_documents')}</h4>
                    <p><strong>{get_translation('required_for')} {category}:</strong></p>
                    <p>{get_category_doc_requirement(category)}</p>
                    <p style='color: #666; font-size: 0.9em;'>{get_translation('upload_instruction')}</p>
                </div>
            """, unsafe_allow_html=True)
            
            uploaded_file = st.file_uploader(
                "Choose file",
                type=['pdf', 'jpg', 'jpeg', 'png'],
                key="document_upload",
                label_visibility="collapsed"
            )
            
            if uploaded_file is not None:
                st.success(f"{get_translation('upload_success')} - {uploaded_file.name}")
        
        # Submit Button
        st.divider()
        if st.button(get_translation('start_btn'), key="start_btn", use_container_width=True, type="primary"):
            errors = []
            
            if not name or not phone or len(phone) < 10:
                errors.append(get_translation('error_message'))
            
            if not aadhar_file:
                errors.append(get_translation('aadhar_error'))
            
            if not education or not education.strip():
                errors.append(get_translation('education_error'))
            
            if not category or category == "":
                errors.append(get_translation('category_error'))
            
            if not uploaded_file:
                errors.append(get_translation('document_error'))
            
            if errors:
                for error in errors:
                    st.error(error)
            else:
                st.session_state.user_name = name
                st.session_state.user_phone = phone
                st.session_state.user_aadhar_file = aadhar_file.read()
                st.session_state.aadhar_filename = aadhar_file.name
                st.session_state.user_education = education
                st.session_state.user_skills = skills if skills else "Not specified"
                st.session_state.user_interests = interests if interests else "Not specified"
                st.session_state.user_category = category
                st.session_state.uploaded_document = uploaded_file.read()
                st.session_state.document_filename = uploaded_file.name
                st.session_state.personal_info_submitted = True
                st.session_state.assessment_start_time = time.time()
                st.session_state.question_start_time = time.time()
                st.success("✅ Personal information saved successfully!")
                time.sleep(1)
                st.rerun()
    
    else:
        all_questions = get_questionnaire()
        
        if not st.session_state.form_submitted:
            progress = (st.session_state.current_question) / len(all_questions)
            st.progress(progress)
            
            col1, col2, col3 = st.columns([1, 2, 1])
            with col1:
                st.metric(get_translation('question_label'), f"{st.session_state.current_question + 1}/{len(all_questions)}")
            with col2:
                st.markdown(f"<h3 style='text-align: center; margin: 0;'>{get_translation('progress_label')}: {int(progress * 100)}%</h3>", unsafe_allow_html=True)
            with col3:
                total_time = int(time.time() - st.session_state.assessment_start_time)
                minutes = total_time // 60
                seconds = total_time % 60
                st.metric(get_translation('time_elapsed'), f"{minutes}m {seconds}s")
            
            st.divider()
            
            if st.session_state.current_question < len(all_questions):
                question_data = all_questions[st.session_state.current_question]
                
                if question_data["id"] >= 16:
                    st.markdown(f"""
                        <div class="scenario-badge">
                            <h3>🎯 {get_translation('scenario_questions')}</h3>
                            <p>{question_data['question']}</p>
                        </div>
                    """, unsafe_allow_html=True)
                else:
                    st.markdown(f"""
                        <div class="question-container">
                            <h3>{question_data['question']}</h3>
                            <p style='color: #666; font-size: 0.9em;'>{get_translation('q_category')}: {question_data['category']}</p>
                        </div>
                    """, unsafe_allow_html=True)
                
                selected_option = st.radio(
                    get_translation('select_answer'),
                    options=question_data['options'],
                    key=f"q_{question_data['id']}"
                )
                
                st.divider()
                
                col1, col2, col3 = st.columns([1, 1, 1])
                
                with col1:
                    if st.button(get_translation('prev_btn'), use_container_width=True, key="prev_btn"):
                        if st.session_state.current_question > 0:
                            time_taken = int(time.time() - st.session_state.question_start_time)
                            st.session_state.time_per_question[st.session_state.current_question + 1] = time_taken
                            
                            st.session_state.current_question -= 1
                            st.session_state.question_start_time = time.time()
                            st.rerun()
                
                with col3:
                    if st.button(get_translation('next_btn'), use_container_width=True, key="next_btn"):
                        if selected_option:
                            st.session_state.responses[question_data['id']] = selected_option
                            time_taken = int(time.time() - st.session_state.question_start_time)
                            st.session_state.time_per_question[question_data['id']] = time_taken
                            
                            if st.session_state.current_question < len(all_questions) - 1:
                                st.session_state.current_question += 1
                                st.session_state.question_start_time = time.time()
                                st.rerun()
                            else:
                                st.session_state.current_question += 1
                                st.rerun()
                        else:
                            st.error(get_translation('error_select'))
            
            if st.session_state.current_question == len(all_questions):
                st.divider()
                st.markdown(f"### {get_translation('completed_all')}")
                
                col1, col2 = st.columns(2)
                
                with col1:
                    if st.button(get_translation('view_results'), use_container_width=True, key="submit_btn"):
                        if len(all_questions) not in st.session_state.time_per_question:
                            time_taken = int(time.time() - st.session_state.question_start_time)
                            st.session_state.time_per_question[len(all_questions)] = time_taken
                        
                        st.session_state.form_submitted = True
                        st.rerun()
                
                with col2:
                    if st.button(get_translation('start_over'), use_container_width=True, key="restart_btn"):
                        for key in list(st.session_state.keys()):
                            del st.session_state[key]
                        st.rerun()
        
        else:
            st.markdown(f"### {get_translation('results_title')}")
            
            st.markdown(f"""
                <div class="personal-info-card">
                    <h3>{get_translation('personal_info_title')}</h3>
                    <p><strong>Name:</strong> {st.session_state.user_name}</p>
                    <p><strong>Phone:</strong> {st.session_state.user_phone}</p>
                    <p><strong>Aadhar Document:</strong> ✅ {st.session_state.aadhar_filename}</p>
                    <p><strong>Education:</strong> {st.session_state.user_education}</p>
                    <p><strong>Skills:</strong> {st.session_state.user_skills}</p>
                    <p><strong>Other Interests:</strong> {st.session_state.user_interests}</p>
                    <p><strong>Category:</strong> {st.session_state.user_category}</p>
                    <p><strong>Supporting Document:</strong> ✅ {st.session_state.document_filename}</p>
                </div>
            """, unsafe_allow_html=True)
            
            st.divider()
            
            risk_percentage, risk_level, recommendation, color_class = calculate_dropout_risk()
            cohort = get_cohort_recommendation()
            
            st.markdown(f"""
                <div class="{color_class}">
                    <h2 style='margin-top: 0;'>{get_translation('risk_assessment')}: {risk_level}</h2>
                    <h3 style='font-size: 2.5em; margin: 0.5rem 0;'>{risk_percentage:.1f}%</h3>
                    <p style='font-size: 1.1em; margin: 1rem 0;'><strong>{get_translation('recommendation')}</strong> {recommendation}</p>
                </div>
            """, unsafe_allow_html=True)
            
            st.markdown(f"""
                <div style='background: #e3f2fd; border: 2px solid #2196F3; padding: 1.5rem; border-radius: 8px; margin: 1rem 0;'>
                    <h3 style='margin-top: 0; color: #1565c0;'>{get_translation('recommended_cohort')}</h3>
                    <h2 style='color: #1565c0; margin: 0.5rem 0;'>{cohort}</h2>
                    <p>{get_translation('cohort_desc')}</p>
                </div>
            """, unsafe_allow_html=True)
            
            st.markdown(f"### {get_translation('detailed_analysis')}")
            
            col1, col2, col3, col4 = st.columns(4)
            
            with col1:
                total_time = sum(st.session_state.time_per_question.values())
                st.metric(get_translation('total_time'), f"{total_time//60}m {total_time%60}s")
            
            with col2:
                avg_time = total_time / len(st.session_state.time_per_question) if st.session_state.time_per_question else 0
                st.metric(get_translation('avg_per_question'), f"{avg_time:.0f}s")
            
            with col3:
                st.metric(get_translation('questions_answered'), len(st.session_state.responses))
            
            with col4:
                st.metric(get_translation('completion_rate'), f"{(len(st.session_state.responses)/len(all_questions)*100):.0f}%")
            
            st.markdown(f"### {get_translation('response_summary')}")
            
            response_data = []
            for q_id, question_data in enumerate(all_questions, 1):
                response_data.append({
                    "Q#": q_id,
                    get_translation('q_category'): question_data["category"],
                    "Question": question_data["question"][:50] + "...",
                    get_translation('q_response'): st.session_state.responses.get(q_id, "Not answered"),
                    get_translation('q_time'): st.session_state.time_per_question.get(q_id, 0)
                })
            
            response_df = pd.DataFrame(response_data)
            st.dataframe(response_df, use_container_width=True, hide_index=True)
            
            st.markdown(f"### {get_translation('export_section')}")
            
            col1, col2 = st.columns(2)
            
            with col1:
                excel_file = export_to_excel()
                st.download_button(
                    label=get_translation('download_excel'),
                    data=excel_file,
                    file_name=f"Magic_Bus_Assessment_{st.session_state.user_name.replace(' ', '_')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True
                )
            
            with col2:
                csv_data = response_df.to_csv(index=False)
                st.download_button(
                    label=get_translation('download_csv'),
                    data=csv_data,
                    file_name=f"Magic_Bus_Assessment_{st.session_state.user_name.replace(' ', '_')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                    mime="text/csv",
                    use_container_width=True
                )
            
            st.markdown(f"### {get_translation('next_steps')}")
            
            st.info(f"""
            {get_translation('assessment_complete')}
            
            {get_translation('next_steps_text')}
            """)
            
            if st.button(get_translation('new_assessment'), use_container_width=True, key="new_assessment"):
                for key in list(st.session_state.keys()):
                    del st.session_state[key]
                st.rerun()

if __name__ == "__main__":
    main()
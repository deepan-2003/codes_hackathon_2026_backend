"""
Magic Lens Chatbot API - Text-to-SQL with HTML Table Rendering
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from openai import OpenAI
from databricks import sql
import json
import logging
from datetime import datetime
import re

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastAPI
app = FastAPI(
    title="Magic Lens Chatbot API",
    description="Text-to-SQL chatbot with natural language query support",
    version="1.0.0"
)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================================
# CONFIGURATION
# ============================================================================

# OpenAI Configuration
OPENAI_ENDPOINT = "https://hack4hope.openai.azure.com/openai/v1"
OPENAI_DEPLOYMENT = "gpt-5-mini"
OPENAI_API_KEY = "dY2FFO3ukFSDEwHx57NAXYKHEVA9R1iFw302MAnyVSRphML5G4gfJQQJ99CAAC77bzfXJ3w3AAAAACOGTPl5"

# Databricks Configuration
DATABRICKS_HOST = "adb-7405616962374519.19.azuredatabricks.net"
DATABRICKS_HTTP_PATH = "/sql/1.0/warehouses/8f5a9850fb0fd35e"
DATABRICKS_TOKEN = "dapi96cc7ed1750c9963b01afc1889406abb-2"

# Initialize OpenAI client
openai_client = OpenAI(
    base_url=OPENAI_ENDPOINT,
    api_key=OPENAI_API_KEY
)

# ============================================================================
# DATABASE SCHEMA FOR PROMPT
# ============================================================================

DATABASE_SCHEMA = """
Table: postgres_apac.base_data.achievements
achievement_code (string), achievement_id (bigint), achievement_name (string), badge_color (string), badge_icon (string), category (string), created_at (timestamp), description (string), display_order (bigint), is_active (boolean), is_hidden (boolean), is_repeatable (boolean), max_times_earnable (bigint), points_value (bigint), rarity (string), trigger_condition (string), trigger_type (string)

Table: postgres_apac.base_data.career_interests
interest_id (int), student_id (int), pathway_id (int), interest_level (string), source (string), confidence_score (double), times_explored (int), last_explored_at (timestamp), is_primary_interest (boolean), notes (string), created_at (timestamp)

Table: postgres_apac.base_data.career_pathways
created_at (timestamp), description (string), education_required (string), entry_salary_range (string), growth_potential (string), industry_sector (string), is_active (boolean), is_trending (boolean), job_availability (string), pathway_code (string), pathway_id (bigint), pathway_name (string), related_modules (string), skills_required_count (bigint), typical_progression (string), work_environment (string)

Table: postgres_apac.base_data.daily_challenges
bonus_multiplier (double), challenge_date (date), challenge_description (string), challenge_id (bigint), challenge_title (string), challenge_type (string), created_at (timestamp), difficulty (string), is_active (boolean), points_reward (bigint), target_value (bigint), total_completions (bigint), total_participants (bigint)

Table: postgres_apac.base_data.learning_modules
badge_name (string), category (string), created_at (timestamp), description (string), difficulty_level (string), estimated_hours (double), is_active (boolean), is_mandatory (boolean), module_code (string), module_id (bigint), module_name (string), prerequisite_module_id (bigint), target_grade (string), total_lessons (bigint), total_points (bigint), updated_at (timestamp)

Table: postgres_apac.base_data.lessons
created_at (timestamp), description (string), difficulty_level (string), duration_minutes (bigint), has_activity (boolean), has_quiz (boolean), is_active (boolean), lesson_code (string), lesson_id (bigint), lesson_title (string), lesson_type (string), min_completion_percentage (bigint), module_id (bigint), points_reward (bigint), sequence_order (bigint)

Table: postgres_apac.base_data.quiz_attempts
attempt_id (bigint), attempt_number (bigint), completed_at (timestamp), created_at (timestamp), device_used (string), feedback_viewed (boolean), hints_used (bigint), passed (boolean), points_earned (bigint), questions_attempted (bigint), questions_correct (bigint), quiz_id (bigint), score (bigint), started_at (timestamp), status (string), student_id (bigint), time_taken_seconds (bigint)

Table: postgres_apac.base_data.quizzes
created_at (timestamp), description (string), is_active (boolean), lesson_id (bigint), max_attempts (bigint), passing_score (bigint), points_reward (bigint), quiz_code (string), quiz_id (bigint), quiz_title (string), quiz_type (string), show_correct_answers (boolean), shuffle_questions (boolean), time_limit_minutes (bigint), total_questions (bigint)

Table: postgres_apac.base_data.schools
created_at (timestamp), district (string), established_year (bigint), has_computer_lab (boolean), internet_connectivity (string), is_active (boolean), pincode (string), primary_language (string), school_id (bigint), school_name (string), school_type (string), state (string), student_capacity (bigint)

Table: postgres_apac.base_data.skills
skill_id (int), category_id (int), skill_name (string), skill_code (string), description (string), proficiency_levels (int), difficulty_to_acquire (string), estimated_hours (int), points_per_level (int), prerequisite_skill_id (int), industry_relevance (string), future_demand (string), is_active (boolean), created_at (timestamp)

Table: postgres_apac.base_data.student_achievements
achievement_id (bigint), created_at (timestamp), earned_at (timestamp), is_displayed (boolean), notification_sent (boolean), points_awarded (bigint), record_id (bigint), shared_count (bigint), source_id (bigint), student_id (bigint), times_earned (bigint), trigger_source (string)

Table: postgres_apac.base_data.student_progress
attempts_count (bigint), bookmarked (boolean), completed_at (timestamp), completion_percentage (bigint), created_at (timestamp), device_used (string), last_position_seconds (bigint), lesson_id (bigint), module_id (bigint), points_earned (bigint), progress_id (bigint), started_at (timestamp), status (string), student_id (bigint), time_spent_minutes (bigint), updated_at (timestamp)

Table: postgres_apac.base_data.student_skills
assessments_completed (bigint), certified (boolean), created_at (timestamp), first_acquired_at (timestamp), improvement_trend (string), last_assessment_score (bigint), last_practiced_at (timestamp), practice_hours (double), proficiency_label (string), proficiency_level (bigint), record_id (bigint), skill_id (bigint), source_module_id (bigint), student_id (bigint), updated_at (timestamp), xp_earned (bigint)

Table: postgres_apac.base_data.students
age (bigint), created_at (timestamp), current_level (bigint), date_of_birth (date), device_access (string), display_name (string), email (string), enrollment_date (date), grade (bigint), is_active (boolean), last_login (timestamp), login_streak (bigint), onboarding_completed (boolean), preferred_language (string), school_id (bigint), section (string), student_code (string), student_id (bigint), total_points (bigint)

Table: postgres_apac.base_data.teachers
certified_facilitator (boolean), created_at (timestamp), digital_proficiency (string), display_name (string), email (string), hire_date (date), is_active (boolean), phone (string), role (string), school_id (bigint), students_assigned (bigint), subject_expertise (string), teacher_code (string), teacher_id (bigint), years_experience (bigint)

Table: postgres_apac.base_data.user_sessions
browser (string), created_at (timestamp), device_os (string), device_type (string), duration_minutes (bigint), ip_hash (string), is_active (boolean), lessons_accessed (bigint), login_time (timestamp), logout_time (timestamp), pages_viewed (bigint), quizzes_attempted (bigint), region_code (string), session_id (bigint), session_token (string), student_id (bigint)

Table: postgres_apac.base_data.points_ledger
balance_after (bigint), balance_before (bigint), created_at (timestamp), description (string), expiry_date (date), is_expired (boolean), multiplier_applied (double), points_amount (bigint), source_id (bigint), source_type (string), student_id (bigint), transaction_id (bigint), transaction_type (string)

Table: postgres_apac.base_data.skill_categories
category_code (string), category_id (bigint), category_name (string), color_code (string), created_at (timestamp), description (string), display_order (bigint), icon_name (string), is_active (boolean), total_skills (bigint)

Table: postgres_apac.base_data.pathway_skills
created_at (timestamp), importance_level (string), is_mandatory (boolean), mapping_id (bigint), min_proficiency_required (bigint), pathway_id (bigint), sequence_order (bigint), skill_id (bigint)

Table: postgres_apac.base_data.notifications
action_url (string), category (string), channel (string), clicked (boolean), created_at (timestamp), device_hash (string), is_read (boolean), message (string), notification_id (bigint), notification_type (string), priority (string), read_at (timestamp), sent_at (timestamp), student_id (bigint), title (string)
"""

# ============================================================================
# PYDANTIC MODELS
# ============================================================================

class ChatMessage(BaseModel):
    message: str
    session_id: Optional[str] = None
    student_id: Optional[int] = None

class ChatResponse(BaseModel):
    response_type: str  # 'text', 'table', 'error', 'chart'
    message: str
    data: Optional[Dict[str, Any]] = None
    html_table: Optional[str] = None
    sql_query: Optional[str] = None
    row_count: Optional[int] = None
    suggestions: Optional[List[str]] = None

class QueryRequest(BaseModel):
    query: str
    limit: Optional[int] = 100

# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def is_data_query(message: str) -> bool:
    """Determine if the message is a data query that needs SQL"""
    data_keywords = [
        'show', 'list', 'find', 'get', 'how many', 'count', 'total',
        'average', 'sum', 'top', 'bottom', 'highest', 'lowest',
        'students', 'teachers', 'schools', 'quizzes', 'lessons',
        'modules', 'skills', 'achievements', 'progress', 'sessions',
        'who', 'which', 'what', 'where', 'when', 'report', 'analyze',
        'compare', 'between', 'more than', 'less than', 'inactive',
        'active', 'completed', 'pending', 'failed', 'passed'
    ]
    
    message_lower = message.lower()
    return any(keyword in message_lower for keyword in data_keywords)


def get_conversational_response(message: str) -> str:
    """Get response for non-data queries"""
    message_lower = message.lower()
    
    if any(word in message_lower for word in ['hello', 'hi', 'hey', 'greetings']):
        return "👋 Hello! I'm Magic Lens Assistant. I can help you query student data, check progress, analyze performance, and much more. Try asking me something like 'Show me top 10 students by points' or 'How many students completed onboarding?'"
    
    if any(word in message_lower for word in ['help', 'what can you do', 'capabilities']):
        return """🤖 **I can help you with:**

📊 **Data Queries:**
• Student information and progress
• Quiz and assessment results
• Module completion statistics
• Skill development tracking
• School and teacher data

💡 **Example Questions:**
• "Show me students who haven't logged in for 30 days"
• "Top 10 students by total points"
• "How many students completed the Data Literacy module?"
• "Average quiz score by grade"
• "List schools in Maharashtra"

Just ask your question in plain English!"""
    
    if any(word in message_lower for word in ['thank', 'thanks']):
        return "You're welcome! 😊 Feel free to ask if you need anything else."
    
    if any(word in message_lower for word in ['bye', 'goodbye', 'see you']):
        return "Goodbye! 👋 Have a great day!"
    
    return None


def generate_sql_from_natural_language(user_query: str) -> str:
    """Use OpenAI to convert natural language to SQL"""
    
    system_prompt = f"""You are a SQL expert. Convert the user's natural language query into a valid SQL query for Databricks SQL.

Database Schema:
{DATABASE_SCHEMA}

Rules:
1. Return ONLY the SQL query without any explanation or markdown formatting
2. Use proper table names with full schema path (postgres_apac.base_data.table_name)
3. Limit results to 100 rows unless specified otherwise
4. Use appropriate JOINs when querying related tables
5. Handle NULL values appropriately
6. Use meaningful column aliases for better readability
7. Order results logically (e.g., by date DESC, by count DESC)
8. For date comparisons, use CURRENT_DATE() or CURRENT_TIMESTAMP()
9. Use DATEDIFF for date difference calculations

Common patterns:
- Inactive students: DATEDIFF(CURRENT_DATE(), last_login) > N days
- Completion rate: COUNT(completed) / COUNT(*) * 100
- Top N: ORDER BY column DESC LIMIT N"""

    try:
        completion = openai_client.chat.completions.create(
            model=OPENAI_DEPLOYMENT,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_query}
            ],
            # temperature=0.1,
            # max_completion_tokens=1000
        )
        
        sql_query = completion.choices[0].message.content.strip()
        
        # Clean up the SQL query
        sql_query = sql_query.replace('```sql', '').replace('```', '').strip()
        
        return sql_query
        
    except Exception as e:
        logger.error(f"Error generating SQL: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to generate SQL: {str(e)}")


def execute_sql_query(sql_query: str) -> tuple:
    """Execute SQL query and return results"""
    
    connection = sql.connect(
        server_hostname=DATABRICKS_HOST,
        http_path=DATABRICKS_HTTP_PATH,
        access_token=DATABRICKS_TOKEN
    )
    
    cursor = connection.cursor()
    
    try:
        cursor.execute(sql_query)
        results = cursor.fetchall()
        columns = [desc[0] for desc in cursor.description]
        data = [dict(zip(columns, row)) for row in results]
        
        return columns, data
        
    except Exception as e:
        logger.error(f"Error executing SQL: {e}")
        raise HTTPException(status_code=500, detail=f"SQL execution error: {str(e)}")
    finally:
        cursor.close()
        connection.close()


def generate_html_table(columns: List[str], data: List[Dict], user_query: str) -> str:
    """Generate a styled HTML table from query results"""
    
    if not data:
        return """
        <div style="padding: 20px; text-align: center; color: #666; background: #f9f9f9; border-radius: 8px;">
            <p>📭 No results found for your query.</p>
        </div>
        """
    
    # Determine column types for formatting
    def format_value(value, col_name):
        if value is None:
            return '<span style="color: #999;">-</span>'
        
        col_lower = col_name.lower()
        
        # Boolean formatting
        if isinstance(value, bool):
            return '✅' if value else '❌'
        
        # Numeric formatting
        if isinstance(value, (int, float)):
            if 'percent' in col_lower or 'rate' in col_lower:
                return f'{value:.1f}%'
            if 'score' in col_lower or 'points' in col_lower:
                return f'<strong>{value:,}</strong>'
            if isinstance(value, float):
                return f'{value:,.2f}'
            return f'{value:,}'
        
        # String formatting
        str_value = str(value)
        if len(str_value) > 50:
            return f'{str_value[:47]}...'
        
        return str_value
    
    # Generate table HTML
    html = f"""
    <div class="query-result-container" style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;">
        <div style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 12px 16px; border-radius: 8px 8px 0 0;">
            <div style="font-size: 12px; opacity: 0.9;">📊 Query Results</div>
            <div style="font-size: 11px; opacity: 0.7; margin-top: 4px;">{len(data)} row(s) found</div>
        </div>
        <div style="overflow-x: auto; max-height: 400px; overflow-y: auto;">
            <table style="width: 100%; border-collapse: collapse; font-size: 13px;">
                <thead style="position: sticky; top: 0; z-index: 1;">
                    <tr style="background: #f8f9fa;">
    """
    
    # Add column headers
    for col in columns:
        display_col = col.replace('_', ' ').title()
        html += f'<th style="padding: 10px 12px; text-align: left; font-weight: 600; color: #374151; border-bottom: 2px solid #e5e7eb; white-space: nowrap;">{display_col}</th>'
    
    html += '</tr></thead><tbody>'
    
    # Add data rows
    for idx, row in enumerate(data):
        bg_color = '#ffffff' if idx % 2 == 0 else '#f9fafb'
        html += f'<tr style="background: {bg_color}; transition: background 0.2s;" onmouseover="this.style.background=\'#f0f7ff\'" onmouseout="this.style.background=\'{bg_color}\'">'
        
        for col in columns:
            value = row.get(col)
            formatted = format_value(value, col)
            html += f'<td style="padding: 10px 12px; border-bottom: 1px solid #e5e7eb; color: #4b5563;">{formatted}</td>'
        
        html += '</tr>'
    
    html += """
                </tbody>
            </table>
        </div>
        <div style="background: #f8f9fa; padding: 8px 16px; border-radius: 0 0 8px 8px; border-top: 1px solid #e5e7eb;">
            <span style="font-size: 11px; color: #6b7280;">
                💡 Tip: Scroll horizontally to see more columns
            </span>
        </div>
    </div>
    """
    
    return html


def generate_summary_message(columns: List[str], data: List[Dict], user_query: str) -> str:
    """Generate a natural language summary of the results"""
    
    if not data:
        return "I couldn't find any data matching your query. Try rephrasing or checking if the data exists."
    
    row_count = len(data)
    
    # Generate contextual summary
    if row_count == 1:
        return f"I found 1 result for your query. Here's the data:"
    elif row_count <= 10:
        return f"I found {row_count} results. Here's what I found:"
    elif row_count <= 100:
        return f"I found {row_count} results. Showing the data below:"
    else:
        return f"I found {row_count} results (showing first 100). Here's the data:"


def get_query_suggestions(user_query: str) -> List[str]:
    """Generate follow-up query suggestions based on the current query"""
    
    query_lower = user_query.lower()
    suggestions = []
    
    if 'student' in query_lower:
        suggestions = [
            "Show students at risk of dropout",
            "Top performers by quiz score",
            "Students who completed onboarding"
        ]
    elif 'quiz' in query_lower or 'score' in query_lower:
        suggestions = [
            "Average score by module",
            "Students with low quiz scores",
            "Quiz completion rates"
        ]
    elif 'module' in query_lower or 'lesson' in query_lower:
        suggestions = [
            "Most popular modules",
            "Module completion rates",
            "Lessons with highest engagement"
        ]
    elif 'school' in query_lower:
        suggestions = [
            "Schools by student count",
            "Schools with computer labs",
            "School performance comparison"
        ]
    else:
        suggestions = [
            "Show inactive students",
            "Top 10 students by points",
            "Module completion statistics"
        ]
    
    return suggestions


# ============================================================================
# API ENDPOINTS
# ============================================================================

@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "service": "Magic Lens Chatbot API",
        "version": "1.0.0",
        "status": "operational",
        "endpoints": {
            "chat": "/api/chat",
            "query": "/api/query",
            "health": "/health"
        }
    }


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    try:
        # Test Databricks connection
        connection = sql.connect(
            server_hostname=DATABRICKS_HOST,
            http_path=DATABRICKS_HTTP_PATH,
            access_token=DATABRICKS_TOKEN
        )
        cursor = connection.cursor()
        cursor.execute("SELECT 1")
        cursor.close()
        connection.close()
        
        return {
            "status": "healthy",
            "database": "connected",
            "openai": "configured",
            "timestamp": datetime.utcnow().isoformat()
        }
    except Exception as e:
        return JSONResponse(
            status_code=503,
            content={"status": "unhealthy", "error": str(e)}
        )


@app.post("/api/chat", response_model=ChatResponse)
async def chat(request: ChatMessage):
    """
    Main chat endpoint - handles both conversational and data queries
    """
    user_message = request.message.strip()
    
    if not user_message:
        raise HTTPException(status_code=400, detail="Message cannot be empty")
    
    logger.info(f"Received chat message: {user_message}")
    
    # Check for conversational response first
    conversational_response = get_conversational_response(user_message)
    if conversational_response:
        return ChatResponse(
            response_type="text",
            message=conversational_response,
            suggestions=["Show me student statistics", "List top performers", "Check inactive students"]
        )
    
    # Check if this is a data query
    if is_data_query(user_message):
        try:
            # Generate SQL
            logger.info("Generating SQL from natural language...")
            sql_query = generate_sql_from_natural_language(user_message)
            logger.info(f"Generated SQL: {sql_query}")
            
            # Execute SQL
            logger.info("Executing SQL query...")
            columns, data = execute_sql_query(sql_query)
            logger.info(f"Query returned {len(data)} rows")
            
            # Generate HTML table
            html_table = generate_html_table(columns, data, user_message)
            
            # Generate summary message
            summary = generate_summary_message(columns, data, user_message)
            
            # Get suggestions
            suggestions = get_query_suggestions(user_message)
            
            return ChatResponse(
                response_type="table",
                message=summary,
                data={
                    "columns": columns,
                    "rows": data[:100]  # Limit to 100 rows
                },
                html_table=html_table,
                sql_query=sql_query,
                row_count=len(data),
                suggestions=suggestions
            )
            
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error processing query: {e}")
            return ChatResponse(
                response_type="error",
                message=f"❌ Sorry, I encountered an error processing your query: {str(e)}\n\nPlease try rephrasing your question or contact support.",
                suggestions=["Show me all students", "List active modules", "Count total schools"]
            )
    
    # Default response for unclear queries
    return ChatResponse(
        response_type="text",
        message="🤔 I'm not sure what you're looking for. Could you please rephrase your question?\n\nYou can ask me things like:\n• 'Show me students who haven't logged in recently'\n• 'Top 10 students by points'\n• 'How many students completed onboarding?'",
        suggestions=["Show me student statistics", "List inactive students", "Module completion rates"]
    )


@app.post("/api/query")
async def direct_query(request: QueryRequest):
    """
    Direct SQL query endpoint (for advanced users)
    """
    try:
        sql_query = generate_sql_from_natural_language(request.query)
        columns, data = execute_sql_query(sql_query)
        html_table = generate_html_table(columns, data, request.query)
        
        return {
            "success": True,
            "query": request.query,
            "sql": sql_query,
            "columns": columns,
            "data": data[:request.limit],
            "row_count": len(data),
            "html_table": html_table,
            "generated_at": datetime.utcnow().isoformat()
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/suggestions")
async def get_suggestions():
    """Get predefined query suggestions"""
    return {
        "categories": [
            {
                "name": "Student Analytics",
                "queries": [
                    "Show me students who haven't logged in for 30 days",
                    "Top 10 students by total points",
                    "Students at risk of dropout",
                    "Average login streak by grade"
                ]
            },
            {
                "name": "Learning Progress",
                "queries": [
                    "Module completion rates",
                    "Most popular lessons",
                    "Average quiz scores by module",
                    "Students who completed all modules"
                ]
            },
            {
                "name": "School Statistics",
                "queries": [
                    "Schools by student count",
                    "Schools with highest completion rates",
                    "Teacher distribution by school",
                    "Schools in Maharashtra"
                ]
            },
            {
                "name": "Performance Metrics",
                "queries": [
                    "Average quiz score by grade",
                    "Top performing schools",
                    "Skills with highest acquisition rate",
                    "Achievement distribution"
                ]
            }
        ]
    }


# ============================================================================
# RUN SERVER
# ============================================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8004)
from fastapi import FastAPI, HTTPException, Depends
from fastapi.responses import JSONResponse
from databricks import sql
from contextlib import contextmanager
from typing import Generator, Any
import json
from pydantic import BaseModel
from enum import Enum

app = FastAPI(
    title="Student Analytics API",
    description="API for analyzing student dropout and engagement data",
    version="1.0.0"
)

# Configuration
DATABRICKS_CONFIG = {
    "server_hostname": "adb-7405616962374519.19.azuredatabricks.net",
    "http_path": "/sql/1.0/warehouses/8f5a9850fb0fd35e",
    "access_token": "dapi96cc7ed1750c9963b01afc1889406abb-2"
}


# Database connection manager
@contextmanager
def get_db_connection() -> Generator:
    """Context manager for database connections"""
    connection = None
    try:
        connection = sql.connect(
            server_hostname=DATABRICKS_CONFIG["server_hostname"],
            http_path=DATABRICKS_CONFIG["http_path"],
            access_token=DATABRICKS_CONFIG["access_token"]
        )
        yield connection
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database connection error: {str(e)}")
    finally:
        if connection:
            connection.close()


def execute_query(query: str) -> dict:
    """Execute a query and return results as a list of dictionaries"""
    with get_db_connection() as connection:
        cursor = connection.cursor()
        try:
            cursor.execute(query)
            results = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]
            data = [dict(zip(columns, row)) for row in results]
            return data
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Query execution error: {str(e)}")
        finally:
            cursor.close()


# SQL Queries
DROPOUT_REASON_QUERY = """
WITH student_engagement AS (
  SELECT 
    s.student_id,
    s.display_name,
    s.enrollment_date,
    s.age,
    s.device_access,
    s.preferred_language,
    sch.school_name,
    sch.district,
    s.last_login,
    DATEDIFF(day, s.enrollment_date, CURRENT_DATE) as days_since_enrollment,
    COUNT(DISTINCT us.session_id) as session_count,
    SUM(us.duration_minutes) as total_session_minutes,
    MAX(us.logout_time) as last_activity_time,
    COUNT(DISTINCT sp.lesson_id) as lessons_started,
    COUNT(DISTINCT CASE WHEN sp.completion_percentage >= 100 THEN sp.lesson_id END) as lessons_completed,
    COUNT(DISTINCT CASE WHEN sp.status = 'In Progress' THEN sp.lesson_id END) as lessons_in_progress,
    COUNT(DISTINCT qa.attempt_id) as quiz_attempts,
    COUNT(DISTINCT CASE WHEN qa.passed = true THEN qa.attempt_id END) as quizzes_passed,
    ROUND(AVG(CASE WHEN qa.score IS NOT NULL THEN qa.score ELSE 0 END), 2) as avg_quiz_score,
    COUNT(DISTINCT n.notification_id) as notifications_sent,
    COUNT(DISTINCT CASE WHEN n.clicked = true THEN n.notification_id END) as notifications_clicked,
    s.total_points,
    COUNT(DISTINCT sa.achievement_id) as achievements_earned
  FROM postgres_apac.base_data.students s
  LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
  LEFT JOIN postgres_apac.base_data.user_sessions us ON s.student_id = us.student_id
  LEFT JOIN postgres_apac.base_data.student_progress sp ON s.student_id = sp.student_id
  LEFT JOIN postgres_apac.base_data.quiz_attempts qa ON s.student_id = qa.student_id
  LEFT JOIN postgres_apac.base_data.notifications n ON s.student_id = n.student_id
  LEFT JOIN postgres_apac.base_data.student_achievements sa ON s.student_id = sa.student_id
  WHERE (s.onboarding_completed = true AND DATEDIFF(day, s.last_login, CURRENT_DATE) > 60)
  GROUP BY 
    s.student_id, s.display_name, s.enrollment_date, s.age, s.device_access,
    s.preferred_language, sch.school_name, sch.district, s.last_login, s.total_points
),
dropout_categorization AS (
  SELECT 
    *,
    CASE 
      WHEN session_count = 0 THEN 'Never Logged In'
      WHEN session_count > 0 AND total_session_minutes < 10 THEN 'Minimal Platform Usage'
      WHEN session_count > 0 AND lessons_started = 0 THEN 'No Learning Engagement'
      WHEN lessons_started > 0 AND lessons_completed = 0 THEN 'Unable to Complete Lessons'
      WHEN quiz_attempts = 0 AND lessons_completed > 0 THEN 'Skipped Assessments'
      WHEN quizzes_passed = 0 AND quiz_attempts > 0 THEN 'Assessment Failures'
      WHEN notifications_sent > 0 AND notifications_clicked = 0 THEN 'Unresponsive to Engagement'
      WHEN DATEDIFF(day, last_activity_time, CURRENT_DATE) > 14 THEN 'Inactive for 2+ Weeks'
      ELSE 'Other Reasons'
    END as primary_dropout_reason,
    CASE 
      WHEN device_access = 'mobile' AND total_session_minutes < 20 THEN 'Mobile Access Issues'
      WHEN device_access = 'desktop' AND total_session_minutes < 20 THEN 'Desktop Access Issues'
      ELSE NULL
    END as secondary_dropout_reason
  FROM student_engagement 
)
SELECT 
  primary_dropout_reason,
  COUNT(*) as student_count,
  ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) as percentage,
  ROUND(AVG(age), 1) as avg_age,
  ROUND(AVG(session_count), 2) as avg_sessions,
  ROUND(AVG(total_session_minutes), 2) as avg_minutes_spent,
  ROUND(AVG(lessons_started), 2) as avg_lessons_started,
  ROUND(AVG(lessons_completed), 2) as avg_lessons_completed,
  ROUND(AVG(quiz_attempts), 2) as avg_quiz_attempts,
  ROUND(AVG(total_points), 2) as avg_points_earned,
  ROUND(AVG(achievements_earned), 2) as avg_achievements,
  COUNT(DISTINCT CASE WHEN device_access = 'mobile' THEN student_id END) as mobile_users,
  COUNT(DISTINCT CASE WHEN device_access = 'desktop' THEN student_id END) as desktop_users
FROM dropout_categorization
WHERE primary_dropout_reason IS NOT NULL AND primary_dropout_reason <> 'Never Logged In'
GROUP BY primary_dropout_reason
ORDER BY student_count DESC
"""

DROPOUT_BY_STATE_QUERY = """
WITH dropout_by_state AS (
  SELECT 
    sch.state,
    COUNT(DISTINCT s.student_id) as dropout_count,
    COUNT(DISTINCT sch.school_id) as schools_with_dropouts,
    ROUND(AVG(s.age), 1) as avg_age,
    ROUND(AVG(DATEDIFF(day, s.enrollment_date, CURRENT_DATE)), 1) as avg_days_since_enrollment,
    ROUND(AVG(s.total_points), 2) as avg_points_earned,
    COUNT(DISTINCT CASE WHEN s.onboarding_completed = false THEN s.student_id END) as incomplete_onboarding,
    COUNT(DISTINCT CASE WHEN s.is_active = false THEN s.student_id END) as inactive_students,
    COUNT(DISTINCT CASE WHEN s.device_access = 'mobile' THEN s.student_id END) as mobile_users,
    COUNT(DISTINCT CASE WHEN s.device_access = 'desktop' THEN s.student_id END) as desktop_users,
    COUNT(DISTINCT s.preferred_language) as languages_spoken,
    ROUND(100.0 * COUNT(DISTINCT CASE WHEN sch.has_computer_lab = true THEN sch.school_id END) / 
      NULLIF(COUNT(DISTINCT sch.school_id), 0), 2) as pct_schools_with_computer_lab,
    COUNT(DISTINCT CASE WHEN sch.internet_connectivity = 'High Speed' THEN sch.school_id END) as schools_with_high_speed_internet,
    COUNT(DISTINCT CASE WHEN sch.internet_connectivity = 'Low Speed' THEN sch.school_id END) as schools_with_low_speed_internet,
    COUNT(DISTINCT CASE WHEN sch.internet_connectivity = 'No Internet' THEN sch.school_id END) as schools_without_internet
  FROM postgres_apac.base_data.students s
  LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
  WHERE (s.onboarding_completed = true AND DATEDIFF(day, s.last_login, CURRENT_DATE) > 60)
  GROUP BY sch.state
)
SELECT 
  state,
  dropout_count,
  schools_with_dropouts,
  ROUND(100.0 * dropout_count / SUM(dropout_count) OVER (), 2) as pct_of_total_dropouts,
  avg_age,
  avg_days_since_enrollment,
  avg_points_earned,
  incomplete_onboarding,
  inactive_students,
  mobile_users,
  desktop_users,
  languages_spoken,
  pct_schools_with_computer_lab,
  schools_with_high_speed_internet,
  schools_with_low_speed_internet,
  schools_without_internet
FROM dropout_by_state
ORDER BY dropout_count DESC
"""

MODULE_COMPLETION_QUERY = """
SELECT 
    lm.category,
    COUNT(DISTINCT lm.module_id) as total_modules,
    COUNT(DISTINCT sp.student_id) as students_started,
    COUNT(DISTINCT CASE WHEN sp.completion_percentage = 100 THEN sp.student_id END) as students_completed,
    ROUND(100.0 * COUNT(DISTINCT CASE WHEN sp.completion_percentage = 100 THEN sp.student_id END) / 
          NULLIF(COUNT(DISTINCT sp.student_id), 0), 2) as completion_rate,
    COUNT(DISTINCT CASE WHEN sp.completion_percentage > 0 AND sp.completion_percentage < 100 
                        THEN sp.student_id END) as students_in_progress,
    COUNT(DISTINCT CASE WHEN sp.completion_percentage = 0 THEN sp.student_id END) as students_not_started,
    ROUND(AVG(sp.completion_percentage), 1) as avg_completion_percentage,
    ROUND(AVG(sp.time_spent_minutes), 1) as avg_time_spent_minutes,
    COALESCE(SUM(sp.points_earned), 0) as total_points_earned
FROM postgres_apac.base_data.learning_modules lm
LEFT JOIN postgres_apac.base_data.student_progress sp ON lm.module_id = sp.module_id
WHERE lm.is_active = true
GROUP BY lm.category
ORDER BY completion_rate DESC
"""


# Response Models
class ChartResponse(BaseModel):
    data: list[dict[str, Any]]
    chart_type: str


# API Endpoints
@app.get("/")
async def root():
    """Root endpoint with API information"""
    return {
        "message": "Student Analytics API",
        "version": "1.0.0",
        "endpoints": [
            "/api/v1/dropout-reasons",
            "/api/v1/dropouts-by-state",
            "/api/v1/module-completion",
            "/api/v1/all-reports"
        ]
    }


@app.get("/api/v1/dropout-reasons", response_model=ChartResponse)
async def get_dropout_reasons():
    """
    Get dropout reasons split by student count.
    Returns data suitable for a horizontal bar chart.
    """
    try:
        data = execute_query(DROPOUT_REASON_QUERY)
        return ChartResponse(
            data=data,
            chart_type="horizontal_bar"
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/v1/dropouts-by-state", response_model=ChartResponse)
async def get_dropouts_by_state():
    """
    Get dropout statistics split by state.
    Returns data suitable for a country/state chart.
    """
    try:
        data = execute_query(DROPOUT_BY_STATE_QUERY)
        return ChartResponse(
            data=data,
            chart_type="country_chart"
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/v1/module-completion", response_model=ChartResponse)
async def get_module_completion():
    """
    Get students completed split by module category.
    Returns data suitable for a vertical bar chart with line chart.
    """
    try:
        data = execute_query(MODULE_COMPLETION_QUERY)
        return ChartResponse(
            data=data,
            chart_type="vertical_bar_chart_with_line_chart"
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/v1/all-reports")
async def get_all_reports():
    """
    Get all reports in a single response.
    """
    try:
        dropout_reasons = execute_query(DROPOUT_REASON_QUERY)
        dropouts_by_state = execute_query(DROPOUT_BY_STATE_QUERY)
        module_completion = execute_query(MODULE_COMPLETION_QUERY)
        
        return {
            "dropout_reasons": {
                "data": dropout_reasons,
                "chart_type": "horizontal_bar"
            },
            "dropouts_by_state": {
                "data": dropouts_by_state,
                "chart_type": "country_chart"
            },
            "module_completion": {
                "data": module_completion,
                "chart_type": "vertical_bar_chart_with_line_chart"
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy"}


# Run with: uvicorn main:app --reload
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8003)
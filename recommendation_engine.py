"""
Magic Bus Recommendation Engine - Core Intelligence Module (Databricks Version)
Handles: Dropout Prediction, Cohort Matching, Content Personalization, Career Matching, Resume Generation
"""

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler
from typing import Dict, List, Tuple, Optional
from datetime import datetime, timedelta
import json
import logging
from databricks import sql
import os

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class DatabricksConnection:
    """Databricks SQL Connection Manager"""
    
    def __init__(self):
        self.server_hostname = os.getenv(
            "DATABRICKS_SERVER_HOSTNAME",
            "adb-7405616962374519.19.azuredatabricks.net"
        )
        self.http_path = os.getenv(
            "DATABRICKS_HTTP_PATH",
            "/sql/1.0/warehouses/8f5a9850fb0fd35e"
        )
        self.access_token = os.getenv(
            "DATABRICKS_ACCESS_TOKEN",
            "dapi96cc7ed1750c9963b01afc1889406abb-2"
        )
    
    def get_connection(self):
        """Get Databricks SQL connection"""
        return sql.connect(
            server_hostname=self.server_hostname,
            http_path=self.http_path,
            access_token=self.access_token
        )
    
    def execute_query(self, query: str, params: Dict = None) -> List[Dict]:
        """Execute query and return results as list of dictionaries"""
        connection = self.get_connection()
        cursor = connection.cursor()
        
        try:
            # Replace parameter placeholders for Databricks
            if params:
                for key, value in params.items():
                    # Handle different data types
                    if isinstance(value, str):
                        query = query.replace(f":{key}", f"'{value}'")
                    else:
                        query = query.replace(f":{key}", str(value))
            
            cursor.execute(query)
            
            # Get column names
            columns = [desc[0] for desc in cursor.description]
            
            # Fetch all rows and convert to list of dicts
            results = []
            for row in cursor.fetchall():
                results.append(dict(zip(columns, row)))
            
            return results
            
        except Exception as e:
            logger.error(f"Query execution error: {e}")
            raise
        finally:
            cursor.close()
            connection.close()


# Initialize Databricks connection
db_conn = DatabricksConnection()


class DropoutPredictor:
    """Predicts student dropout risk using ML + Rule-based approach"""
    
    def __init__(self):
        self.scaler = StandardScaler()
        self.risk_weights = {
            'days_since_last_login': 0.25,
            'login_streak': 0.15,
            'completion_rate': 0.20,
            'avg_quiz_score': 0.15,
            'session_frequency': 0.15,
            'onboarding_status': 0.10
        }
    
    def predict_dropout_risk(self, student_id: int) -> Dict:
        """Predict dropout risk for a student"""
        
        query = """
        WITH student_metrics AS (
            SELECT 
                s.student_id,
                s.display_name,
                s.enrollment_date,
                s.last_login,
                s.login_streak,
                s.onboarding_completed,
                s.total_points,
                COALESCE(DATEDIFF(CURRENT_TIMESTAMP(), s.last_login), 999) as days_since_last_login,
                COALESCE(DATEDIFF(CURRENT_TIMESTAMP(), s.enrollment_date), 1) as days_since_enrollment,
                
                COUNT(DISTINCT sp.lesson_id) as lessons_started,
                COUNT(DISTINCT CASE WHEN sp.status = 'completed' THEN sp.lesson_id END) as lessons_completed,
                COALESCE(AVG(sp.completion_percentage), 0) as avg_completion_pct,
                COALESCE(SUM(sp.time_spent_minutes), 0) as total_time_spent,
                
                COUNT(DISTINCT qa.attempt_id) as total_quiz_attempts,
                COALESCE(AVG(qa.score), 0) as avg_quiz_score,
                COALESCE(AVG(CASE WHEN qa.passed THEN 100 ELSE 0 END), 0) as quiz_pass_rate,
                
                COUNT(DISTINCT us.session_id) as total_sessions,
                COALESCE(AVG(us.duration_minutes), 0) as avg_session_duration
                
            FROM postgres_apac.base_data.students s
            LEFT JOIN postgres_apac.base_data.student_progress sp ON s.student_id = sp.student_id
            LEFT JOIN postgres_apac.base_data.quiz_attempts qa ON s.student_id = qa.student_id
            LEFT JOIN postgres_apac.base_data.user_sessions us ON s.student_id = us.student_id
            WHERE s.student_id = :student_id
            GROUP BY s.student_id, s.display_name, s.enrollment_date, s.last_login, 
                     s.login_streak, s.onboarding_completed, s.total_points
        )
        SELECT 
            *,
            CASE WHEN days_since_enrollment > 0 
                 THEN ROUND((total_sessions / days_since_enrollment) * 100, 2)
                 ELSE 0 END as session_frequency_score,
            CASE WHEN lessons_started > 0 
                 THEN ROUND((lessons_completed / lessons_started) * 100, 2)
                 ELSE 0 END as completion_rate
        FROM student_metrics
        """
        
        results = db_conn.execute_query(query, {"student_id": student_id})
        
        if not results:
            raise ValueError(f"Student {student_id} not found")
        
        data = results[0]
        
        # Calculate risk score (0-100)
        risk_score = 0
        risk_factors = []
        recommendations = []
        
        # Factor 1: Login Activity (25 points)
        days_inactive = data['days_since_last_login']
        if days_inactive > 14:
            risk_score += 25
            risk_factors.append("No activity for 2+ weeks")
            recommendations.append("Send immediate engagement notification")
        elif days_inactive > 7:
            risk_score += 15
            risk_factors.append("Inactive for over a week")
            recommendations.append("Send motivational reminder")
        elif days_inactive > 3:
            risk_score += 5
        
        # Factor 2: Login Streak (15 points)
        if data['login_streak'] == 0:
            risk_score += 15
            risk_factors.append("Zero login streak")
            recommendations.append("Implement daily challenge to rebuild habit")
        elif data['login_streak'] < 3:
            risk_score += 10
            risk_factors.append("Low login consistency")
        
        # Factor 3: Completion Rate (20 points)
        completion_rate = float(data['completion_rate'] or 0)
        if completion_rate < 30:
            risk_score += 20
            risk_factors.append(f"Low completion rate: {completion_rate:.1f}%")
            recommendations.append("Assign shorter, easier modules")
        elif completion_rate < 60:
            risk_score += 10
            risk_factors.append(f"Moderate completion: {completion_rate:.1f}%")
        
        # Factor 4: Quiz Performance (15 points)
        avg_quiz_score = float(data['avg_quiz_score'] or 0)
        if avg_quiz_score < 50 and data['total_quiz_attempts'] > 0:
            risk_score += 15
            risk_factors.append(f"Poor quiz performance: {avg_quiz_score:.1f}%")
            recommendations.append("Provide additional learning support")
        elif avg_quiz_score < 70 and data['total_quiz_attempts'] > 0:
            risk_score += 8
        
        # Factor 5: Session Frequency (15 points)
        session_freq = float(data['session_frequency_score'] or 0)
        if session_freq < 10:
            risk_score += 15
            risk_factors.append("Very low session frequency")
            recommendations.append("Schedule 1-on-1 mentor check-in")
        elif session_freq < 30:
            risk_score += 8
        
        # Factor 6: Onboarding (10 points)
        if not data['onboarding_completed'] and data['days_since_enrollment'] > 14:
            risk_score += 10
            risk_factors.append("Onboarding not completed after 2 weeks")
            recommendations.append("Assign onboarding buddy/mentor")
        
        # Determine risk level
        if risk_score >= 70:
            risk_level = "Critical Risk"
            priority = 1
        elif risk_score >= 50:
            risk_level = "High Risk"
            priority = 2
        elif risk_score >= 30:
            risk_level = "Medium Risk"
            priority = 3
        else:
            risk_level = "Low Risk"
            priority = 4
        
        if not recommendations:
            recommendations.append("Continue current engagement strategy")
        
        if data['total_points'] < 100:
            recommendations.append("Create gamified challenges to boost points")
        
        return {
            "student_id": student_id,
            "student_name": data['display_name'],
            "dropout_risk_score": min(risk_score, 100),
            "risk_level": risk_level,
            "priority": priority,
            "risk_factors": risk_factors,
            "recommendations": recommendations,
            "metrics": {
                "days_since_last_login": days_inactive,
                "login_streak": data['login_streak'],
                "completion_rate": completion_rate,
                "avg_quiz_score": avg_quiz_score,
                "total_sessions": data['total_sessions'],
                "lessons_completed": data['lessons_completed'],
                "total_points": data['total_points']
            },
            "predicted_at": datetime.utcnow().isoformat()
        }


class CohortRecommender:
    """Recommends optimal cohorts for students"""
    
    def find_optimal_cohort(self, student_id: int) -> Dict:
        """Find best matching cohort for a student"""
        
        # Get student profile
        student_query = """
        SELECT 
            s.student_id,
            s.age,
            s.grade,
            s.preferred_language,
            s.login_streak,
            s.device_access,
            sch.state,
            sch.district,
            COALESCE(AVG(ss.proficiency_level), 0) as avg_skill_level,
            CASE 
                WHEN s.login_streak > 7 THEN 'High'
                WHEN s.login_streak > 3 THEN 'Medium'
                ELSE 'Low'
            END as engagement_level,
            CONCAT_WS(', ', COLLECT_SET(cp.industry_sector)) as interest_sectors
        FROM postgres_apac.base_data.students s
        LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
        LEFT JOIN postgres_apac.base_data.student_skills ss ON s.student_id = ss.student_id
        LEFT JOIN postgres_apac.base_data.career_interests ci ON s.student_id = ci.student_id
        LEFT JOIN postgres_apac.base_data.career_pathways cp ON ci.pathway_id = cp.pathway_id
        WHERE s.student_id = :student_id
        GROUP BY s.student_id, s.age, s.grade, s.preferred_language, s.login_streak, 
                 s.device_access, sch.state, sch.district
        """
        
        student_results = db_conn.execute_query(student_query, {"student_id": student_id})
        
        if not student_results:
            raise ValueError(f"Student {student_id} not found")
        
        student = student_results[0]
        
        # Find similar students for cohort
        cohort_query = """
        WITH student_profiles AS (
            SELECT 
                s.student_id,
                s.age,
                s.preferred_language,
                s.login_streak,
                sch.state,
                sch.district,
                COALESCE(AVG(ss.proficiency_level), 0) as avg_skill_level,
                CASE 
                    WHEN s.login_streak > 7 THEN 'High'
                    WHEN s.login_streak > 3 THEN 'Medium'
                    ELSE 'Low'
                END as engagement_level
            FROM postgres_apac.base_data.students s
            LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
            LEFT JOIN postgres_apac.base_data.student_skills ss ON s.student_id = ss.student_id
            WHERE s.is_active = true
            AND s.student_id != :student_id
            GROUP BY s.student_id, s.age, s.preferred_language, s.login_streak, sch.state, sch.district
        )
        SELECT 
            state,
            district,
            preferred_language,
            engagement_level,
            COUNT(*) as cohort_size,
            ROUND(AVG(avg_skill_level), 2) as avg_skill_level,
            MIN(age) as min_age,
            MAX(age) as max_age,
            (
                CASE WHEN preferred_language = :language THEN 30 ELSE 0 END +
                CASE WHEN state = :state THEN 20 ELSE 0 END +
                CASE WHEN engagement_level = :engagement THEN 25 ELSE 0 END +
                CASE WHEN ABS(AVG(avg_skill_level) - :skill_level) < 1 THEN 25 ELSE 
                     CASE WHEN ABS(AVG(avg_skill_level) - :skill_level) < 2 THEN 15 ELSE 0 END 
                END
            ) as match_score
        FROM student_profiles
        GROUP BY state, district, preferred_language, engagement_level
        HAVING COUNT(*) >= 5 AND COUNT(*) <= 25
        ORDER BY match_score DESC
        LIMIT 5
        """
        
        cohorts = db_conn.execute_query(cohort_query, {
            "student_id": student_id,
            "language": student['preferred_language'],
            "state": student['state'] or "",
            "engagement": student['engagement_level'],
            "skill_level": float(student['avg_skill_level'] or 0)
        })
        
        recommendations = []
        for idx, cohort in enumerate(cohorts, 1):
            cohort_id = f"COHORT_{cohort['state']}_{cohort['preferred_language']}_{cohort['engagement_level']}".replace(" ", "_")
            
            recommendations.append({
                "rank": idx,
                "cohort_id": cohort_id,
                "cohort_name": f"{cohort['state']} - {cohort['preferred_language']} - {cohort['engagement_level']} Engagement",
                "match_score": float(cohort['match_score']),
                "cohort_size": cohort['cohort_size'],
                "avg_skill_level": float(cohort['avg_skill_level']),
                "language": cohort['preferred_language'],
                "region": f"{cohort['district']}, {cohort['state']}",
                "engagement_level": cohort['engagement_level'],
                "age_range": f"{cohort['min_age']}-{cohort['max_age']}",
                "recommended_start_date": (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d")
            })
        
        return {
            "student_id": student_id,
            "student_profile": {
                "language": student['preferred_language'],
                "region": f"{student['district']}, {student['state']}",
                "engagement_level": student['engagement_level'],
                "skill_level": float(student['avg_skill_level'] or 0)
            },
            "recommended_cohorts": recommendations,
            "generated_at": datetime.utcnow().isoformat()
        }


class ContentPersonalizer:
    """Personalizes learning content"""
    
    def recommend_content(self, student_id: int, limit: int = 10) -> Dict:
        """Recommend personalized learning content"""
        
        query = """
        WITH student_profile AS (
            SELECT 
                s.student_id,
                s.preferred_language,
                s.grade,
                COALESCE(AVG(ss.proficiency_level), 1) as avg_proficiency
            FROM postgres_apac.base_data.students s
            LEFT JOIN postgres_apac.base_data.student_skills ss ON s.student_id = ss.student_id
            WHERE s.student_id = :student_id
            GROUP BY s.student_id, s.preferred_language, s.grade
        ),
        relevant_modules AS (
            SELECT 
                lm.module_id,
                lm.module_name,
                lm.category,
                lm.difficulty_level,
                lm.estimated_hours,
                lm.total_lessons,
                lm.description,
                (
                    CASE WHEN lm.difficulty_level = 'Beginner' AND sp.avg_proficiency < 2 THEN 30
                         WHEN lm.difficulty_level = 'Intermediate' AND sp.avg_proficiency BETWEEN 2 AND 3 THEN 30
                         WHEN lm.difficulty_level = 'Advanced' AND sp.avg_proficiency > 3 THEN 30
                         ELSE 10 END +
                    CASE WHEN lm.is_mandatory THEN 20 ELSE 0 END +
                    CASE WHEN CAST(lm.target_grade AS STRING) = CAST(sp.grade AS STRING) THEN 15 ELSE 5 END
                ) as relevance_score
            FROM postgres_apac.base_data.learning_modules lm
            CROSS JOIN student_profile sp
            WHERE lm.is_active = true
            AND NOT EXISTS (
                SELECT 1 FROM postgres_apac.base_data.student_progress prog
                WHERE prog.student_id = :student_id 
                AND prog.module_id = lm.module_id 
                AND prog.status = 'completed'
            )
        )
        SELECT 
            module_id,
            module_name,
            category,
            difficulty_level,
            estimated_hours,
            total_lessons,
            description,
            relevance_score,
            ROW_NUMBER() OVER (ORDER BY relevance_score DESC, estimated_hours ASC) as rank
        FROM relevant_modules
        ORDER BY relevance_score DESC, estimated_hours ASC
        LIMIT :limit
        """
        
        modules = db_conn.execute_query(query, {"student_id": student_id, "limit": limit})
        
        recommendations = []
        for module in modules:
            recommendations.append({
                "content_id": module['module_id'],
                "content_type": "module",
                "title": module['module_name'],
                "category": module['category'],
                "difficulty_level": module['difficulty_level'],
                "estimated_hours": float(module['estimated_hours'] or 0),
                "total_lessons": module['total_lessons'],
                "description": module['description'],
                "relevance_score": float(module['relevance_score']),
                "rank": module['rank'],
                "reason": self._generate_recommendation_reason(module)
            })
        
        return {
            "student_id": student_id,
            "recommended_content": recommendations,
            "total_recommendations": len(recommendations),
            "generated_at": datetime.utcnow().isoformat()
        }
    
    def _generate_recommendation_reason(self, module) -> str:
        """Generate human-readable reason"""
        reasons = []
        
        if module['relevance_score'] >= 50:
            reasons.append("Highly relevant to your profile")
        
        if module['difficulty_level'] == "Beginner":
            reasons.append("Great starting point")
        elif module['difficulty_level'] == "Intermediate":
            reasons.append("Builds on your current skills")
        
        if module['total_lessons'] <= 5:
            reasons.append("Quick to complete")
        
        return " • ".join(reasons) if reasons else "Recommended for skill development"


class CareerMatcher:
    """Matches students with career pathways"""
    
    def match_careers(self, student_id: int, top_n: int = 5) -> Dict:
        """Match student with career pathways"""
        
        query = """
        WITH student_skills AS (
            SELECT 
                ss.student_id,
                ss.skill_id,
                sk.skill_name,
                ss.proficiency_level,
                sc.category_name
            FROM postgres_apac.base_data.student_skills ss
            JOIN postgres_apac.base_data.skills sk ON ss.skill_id = sk.skill_id
            JOIN postgres_apac.base_data.skill_categories sc ON sk.category_id = sc.category_id
            WHERE ss.student_id = :student_id AND ss.proficiency_level >= 2
        ),
        career_requirements AS (
            SELECT 
                cp.pathway_id,
                cp.pathway_name,
                cp.industry_sector,
                cp.description,
                cp.entry_salary_range,
                cp.job_availability,
                cp.growth_potential,
                cp.education_required,
                cp.related_modules,
                COUNT(ps.skill_id) as total_required_skills,
                COUNT(CASE WHEN ss.skill_id IS NOT NULL THEN 1 END) as matched_skills,
                COLLECT_LIST(CASE WHEN ss.skill_id IS NULL THEN sk.skill_name END) as skill_gaps
            FROM postgres_apac.base_data.career_pathways cp
            LEFT JOIN postgres_apac.base_data.pathway_skills ps ON cp.pathway_id = ps.pathway_id
            LEFT JOIN postgres_apac.base_data.skills sk ON ps.skill_id = sk.skill_id
            LEFT JOIN student_skills ss ON ps.skill_id = ss.skill_id
            WHERE cp.is_active = true
            GROUP BY cp.pathway_id, cp.pathway_name, cp.industry_sector, cp.description,
                     cp.entry_salary_range, cp.job_availability, cp.growth_potential,
                     cp.education_required, cp.related_modules
        )
        SELECT 
            *,
            CASE WHEN total_required_skills > 0 
                 THEN ROUND((matched_skills / total_required_skills * 100), 2)
                 ELSE 0 END as match_percentage,
            (
                COALESCE(matched_skills * 20, 0) +
                CASE WHEN job_availability = 'High' THEN 20 ELSE 10 END +
                CASE WHEN growth_potential = 'High' THEN 15 ELSE 5 END
            ) as match_score
        FROM career_requirements
        ORDER BY match_score DESC, match_percentage DESC
        LIMIT :top_n
        """
        
        careers = db_conn.execute_query(query, {"student_id": student_id, "top_n": top_n})
        
        matches = []
        for career in careers:
            matches.append({
                "pathway_id": career['pathway_id'],
                "pathway_name": career['pathway_name'],
                "industry_sector": career['industry_sector'],
                "match_score": float(career['match_score']),
                "match_percentage": float(career['match_percentage']),
                "description": career['description'],
                "salary_range": career['entry_salary_range'],
                "job_availability": career['job_availability'],
                "growth_potential": career['growth_potential'],
                "education_required": career['education_required'],
                "skills_matched": career['matched_skills'],
                "total_skills_required": career['total_required_skills'],
                "skill_gaps": career['skill_gaps'] or [],
                "recommended_modules": career['related_modules'].split(", ") if career['related_modules'] else []
            })
        
        return {
            "student_id": student_id,
            "career_matches": matches,
            "total_matches": len(matches),
            "generated_at": datetime.utcnow().isoformat()
        }


class ResumeBuilder:
    """Builds professional resumes"""
    
    def generate_resume(self, student_id: int) -> Dict:
        """Generate comprehensive resume"""
        
        query = """
        SELECT 
            s.student_id,
            s.display_name,
            s.email,
            s.age,
            s.grade,
            s.preferred_language,
            s.total_points,
            s.current_level,
            sch.school_name,
            sch.district,
            sch.state
        FROM postgres_apac.base_data.students s
        LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
        WHERE s.student_id = :student_id
        """
        
        results = db_conn.execute_query(query, {"student_id": student_id})
        
        if not results:
            raise ValueError(f"Student {student_id} not found")
        
        data = results[0]
        
        # Get skills
        skills_query = """
        SELECT 
            sk.skill_name,
            sc.category_name,
            ss.proficiency_level,
            ss.proficiency_label,
            ss.practice_hours,
            ss.certified
        FROM postgres_apac.base_data.student_skills ss
        JOIN postgres_apac.base_data.skills sk ON ss.skill_id = sk.skill_id
        JOIN postgres_apac.base_data.skill_categories sc ON sk.category_id = sc.category_id
        WHERE ss.student_id = :student_id AND ss.proficiency_level >= 2
        ORDER BY ss.proficiency_level DESC
        """
        skills = db_conn.execute_query(skills_query, {"student_id": student_id})
        
        # Get achievements
        achievements_query = """
        SELECT 
            a.achievement_name,
            a.category,
            a.badge_color,
            a.points_value,
            sa.earned_at
        FROM postgres_apac.base_data.student_achievements sa
        JOIN postgres_apac.base_data.achievements a ON sa.achievement_id = a.achievement_id
        WHERE sa.student_id = :student_id
        ORDER BY sa.earned_at DESC
        """
        achievements = db_conn.execute_query(achievements_query, {"student_id": student_id})
        
        # Get completed modules
        modules_query = """
        SELECT 
            lm.module_name,
            lm.category,
            sp.completed_at,
            sp.points_earned
        FROM postgres_apac.base_data.student_progress sp
        JOIN postgres_apac.base_data.learning_modules lm ON sp.module_id = lm.module_id
        WHERE sp.student_id = :student_id AND sp.status = 'completed'
        ORDER BY sp.completed_at DESC
        """
        modules = db_conn.execute_query(modules_query, {"student_id": student_id})
        
        # Generate summary
        skill_list = ', '.join([s['skill_name'] for s in skills[:3]]) if skills else "various skills"
        summary = f"Motivated young professional with demonstrated competency in {skill_list}. Completed comprehensive training through Magic Bus program, earning {len(achievements)} achievements. Proven ability to learn quickly and apply new skills effectively."
        
        # Build resume
        resume = {
            "student_id": student_id,
            "personal_info": {
                "full_name": data['display_name'],
                "email": data['email'],
                "location": f"{data['district']}, {data['state']}",
                "age": data['age'],
                "preferred_language": data['preferred_language']
            },
            "professional_summary": summary,
            "skills": self._format_skills(skills),
            "education": [{
                "institution": data['school_name'] or "Magic Bus Training Program",
                "level": f"Grade {data['grade']}" if data['grade'] else "Vocational Training",
                "location": f"{data['district']}, {data['state']}",
                "achievements": f"Current Level: {data['current_level']}, Total Points: {data['total_points']}"
            }],
            "certifications": [f"{m['module_name']} - {m['category']}" for m in modules[:10]],
            "achievements": self._format_achievements(achievements),
            "training_modules_completed": len(modules),
            "total_training_hours": sum([m.get('points_earned', 0) for m in modules]) / 10,
            "generated_at": datetime.utcnow().isoformat()
        }
        
        return resume
    
    def _format_skills(self, skills: List[Dict]) -> List[Dict]:
        """Format skills by category"""
        skills_by_category = {}
        for skill in skills:
            category = skill.get('category_name', 'General')
            if category not in skills_by_category:
                skills_by_category[category] = []
            skills_by_category[category].append({
                "name": skill['skill_name'],
                "proficiency": skill['proficiency_label'],
                "certified": skill.get('certified', False)
            })
        
        return [
            {"category": cat, "skills": sk}
            for cat, sk in skills_by_category.items()
        ]
    
    def _format_achievements(self, achievements: List[Dict]) -> List[Dict]:
        """Format achievements"""
        return [
            {
                "title": ach['achievement_name'],
                "category": ach.get('category', 'General'),
                "badge": ach.get('badge_color', '').title() if ach.get('badge_color') else '',
                "date": str(ach.get('earned_at', '')).split('T')[0] if ach.get('earned_at') else None
            }
            for ach in achievements[:15]
        ]

class StudentManager:
    """Manages student data retrieval and screening"""
    
    def list_students(
        self,
        page: int = 1,
        page_size: int = 20,
        status: str = None,
        school_id: int = None,
        grade: int = None,
        search: str = None,
        sort_by: str = "student_id",
        sort_order: str = "asc"
    ) -> Dict:
        """List students with pagination and filtering"""
        
        # Build WHERE clause
        conditions = ["1=1"]
        
        if status and status != "all":
            if status == "active":
                conditions.append("s.is_active = true")
            elif status == "inactive":
                conditions.append("s.is_active = false")
        
        if school_id:
            conditions.append(f"s.school_id = {school_id}")
        
        if grade:
            conditions.append(f"s.grade = {grade}")
        
        if search:
            conditions.append(f"(LOWER(s.display_name) LIKE LOWER('%{search}%') OR s.student_code LIKE '%{search}%' OR s.email LIKE '%{search}%')")
        
        where_clause = " AND ".join(conditions)
        
        # Map sort fields
        sort_field_map = {
            "student_id": "s.student_id",
            "name": "s.display_name",
            "age": "s.age",
            "grade": "s.grade",
            "total_points": "s.total_points",
            "last_login": "s.last_login",
            "enrollment_date": "s.enrollment_date"
        }
        sort_field = sort_field_map.get(sort_by, "s.student_id")
        
        # Count query
        count_query = f"""
        SELECT COUNT(*) as total
        FROM postgres_apac.base_data.students s
        WHERE {where_clause}
        """
        
        count_result = db_conn.execute_query(count_query)
        total_count = count_result[0]['total'] if count_result else 0
        
        # Main query
        offset = (page - 1) * page_size
        
        query = f"""
        SELECT 
            s.student_id,
            s.student_code,
            s.display_name,
            s.email,
            s.age,
            s.grade,
            s.section,
            s.date_of_birth,
            s.enrollment_date,
            s.is_active,
            s.onboarding_completed,
            s.total_points,
            s.current_level,
            s.login_streak,
            s.last_login,
            s.preferred_language,
            s.device_access,
            sch.school_name,
            sch.district,
            sch.state,
            sch.school_type,
            DATEDIFF(CURRENT_DATE(), s.enrollment_date) as days_since_enrollment,
            COALESCE(DATEDIFF(CURRENT_DATE(), s.last_login), 999) as days_since_last_login,
            
            -- Aggregated metrics
            COALESCE(progress.lessons_completed, 0) as lessons_completed,
            COALESCE(progress.modules_completed, 0) as modules_completed,
            COALESCE(quiz_stats.total_attempts, 0) as quiz_attempts,
            COALESCE(quiz_stats.avg_score, 0) as avg_quiz_score,
            COALESCE(quiz_stats.pass_rate, 0) as quiz_pass_rate,
            COALESCE(skill_stats.total_skills, 0) as skills_acquired,
            COALESCE(skill_stats.avg_proficiency, 0) as avg_skill_proficiency,
            COALESCE(achievement_stats.total_achievements, 0) as achievements_earned
            
        FROM postgres_apac.base_data.students s
        LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
        
        -- Progress aggregation
        LEFT JOIN (
            SELECT 
                student_id,
                COUNT(DISTINCT CASE WHEN status = 'completed' THEN lesson_id END) as lessons_completed,
                COUNT(DISTINCT CASE WHEN status = 'completed' THEN module_id END) as modules_completed
            FROM postgres_apac.base_data.student_progress
            GROUP BY student_id
        ) progress ON s.student_id = progress.student_id
        
        -- Quiz stats aggregation
        LEFT JOIN (
            SELECT 
                student_id,
                COUNT(*) as total_attempts,
                ROUND(AVG(score), 2) as avg_score,
                ROUND(AVG(CASE WHEN passed THEN 100 ELSE 0 END), 2) as pass_rate
            FROM postgres_apac.base_data.quiz_attempts
            GROUP BY student_id
        ) quiz_stats ON s.student_id = quiz_stats.student_id
        
        -- Skill stats aggregation
        LEFT JOIN (
            SELECT 
                student_id,
                COUNT(*) as total_skills,
                ROUND(AVG(proficiency_level), 2) as avg_proficiency
            FROM postgres_apac.base_data.student_skills
            WHERE proficiency_level >= 1
            GROUP BY student_id
        ) skill_stats ON s.student_id = skill_stats.student_id
        
        -- Achievement stats aggregation
        LEFT JOIN (
            SELECT 
                student_id,
                COUNT(*) as total_achievements
            FROM postgres_apac.base_data.student_achievements
            GROUP BY student_id
        ) achievement_stats ON s.student_id = achievement_stats.student_id
        
        WHERE {where_clause}
        ORDER BY {sort_field} {sort_order.upper()}
        LIMIT {page_size} OFFSET {offset}
        """
        
        results = db_conn.execute_query(query)
        
        students = []
        for row in results:
            # Calculate screening score
            screening_score = self._calculate_screening_score(row)
            screening_status = self._determine_screening_status(row, screening_score)
            
            students.append({
                "student_id": row['student_id'],
                "student_code": row['student_code'],
                "name": row['display_name'],
                "email": row['email'],
                "age": row['age'],
                "grade": row['grade'],
                "section": row['section'],
                "date_of_birth": str(row['date_of_birth']) if row['date_of_birth'] else None,
                "enrollment_date": str(row['enrollment_date']) if row['enrollment_date'] else None,
                "is_active": row['is_active'],
                "onboarding_completed": row['onboarding_completed'],
                "total_points": row['total_points'],
                "current_level": row['current_level'],
                "login_streak": row['login_streak'],
                "last_login": str(row['last_login']) if row['last_login'] else None,
                "preferred_language": row['preferred_language'],
                "device_access": row['device_access'],
                "school": {
                    "name": row['school_name'],
                    "district": row['district'],
                    "state": row['state'],
                    "type": row['school_type']
                },
                "metrics": {
                    "days_since_enrollment": row['days_since_enrollment'],
                    "days_since_last_login": row['days_since_last_login'],
                    "lessons_completed": row['lessons_completed'],
                    "modules_completed": row['modules_completed'],
                    "quiz_attempts": row['quiz_attempts'],
                    "avg_quiz_score": float(row['avg_quiz_score']),
                    "quiz_pass_rate": float(row['quiz_pass_rate']),
                    "skills_acquired": row['skills_acquired'],
                    "avg_skill_proficiency": float(row['avg_skill_proficiency']),
                    "achievements_earned": row['achievements_earned']
                },
                "screening": {
                    "score": screening_score,
                    "status": screening_status,
                    "days_in_process": row['days_since_enrollment']
                }
            })
        
        return {
            "students": students,
            "pagination": {
                "page": page,
                "page_size": page_size,
                "total_count": total_count,
                "total_pages": (total_count + page_size - 1) // page_size,
                "has_next": page * page_size < total_count,
                "has_previous": page > 1
            },
            "filters_applied": {
                "status": status,
                "school_id": school_id,
                "grade": grade,
                "search": search
            },
            "generated_at": datetime.utcnow().isoformat()
        }
    
    def get_student_details(self, student_id: int) -> Dict:
        """Get comprehensive details for a single student"""
        
        # Basic student info
        student_query = """
        SELECT 
            s.*,
            sch.school_name,
            sch.district,
            sch.state,
            sch.school_type,
            sch.primary_language as school_language,
            t.display_name as teacher_name,
            t.email as teacher_email
        FROM postgres_apac.base_data.students s
        LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
        LEFT JOIN postgres_apac.base_data.teachers t ON sch.school_id = t.school_id AND t.role = 'Lead Teacher'
        WHERE s.student_id = :student_id
        """
        
        student_result = db_conn.execute_query(student_query, {"student_id": student_id})
        
        if not student_result:
            raise ValueError(f"Student {student_id} not found")
        
        student = student_result[0]
        
        # Get skills
        skills_query = """
        SELECT 
            sk.skill_name,
            sk.skill_code,
            sc.category_name,
            ss.proficiency_level,
            ss.proficiency_label,
            ss.practice_hours,
            ss.certified,
            ss.improvement_trend,
            ss.last_practiced_at,
            ss.xp_earned
        FROM postgres_apac.base_data.student_skills ss
        JOIN postgres_apac.base_data.skills sk ON ss.skill_id = sk.skill_id
        JOIN postgres_apac.base_data.skill_categories sc ON sk.category_id = sc.category_id
        WHERE ss.student_id = :student_id
        ORDER BY ss.proficiency_level DESC
        """
        skills = db_conn.execute_query(skills_query, {"student_id": student_id})
        
        # Get progress
        progress_query = """
        SELECT 
            lm.module_name,
            lm.category,
            l.lesson_title,
            sp.status,
            sp.completion_percentage,
            sp.time_spent_minutes,
            sp.points_earned,
            sp.started_at,
            sp.completed_at
        FROM postgres_apac.base_data.student_progress sp
        JOIN postgres_apac.base_data.learning_modules lm ON sp.module_id = lm.module_id
        LEFT JOIN postgres_apac.base_data.lessons l ON sp.lesson_id = l.lesson_id
        WHERE sp.student_id = :student_id
        ORDER BY sp.updated_at DESC
        LIMIT 20
        """
        progress = db_conn.execute_query(progress_query, {"student_id": student_id})
        
        # Get quiz attempts
        quiz_query = """
        SELECT 
            q.quiz_title,
            q.quiz_type,
            qa.score,
            qa.passed,
            qa.questions_attempted,
            qa.questions_correct,
            qa.time_taken_seconds,
            qa.attempt_number,
            qa.completed_at
        FROM postgres_apac.base_data.quiz_attempts qa
        JOIN postgres_apac.base_data.quizzes q ON qa.quiz_id = q.quiz_id
        WHERE qa.student_id = :student_id
        ORDER BY qa.completed_at DESC
        LIMIT 20
        """
        quizzes = db_conn.execute_query(quiz_query, {"student_id": student_id})
        
        # Get achievements
        achievements_query = """
        SELECT 
            a.achievement_name,
            a.category,
            a.badge_color,
            a.points_value,
            a.rarity,
            sa.earned_at,
            sa.points_awarded
        FROM postgres_apac.base_data.student_achievements sa
        JOIN postgres_apac.base_data.achievements a ON sa.achievement_id = a.achievement_id
        WHERE sa.student_id = :student_id
        ORDER BY sa.earned_at DESC
        """
        achievements = db_conn.execute_query(achievements_query, {"student_id": student_id})
        
        # Get career interests
        career_query = """
        SELECT 
            cp.pathway_name,
            cp.industry_sector,
            cp.entry_salary_range,
            cp.growth_potential,
            ci.interest_level,
            ci.confidence_score,
            ci.is_primary_interest,
            ci.last_explored_at
        FROM postgres_apac.base_data.career_interests ci
        JOIN postgres_apac.base_data.career_pathways cp ON ci.pathway_id = cp.pathway_id
        WHERE ci.student_id = :student_id
        ORDER BY ci.confidence_score DESC
        """
        careers = db_conn.execute_query(career_query, {"student_id": student_id})
        
        # Get session history
        sessions_query = """
        SELECT 
            session_id,
            device_type,
            device_os,
            browser,
            login_time,
            logout_time,
            duration_minutes,
            pages_viewed,
            lessons_accessed,
            quizzes_attempted
        FROM postgres_apac.base_data.user_sessions
        WHERE student_id = :student_id
        ORDER BY login_time DESC
        LIMIT 10
        """
        sessions = db_conn.execute_query(sessions_query, {"student_id": student_id})
        
        # Get points history
        points_query = """
        SELECT 
            source_type,
            points_amount,
            transaction_type,
            description,
            balance_after,
            created_at
        FROM postgres_apac.base_data.points_ledger
        WHERE student_id = :student_id
        ORDER BY created_at DESC
        LIMIT 20
        """
        points_history = db_conn.execute_query(points_query, {"student_id": student_id})
        
        # Get notifications
        notifications_query = """
        SELECT 
            title,
            message,
            notification_type,
            category,
            is_read,
            created_at
        FROM postgres_apac.base_data.notifications
        WHERE student_id = :student_id
        ORDER BY created_at DESC
        LIMIT 10
        """
        notifications = db_conn.execute_query(notifications_query, {"student_id": student_id})
        
        # Calculate screening score
        screening_data = {
            'onboarding_completed': student['onboarding_completed'],
            'days_since_enrollment': (datetime.now().date() - student['enrollment_date']).days if student['enrollment_date'] else 0,
            'lessons_completed': len([p for p in progress if p['status'] == 'completed']),
            'avg_quiz_score': sum([q['score'] for q in quizzes]) / len(quizzes) if quizzes else 0,
            'skills_acquired': len([s for s in skills if s['proficiency_level'] >= 2]),
            'login_streak': student['login_streak'],
            'total_points': student['total_points']
        }
        screening_score = self._calculate_screening_score(screening_data)
        
        return {
            "student_id": student_id,
            "personal_info": {
                "student_code": student['student_code'],
                "name": student['display_name'],
                "email": student['email'],
                "age": student['age'],
                "date_of_birth": str(student['date_of_birth']) if student['date_of_birth'] else None,
                "grade": student['grade'],
                "section": student['section'],
                "preferred_language": student['preferred_language'],
                "device_access": student['device_access']
            },
            "enrollment_info": {
                "enrollment_date": str(student['enrollment_date']) if student['enrollment_date'] else None,
                "is_active": student['is_active'],
                "onboarding_completed": student['onboarding_completed'],
                "current_level": student['current_level'],
                "total_points": student['total_points'],
                "login_streak": student['login_streak'],
                "last_login": str(student['last_login']) if student['last_login'] else None
            },
            "school_info": {
                "school_name": student['school_name'],
                "district": student['district'],
                "state": student['state'],
                "school_type": student['school_type'],
                "teacher_name": student['teacher_name'],
                "teacher_email": student['teacher_email']
            },
            "skills": [
                {
                    "name": s['skill_name'],
                    "code": s['skill_code'],
                    "category": s['category_name'],
                    "proficiency_level": s['proficiency_level'],
                    "proficiency_label": s['proficiency_label'],
                    "practice_hours": float(s['practice_hours']) if s['practice_hours'] else 0,
                    "certified": s['certified'],
                    "trend": s['improvement_trend'],
                    "xp_earned": s['xp_earned']
                }
                for s in skills
            ],
            "learning_progress": [
                {
                    "module": p['module_name'],
                    "category": p['category'],
                    "lesson": p['lesson_title'],
                    "status": p['status'],
                    "completion_percentage": p['completion_percentage'],
                    "time_spent_minutes": p['time_spent_minutes'],
                    "points_earned": p['points_earned'],
                    "started_at": str(p['started_at']) if p['started_at'] else None,
                    "completed_at": str(p['completed_at']) if p['completed_at'] else None
                }
                for p in progress
            ],
            "quiz_history": [
                {
                    "title": q['quiz_title'],
                    "type": q['quiz_type'],
                    "score": q['score'],
                    "passed": q['passed'],
                    "questions_attempted": q['questions_attempted'],
                    "questions_correct": q['questions_correct'],
                    "time_taken_seconds": q['time_taken_seconds'],
                    "attempt_number": q['attempt_number'],
                    "completed_at": str(q['completed_at']) if q['completed_at'] else None
                }
                for q in quizzes
            ],
            "achievements": [
                {
                    "name": a['achievement_name'],
                    "category": a['category'],
                    "badge_color": a['badge_color'],
                    "points_value": a['points_value'],
                    "rarity": a['rarity'],
                    "earned_at": str(a['earned_at']) if a['earned_at'] else None,
                    "points_awarded": a['points_awarded']
                }
                for a in achievements
            ],
            "career_interests": [
                {
                    "pathway": c['pathway_name'],
                    "sector": c['industry_sector'],
                    "salary_range": c['entry_salary_range'],
                    "growth_potential": c['growth_potential'],
                    "interest_level": c['interest_level'],
                    "confidence_score": float(c['confidence_score']) if c['confidence_score'] else 0,
                    "is_primary": c['is_primary_interest']
                }
                for c in careers
            ],
            "session_history": [
                {
                    "session_id": s['session_id'],
                    "device_type": s['device_type'],
                    "device_os": s['device_os'],
                    "browser": s['browser'],
                    "login_time": str(s['login_time']) if s['login_time'] else None,
                    "logout_time": str(s['logout_time']) if s['logout_time'] else None,
                    "duration_minutes": s['duration_minutes'],
                    "pages_viewed": s['pages_viewed'],
                    "lessons_accessed": s['lessons_accessed'],
                    "quizzes_attempted": s['quizzes_attempted']
                }
                for s in sessions
            ],
            "points_history": [
                {
                    "source_type": p['source_type'],
                    "amount": p['points_amount'],
                    "transaction_type": p['transaction_type'],
                    "description": p['description'],
                    "balance_after": p['balance_after'],
                    "created_at": str(p['created_at']) if p['created_at'] else None
                }
                for p in points_history
            ],
            "notifications": [
                {
                    "title": n['title'],
                    "message": n['message'],
                    "type": n['notification_type'],
                    "category": n['category'],
                    "is_read": n['is_read'],
                    "created_at": str(n['created_at']) if n['created_at'] else None
                }
                for n in notifications
            ],
            "screening": {
                "score": screening_score,
                "status": self._determine_screening_status(screening_data, screening_score),
                "stages": self._get_screening_stages(student, progress, quizzes, skills)
            },
            "summary": {
                "total_skills": len(skills),
                "skills_certified": len([s for s in skills if s['certified']]),
                "modules_completed": len(set([p['module_name'] for p in progress if p['status'] == 'completed'])),
                "lessons_completed": len([p for p in progress if p['status'] == 'completed']),
                "total_quiz_attempts": len(quizzes),
                "quiz_pass_rate": (len([q for q in quizzes if q['passed']]) / len(quizzes) * 100) if quizzes else 0,
                "total_achievements": len(achievements),
                "total_sessions": len(sessions),
                "career_interests_count": len(careers)
            },
            "generated_at": datetime.utcnow().isoformat()
        }
    
    def get_screening_assessment(self, student_id: int) -> Dict:
        """Get detailed screening assessment for a student"""
        
        query = """
        WITH student_data AS (
            SELECT 
                s.student_id,
                s.display_name,
                s.age,
                s.grade,
                s.enrollment_date,
                s.onboarding_completed,
                s.total_points,
                s.login_streak,
                s.last_login,
                s.device_access,
                sch.school_name,
                sch.state,
                sch.district,
                DATEDIFF(CURRENT_DATE(), s.enrollment_date) as days_in_process
            FROM postgres_apac.base_data.students s
            LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
            WHERE s.student_id = :student_id
        ),
        progress_data AS (
            SELECT 
                student_id,
                COUNT(DISTINCT CASE WHEN status = 'completed' THEN lesson_id END) as lessons_completed,
                COUNT(DISTINCT CASE WHEN status = 'completed' THEN module_id END) as modules_completed,
                AVG(completion_percentage) as avg_completion
            FROM postgres_apac.base_data.student_progress
            WHERE student_id = :student_id
            GROUP BY student_id
        ),
        quiz_data AS (
            SELECT 
                student_id,
                COUNT(*) as total_attempts,
                AVG(score) as avg_score,
                AVG(CASE WHEN passed THEN 100 ELSE 0 END) as pass_rate
            FROM postgres_apac.base_data.quiz_attempts
            WHERE student_id = :student_id
            GROUP BY student_id
        ),
        skill_data AS (
            SELECT 
                student_id,
                COUNT(*) as total_skills,
                AVG(proficiency_level) as avg_proficiency,
                COUNT(CASE WHEN certified THEN 1 END) as certified_skills
            FROM postgres_apac.base_data.student_skills
            WHERE student_id = :student_id
            GROUP BY student_id
        ),
        session_data AS (
            SELECT 
                student_id,
                COUNT(*) as total_sessions,
                AVG(duration_minutes) as avg_duration,
                MAX(login_time) as last_session
            FROM postgres_apac.base_data.user_sessions
            WHERE student_id = :student_id
            GROUP BY student_id
        )
        SELECT 
            sd.*,
            COALESCE(pd.lessons_completed, 0) as lessons_completed,
            COALESCE(pd.modules_completed, 0) as modules_completed,
            COALESCE(pd.avg_completion, 0) as avg_completion,
            COALESCE(qd.total_attempts, 0) as quiz_attempts,
            COALESCE(qd.avg_score, 0) as avg_quiz_score,
            COALESCE(qd.pass_rate, 0) as quiz_pass_rate,
            COALESCE(skd.total_skills, 0) as total_skills,
            COALESCE(skd.avg_proficiency, 0) as avg_proficiency,
            COALESCE(skd.certified_skills, 0) as certified_skills,
            COALESCE(sed.total_sessions, 0) as total_sessions,
            COALESCE(sed.avg_duration, 0) as avg_session_duration
        FROM student_data sd
        LEFT JOIN progress_data pd ON sd.student_id = pd.student_id
        LEFT JOIN quiz_data qd ON sd.student_id = qd.student_id
        LEFT JOIN skill_data skd ON sd.student_id = skd.student_id
        LEFT JOIN session_data sed ON sd.student_id = sed.student_id
        """
        
        results = db_conn.execute_query(query, {"student_id": student_id})
        
        if not results:
            raise ValueError(f"Student {student_id} not found")
        
        data = results[0]
        
        # Calculate individual scores
        scores = {
            "onboarding": 20 if data['onboarding_completed'] else 0,
            "engagement": min(20, (data['login_streak'] or 0) * 2),
            "learning_progress": min(20, (data['lessons_completed'] or 0) * 2),
            "assessment": min(20, (float(data['avg_quiz_score'] or 0) / 5)),
            "skills": min(20, (data['total_skills'] or 0) * 4)
        }
        
        total_score = sum(scores.values())
        
        # Determine status
        if total_score >= 80:
            status = "approved"
            status_reason = "Excellent progress - ready for advanced programs"
        elif total_score >= 60:
            status = "approved"
            status_reason = "Good progress - eligible for standard programs"
        elif total_score >= 40:
            status = "pending"
            status_reason = "Needs additional support and verification"
        else:
            status = "pending"
            status_reason = "Requires intervention and engagement boost"
        
        # Generate stages
        stages = {
            "details_received": {
                "completed": True,
                "date": str(data['enrollment_date']) if data['enrollment_date'] else None,
                "days_ago": data['days_in_process']
            },
            "onboarding_completed": {
                "completed": data['onboarding_completed'],
                "date": None,
                "days_ago": None
            },
            "initial_assessment": {
                "completed": (data['quiz_attempts'] or 0) > 0,
                "date": None,
                "days_ago": None
            },
            "skill_verification": {
                "completed": (data['total_skills'] or 0) >= 3,
                "date": None,
                "days_ago": None
            },
            "eligibility_check": {
                "completed": total_score >= 40,
                "date": None,
                "days_ago": None
            },
            "final_approval": {
                "completed": total_score >= 60,
                "date": None,
                "days_ago": None
            }
        }
        
        current_stage = sum(1 for s in stages.values() if s['completed'])
        
        # Generate recommendations
        recommendations = []
        if not data['onboarding_completed']:
            recommendations.append("Complete onboarding process")
        if (data['login_streak'] or 0) < 5:
            recommendations.append("Improve login consistency")
        if (data['lessons_completed'] or 0) < 5:
            recommendations.append("Complete more learning modules")
        if (float(data['avg_quiz_score'] or 0)) < 60:
            recommendations.append("Improve quiz performance")
        if (data['total_skills'] or 0) < 3:
            recommendations.append("Acquire more skills")
        
        if not recommendations:
            recommendations.append("Continue current progress")
        
        return {
            "student_id": student_id,
            "student_name": data['display_name'],
            "location": f"{data['district']}, {data['state']}",
            "school": data['school_name'],
            "screening_score": total_score,
            "status": status,
            "status_reason": status_reason,
            "days_in_process": data['days_in_process'],
            "current_stage": current_stage,
            "total_stages": len(stages),
            "scores": scores,
            "stages": stages,
            "metrics": {
                "onboarding_completed": data['onboarding_completed'],
                "login_streak": data['login_streak'],
                "lessons_completed": data['lessons_completed'],
                "modules_completed": data['modules_completed'],
                "quiz_attempts": data['quiz_attempts'],
                "avg_quiz_score": float(data['avg_quiz_score'] or 0),
                "quiz_pass_rate": float(data['quiz_pass_rate'] or 0),
                "total_skills": data['total_skills'],
                "certified_skills": data['certified_skills'],
                "total_sessions": data['total_sessions'],
                "avg_session_duration": float(data['avg_session_duration'] or 0)
            },
            "recommendations": recommendations,
            "generated_at": datetime.utcnow().isoformat()
        }
    
    def get_batch_screening(
        self,
        page: int = 1,
        page_size: int = 20,
        status: str = None,
        category: str = None,
        min_score: int = None,
        max_days_in_process: int = None
    ) -> Dict:
        """Get batch screening data for multiple students"""
        
        query = """
        WITH screening_data AS (
            SELECT 
                s.student_id,
                s.student_code,
                s.display_name,
                s.age,
                s.grade,
                s.enrollment_date,
                s.onboarding_completed,
                s.total_points,
                s.login_streak,
                s.last_login,
                s.device_access,
                sch.school_name,
                sch.state,
                sch.district,
                DATEDIFF(CURRENT_DATE(), s.enrollment_date) as days_in_process,
                
                COALESCE(prog.lessons_completed, 0) as lessons_completed,
                COALESCE(quiz.avg_score, 0) as avg_quiz_score,
                COALESCE(skill.total_skills, 0) as total_skills,
                
                -- Calculate screening score
                (
                    CASE WHEN s.onboarding_completed THEN 20 ELSE 0 END +
                    LEAST(20, COALESCE(s.login_streak, 0) * 2) +
                    LEAST(20, COALESCE(prog.lessons_completed, 0) * 2) +
                    LEAST(20, COALESCE(quiz.avg_score, 0) / 5) +
                    LEAST(20, COALESCE(skill.total_skills, 0) * 4)
                ) as screening_score
                
            FROM postgres_apac.base_data.students s
            LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
            LEFT JOIN (
                SELECT student_id, COUNT(DISTINCT CASE WHEN status = 'completed' THEN lesson_id END) as lessons_completed
                FROM postgres_apac.base_data.student_progress
                GROUP BY student_id
            ) prog ON s.student_id = prog.student_id
            LEFT JOIN (
                SELECT student_id, AVG(score) as avg_score
                FROM postgres_apac.base_data.quiz_attempts
                GROUP BY student_id
            ) quiz ON s.student_id = quiz.student_id
            LEFT JOIN (
                SELECT student_id, COUNT(*) as total_skills
                FROM postgres_apac.base_data.student_skills
                WHERE proficiency_level >= 1
                GROUP BY student_id
            ) skill ON s.student_id = skill.student_id
            WHERE s.is_active = true
        )
        SELECT 
            *,
            CASE 
                WHEN screening_score >= 80 THEN 'approved'
                WHEN screening_score >= 60 THEN 'approved'
                WHEN screening_score >= 40 THEN 'pending'
                ELSE 'pending'
            END as screening_status
        FROM screening_data
        WHERE 1=1
        {status_filter}
        {score_filter}
        {days_filter}
        ORDER BY screening_score DESC
        LIMIT {page_size} OFFSET {offset}
        """
        
        # Build filters
        status_filter = ""
        if status and status != "all":
            if status == "approved":
                status_filter = "AND screening_score >= 60"
            elif status == "pending":
                status_filter = "AND screening_score < 60 AND screening_score >= 20"
            elif status == "rejected":
                status_filter = "AND screening_score < 20"
        
        score_filter = f"AND screening_score >= {min_score}" if min_score else ""
        days_filter = f"AND days_in_process <= {max_days_in_process}" if max_days_in_process else ""
        
        offset = (page - 1) * page_size
        
        final_query = query.format(
            status_filter=status_filter,
            score_filter=score_filter,
            days_filter=days_filter,
            page_size=page_size,
            offset=offset
        )
        
        results = db_conn.execute_query(final_query)
        
        # Count query
        count_query = """
        SELECT COUNT(*) as total
        FROM postgres_apac.base_data.students
        WHERE is_active = true
        """
        count_result = db_conn.execute_query(count_query)
        total_count = count_result[0]['total'] if count_result else 0
        
        candidates = []
        for row in results:
            candidates.append({
                "student_id": row['student_id'],
                "student_code": row['student_code'],
                "name": row['display_name'],
                "age": row['age'],
                "grade": row['grade'],
                "school": row['school_name'],
                "location": f"{row['district']}, {row['state']}",
                "enrollment_date": str(row['enrollment_date']) if row['enrollment_date'] else None,
                "days_in_process": row['days_in_process'],
                "screening_score": float(row['screening_score']),
                "status": row['screening_status'],
                "metrics": {
                    "onboarding_completed": row['onboarding_completed'],
                    "login_streak": row['login_streak'],
                    "lessons_completed": row['lessons_completed'],
                    "avg_quiz_score": float(row['avg_quiz_score']),
                    "total_skills": row['total_skills'],
                    "total_points": row['total_points']
                }
            })
        
        # Calculate summary
        approved_count = len([c for c in candidates if c['status'] == 'approved'])
        pending_count = len([c for c in candidates if c['status'] == 'pending'])
        
        return {
            "candidates": candidates,
            "pagination": {
                "page": page,
                "page_size": page_size,
                "total_count": total_count,
                "total_pages": (total_count + page_size - 1) // page_size
            },
            "summary": {
                "total_screened": len(candidates),
                "approved": approved_count,
                "pending": pending_count,
                "avg_score": sum([c['screening_score'] for c in candidates]) / len(candidates) if candidates else 0,
                "avg_days_in_process": sum([c['days_in_process'] for c in candidates]) / len(candidates) if candidates else 0
            },
            "generated_at": datetime.utcnow().isoformat()
        }
    
    def list_schools(self, state: str = None, district: str = None, is_active: bool = True) -> Dict:
        """List all schools"""
        
        conditions = []
        if is_active is not None:
            conditions.append(f"is_active = {str(is_active).lower()}")
        if state:
            conditions.append(f"state = '{state}'")
        if district:
            conditions.append(f"district = '{district}'")
        
        where_clause = " AND ".join(conditions) if conditions else "1=1"
        
        query = f"""
        SELECT 
            school_id,
            school_name,
            school_type,
            state,
            district,
            pincode,
            primary_language,
            student_capacity,
            has_computer_lab,
            internet_connectivity,
            is_active,
            established_year,
            (SELECT COUNT(*) FROM postgres_apac.base_data.students WHERE school_id = s.school_id) as student_count
        FROM postgres_apac.base_data.schools s
        WHERE {where_clause}
        ORDER BY school_name
        """
        
        results = db_conn.execute_query(query)
        
        schools = [
            {
                "school_id": r['school_id'],
                "name": r['school_name'],
                "type": r['school_type'],
                "state": r['state'],
                "district": r['district'],
                "pincode": r['pincode'],
                "primary_language": r['primary_language'],
                "student_capacity": r['student_capacity'],
                "student_count": r['student_count'],
                "has_computer_lab": r['has_computer_lab'],
                "internet_connectivity": r['internet_connectivity'],
                "is_active": r['is_active'],
                "established_year": r['established_year']
            }
            for r in results
        ]
        
        # Get unique states and districts for filters
        states = list(set([s['state'] for s in schools if s['state']]))
        districts = list(set([s['district'] for s in schools if s['district']]))
        
        return {
            "schools": schools,
            "total_count": len(schools),
            "filters": {
                "states": sorted(states),
                "districts": sorted(districts)
            },
            "generated_at": datetime.utcnow().isoformat()
        }
    
    def get_statistics(self) -> Dict:
        """Get overall student statistics"""
        
        query = """
        SELECT 
            COUNT(*) as total_students,
            COUNT(CASE WHEN is_active THEN 1 END) as active_students,
            COUNT(CASE WHEN onboarding_completed THEN 1 END) as onboarded_students,
            AVG(age) as avg_age,
            AVG(total_points) as avg_points,
            AVG(login_streak) as avg_login_streak,
            COUNT(DISTINCT school_id) as total_schools,
            COUNT(DISTINCT grade) as grade_levels
        FROM postgres_apac.base_data.students
        """
        
        results = db_conn.execute_query(query)
        data = results[0] if results else {}
        
        # Get grade distribution
        grade_query = """
        SELECT grade, COUNT(*) as count
        FROM postgres_apac.base_data.students
        WHERE grade IS NOT NULL
        GROUP BY grade
        ORDER BY grade
        """
        grade_results = db_conn.execute_query(grade_query)
        
        # Get state distribution
        state_query = """
        SELECT sch.state, COUNT(*) as count
        FROM postgres_apac.base_data.students s
        JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
        WHERE sch.state IS NOT NULL
        GROUP BY sch.state
        ORDER BY count DESC
        """
        state_results = db_conn.execute_query(state_query)
        
        # Get screening status distribution
        screening_query = """
        WITH screening_calc AS (
            SELECT 
                s.student_id,
                (
                    CASE WHEN s.onboarding_completed THEN 20 ELSE 0 END +
                    LEAST(20, COALESCE(s.login_streak, 0) * 2) +
                    LEAST(20, COALESCE(prog.lessons_completed, 0) * 2) +
                    LEAST(20, COALESCE(quiz.avg_score, 0) / 5) +
                    LEAST(20, COALESCE(skill.total_skills, 0) * 4)
                ) as score
            FROM postgres_apac.base_data.students s
            LEFT JOIN (
                SELECT student_id, COUNT(DISTINCT CASE WHEN status = 'completed' THEN lesson_id END) as lessons_completed
                FROM postgres_apac.base_data.student_progress
                GROUP BY student_id
            ) prog ON s.student_id = prog.student_id
            LEFT JOIN (
                SELECT student_id, AVG(score) as avg_score
                FROM postgres_apac.base_data.quiz_attempts
                GROUP BY student_id
            ) quiz ON s.student_id = quiz.student_id
            LEFT JOIN (
                SELECT student_id, COUNT(*) as total_skills
                FROM postgres_apac.base_data.student_skills
                WHERE proficiency_level >= 1
                GROUP BY student_id
            ) skill ON s.student_id = skill.student_id
            WHERE s.is_active = true
        )
        SELECT 
            COUNT(CASE WHEN score >= 80 THEN 1 END) as high_priority,
            COUNT(CASE WHEN score >= 60 AND score < 80 THEN 1 END) as standard,
            COUNT(CASE WHEN score >= 40 AND score < 60 THEN 1 END) as needs_support,
            COUNT(CASE WHEN score < 40 THEN 1 END) as at_risk
        FROM screening_calc
        """
        screening_results = db_conn.execute_query(screening_query)
        screening_data = screening_results[0] if screening_results else {}
        
        return {
            "overview": {
                "total_students": data.get('total_students', 0),
                "active_students": data.get('active_students', 0),
                "onboarded_students": data.get('onboarded_students', 0),
                "onboarding_rate": round((data.get('onboarded_students', 0) / data.get('total_students', 1)) * 100, 2),
                "avg_age": round(float(data.get('avg_age', 0)), 1),
                "avg_points": round(float(data.get('avg_points', 0)), 0),
                "avg_login_streak": round(float(data.get('avg_login_streak', 0)), 1),
                "total_schools": data.get('total_schools', 0)
            },
            "grade_distribution": [
                {"grade": r['grade'], "count": r['count']}
                for r in grade_results
            ],
            "state_distribution": [
                {"state": r['state'], "count": r['count']}
                for r in state_results
            ],
            "screening_status": {
                "high_priority": screening_data.get('high_priority', 0),
                "standard": screening_data.get('standard', 0),
                "needs_support": screening_data.get('needs_support', 0),
                "at_risk": screening_data.get('at_risk', 0)
            },
            "generated_at": datetime.utcnow().isoformat()
        }
    
    def update_screening_status(self, student_id: int, status: str, notes: str = None) -> Dict:
        """Update student screening status (placeholder - would need actual update logic)"""
        
        # Verify student exists
        query = """
        SELECT student_id, display_name
        FROM postgres_apac.base_data.students
        WHERE student_id = :student_id
        """
        results = db_conn.execute_query(query, {"student_id": student_id})
        
        if not results:
            raise ValueError(f"Student {student_id} not found")
        
        # In a real implementation, this would update a screening_status table
        # For now, return confirmation
        return {
            "student_id": student_id,
            "student_name": results[0]['display_name'],
            "new_status": status,
            "notes": notes,
            "updated_at": datetime.utcnow().isoformat(),
            "message": f"Screening status updated to {status}"
        }
    
    def _calculate_screening_score(self, data: Dict) -> int:
        """Calculate screening score from student data"""
        score = 0
        
        # Onboarding (20 points)
        if data.get('onboarding_completed'):
            score += 20
        
        # Engagement - login streak (20 points)
        login_streak = data.get('login_streak', 0) or 0
        score += min(20, login_streak * 2)
        
        # Learning progress (20 points)
        lessons = data.get('lessons_completed', 0) or 0
        score += min(20, lessons * 2)
        
        # Assessment performance (20 points)
        quiz_score = float(data.get('avg_quiz_score', 0) or 0)
        score += min(20, quiz_score / 5)
        
        # Skills acquired (20 points)
        skills = data.get('skills_acquired', data.get('total_skills', 0)) or 0
        score += min(20, skills * 4)
        
        return min(100, int(score))
    
    def _determine_screening_status(self, data: Dict, score: int) -> str:
        """Determine screening status based on score and data"""
        if score >= 80:
            return "approved"
        elif score >= 60:
            return "approved"
        elif score >= 40:
            return "pending"
        else:
            return "pending"
    
    def _get_screening_stages(self, student: Dict, progress: List, quizzes: List, skills: List) -> Dict:
        """Generate screening stages for a student"""
        return {
            "details_received": {
                "completed": True,
                "label": "Details Received"
            },
            "onboarding": {
                "completed": student.get('onboarding_completed', False),
                "label": "Onboarding Completed"
            },
            "initial_assessment": {
                "completed": len(quizzes) > 0,
                "label": "Initial Assessment"
            },
            "skill_verification": {
                "completed": len([s for s in skills if s.get('proficiency_level', 0) >= 2]) >= 3,
                "label": "Skill Verification"
            },
            "eligibility_check": {
                "completed": len([p for p in progress if p.get('status') == 'completed']) >= 5,
                "label": "Eligibility Check"
            },
            "final_approval": {
                "completed": False,
                "label": "Final Approval"
            }
        }


# Initialize student manager
student_manager = StudentManager()
# Initialize recommendation engine components
dropout_predictor = DropoutPredictor()
cohort_recommender = CohortRecommender()
content_personalizer = ContentPersonalizer()
career_matcher = CareerMatcher()
resume_builder = ResumeBuilder()
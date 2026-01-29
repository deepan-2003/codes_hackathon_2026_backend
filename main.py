"""
Magic Bus Recommendation Engine API - Databricks Version
Complete FastAPI application with all endpoints
"""

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from typing import Optional
import logging
from datetime import datetime
import os
from dotenv import load_dotenv

# Import recommendation engine
from recommendation_engine import (
    dropout_predictor,
    cohort_recommender,
    content_personalizer,
    career_matcher,
    resume_builder,
    db_conn,
    student_manager
)

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(
    title="Magic Bus Recommendation Engine",
    description="AI-Powered recommendation system for student onboarding, dropout prevention, and career matching",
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

@app.on_event("startup")
async def startup_event():
    logger.info("🚀 Starting Magic Bus Recommendation Engine...")
    logger.info("✅ Databricks connection configured")

@app.on_event("shutdown")
async def shutdown_event():
    logger.info("👋 Shutting down...")

# ============================================================================
# HEALTH & INFO ENDPOINTS
# ============================================================================

@app.get("/")
async def root():
    """Root endpoint with API information"""
    return {
        "service": "Magic Bus Recommendation Engine",
        "version": "1.0.0",
        "status": "operational",
        "database": "Databricks SQL",
        "endpoints": {
            "dropout_prediction": "/api/dropout-risk/{student_id}",
            "cohort_recommendation": "/api/cohort-recommend/{student_id}",
            "content_personalization": "/api/content-recommend/{student_id}",
            "career_matching": "/api/career-match/{student_id}",
            "resume_generation": "/api/resume/{student_id}",
            "batch_screening": "/api/batch/screening",
            "complete_profile": "/api/student/{student_id}/complete-profile"
        },
        "timestamp": datetime.utcnow().isoformat()
    }

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    try:
        # Test Databricks connection
        test_query = "SELECT 1 as test"
        result = db_conn.execute_query(test_query)
        
        return {
            "status": "healthy",
            "database": "connected",
            "connection_type": "Databricks SQL",
            "timestamp": datetime.utcnow().isoformat()
        }
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return JSONResponse(
            status_code=503,
            content={
                "status": "unhealthy",
                "error": str(e),
                "timestamp": datetime.utcnow().isoformat()
            }
        )

# ============================================================================
# DROPOUT PREDICTION ENDPOINTS
# ============================================================================

@app.get("/api/dropout-risk/{student_id}")
async def predict_dropout_risk(student_id: int):
    """
    Predict dropout risk for a specific student
    
    Returns risk score, level, factors, and recommendations
    """
    print("*"*70,student_id,"*"*70)
    try:
        result = dropout_predictor.predict_dropout_risk(student_id)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error predicting dropout risk for student {student_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/dropout-risk/batch")
async def batch_dropout_prediction(
    limit: int = Query(100, ge=1, le=1000),
    risk_level: Optional[str] = Query(None, regex="^(Critical|High|Medium|Low)$")
):
    """Batch dropout risk prediction for multiple students"""
    try:
        query = f"""
        SELECT student_id 
        FROM postgres_apac.base_data.students 
        WHERE is_active = true 
        ORDER BY last_login ASC 
        LIMIT {limit}
        """
        
        results = db_conn.execute_query(query)
        student_ids = [row['student_id'] for row in results]
        
        predictions = []
        for student_id in student_ids:
            try:
                pred = dropout_predictor.predict_dropout_risk(student_id)
                if risk_level is None or pred['risk_level'] == f"{risk_level} Risk":
                    predictions.append(pred)
            except Exception as e:
                logger.warning(f"Failed to predict for student {student_id}: {e}")
                continue
        
        return {
            "total_analyzed": len(student_ids),
            "predictions": predictions,
            "summary": {
                "critical_risk": len([p for p in predictions if p['risk_level'] == 'Critical Risk']),
                "high_risk": len([p for p in predictions if p['risk_level'] == 'High Risk']),
                "medium_risk": len([p for p in predictions if p['risk_level'] == 'Medium Risk']),
                "low_risk": len([p for p in predictions if p['risk_level'] == 'Low Risk'])
            },
            "generated_at": datetime.utcnow().isoformat()
        }
    except Exception as e:
        logger.error(f"Error in batch prediction: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# COHORT RECOMMENDATION ENDPOINTS
# ============================================================================

@app.get("/api/cohort-recommend/{student_id}")
async def recommend_cohort(student_id: int):
    """Recommend optimal cohorts for a student"""
    try:
        result = cohort_recommender.find_optimal_cohort(student_id)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error recommending cohort for student {student_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/cohorts/available")
async def get_available_cohorts(
    language: Optional[str] = None,
    state: Optional[str] = None,
    engagement_level: Optional[str] = None
):
    """Get list of all available cohorts"""
    try:
        filters = []
        if language:
            filters.append(f"s.preferred_language = '{language}'")
        if state:
            filters.append(f"sch.state = '{state}'")
        
        where_clause = " AND " + " AND ".join(filters) if filters else ""
        
        query = f"""
        WITH cohort_groups AS (
            SELECT 
                sch.state,
                sch.district,
                s.preferred_language,
                CASE 
                    WHEN s.login_streak > 7 THEN 'High'
                    WHEN s.login_streak > 3 THEN 'Medium'
                    ELSE 'Low'
                END as engagement_level,
                COUNT(*) as student_count,
                ROUND(AVG(COALESCE(ss.proficiency_level, 1)), 2) as avg_skill_level,
                MIN(s.age) as min_age,
                MAX(s.age) as max_age
            FROM postgres_apac.base_data.students s
            LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
            LEFT JOIN (
                SELECT student_id, AVG(proficiency_level) as proficiency_level
                FROM postgres_apac.base_data.student_skills
                GROUP BY student_id
            ) ss ON s.student_id = ss.student_id
            WHERE s.is_active = true {where_clause}
            GROUP BY sch.state, sch.district, s.preferred_language, engagement_level
        )
        SELECT 
            *,
            CONCAT('COHORT_', state, '_', preferred_language, '_', engagement_level) as cohort_id
        FROM cohort_groups
        WHERE student_count >= 5
        {'AND engagement_level = ' + f"'{engagement_level}'" if engagement_level else ''}
        ORDER BY student_count DESC
        """
        
        cohorts = db_conn.execute_query(query)
        
        cohort_list = []
        for row in cohorts:
            cohort_list.append({
                "cohort_id": row['cohort_id'].replace(" ", "_"),
                "state": row['state'],
                "district": row['district'],
                "language": row['preferred_language'],
                "engagement_level": row['engagement_level'],
                "student_count": row['student_count'],
                "avg_skill_level": float(row['avg_skill_level']),
                "age_range": f"{row['min_age']}-{row['max_age']}"
            })
        
        return {
            "cohorts": cohort_list,
            "total_cohorts": len(cohort_list),
            "generated_at": datetime.utcnow().isoformat()
        }
    except Exception as e:
        logger.error(f"Error fetching cohorts: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# CONTENT PERSONALIZATION ENDPOINTS
# ============================================================================

@app.get("/api/content-recommend/{student_id}")
async def recommend_content(
    student_id: int,
    limit: int = Query(10, ge=1, le=50)
):
    """Recommend personalized learning content"""
    try:
        result = content_personalizer.recommend_content(student_id, limit)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error recommending content for student {student_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# CAREER MATCHING ENDPOINTS
# ============================================================================

@app.get("/api/career-match/{student_id}")
async def match_careers(
    student_id: int,
    top_n: int = Query(5, ge=1, le=20)
):
    """Match student with suitable career pathways"""
    try:
        result = career_matcher.match_careers(student_id, top_n)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error matching careers for student {student_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# RESUME GENERATION ENDPOINTS
# ============================================================================

@app.get("/api/resume/{student_id}")
async def generate_resume(
    student_id: int,
    format: str = Query("json", regex="^(json|text)$")
):
    """Generate professional resume for student"""
    try:
        result = resume_builder.generate_resume(student_id)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error generating resume for student {student_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# BATCH PROCESSING ENDPOINTS
# ============================================================================

@app.post("/api/batch/screening")
async def batch_eligibility_screening(
    age_min: int = Query(18, ge=14, le=30),
    age_max: int = Query(25, ge=14, le=30),
    min_engagement_score: int = Query(40, ge=0, le=100)
):
    """Automated batch screening for program eligibility"""
    try:
        query = f"""
        WITH eligibility_calc AS (
            SELECT 
                s.student_id,
                s.student_code,
                s.display_name,
                s.age,
                s.enrollment_date,
                s.onboarding_completed,
                CASE WHEN s.age BETWEEN {age_min} AND {age_max} THEN 20 ELSE 0 END as age_score,
                CASE WHEN s.onboarding_completed THEN 20 ELSE 0 END as onboarding_score,
                CASE 
                    WHEN AVG(qa.score) >= 70 THEN 20
                    WHEN AVG(qa.score) >= 50 THEN 10
                    ELSE 0 
                END as assessment_score,
                CASE 
                    WHEN COUNT(DISTINCT us.session_id) >= 5 THEN 20
                    WHEN COUNT(DISTINCT us.session_id) >= 2 THEN 10
                    ELSE 0 
                END as engagement_score,
                CASE WHEN s.device_access IN ('Smartphone', 'Computer') THEN 20 ELSE 10 END as device_score
            FROM postgres_apac.base_data.students s
            LEFT JOIN postgres_apac.base_data.quiz_attempts qa ON s.student_id = qa.student_id
            LEFT JOIN postgres_apac.base_data.user_sessions us ON s.student_id = us.student_id
            WHERE s.enrollment_date >= DATE_SUB(CURRENT_DATE(), 90)
            AND s.is_active = true
            GROUP BY s.student_id, s.student_code, s.display_name, s.age, 
                     s.enrollment_date, s.onboarding_completed, s.device_access
        )
        SELECT 
            *,
            (age_score + onboarding_score + assessment_score + engagement_score + device_score) as total_score,
            CASE 
                WHEN (age_score + onboarding_score + assessment_score + engagement_score + device_score) >= 80 THEN 'Eligible - High Priority'
                WHEN (age_score + onboarding_score + assessment_score + engagement_score + device_score) >= 60 THEN 'Eligible - Standard'
                WHEN (age_score + onboarding_score + assessment_score + engagement_score + device_score) >= 40 THEN 'Needs Support'
                ELSE 'Not Eligible'
            END as status,
            DATEDIFF(CURRENT_DATE(), enrollment_date) as days_in_system
        FROM eligibility_calc
        WHERE (age_score + onboarding_score + assessment_score + engagement_score + device_score) >= {min_engagement_score}
        ORDER BY total_score DESC
        """
        
        results = db_conn.execute_query(query)
        
        candidates = []
        for row in results:
            candidates.append({
                "student_id": row['student_id'],
                "student_code": row['student_code'],
                "name": row['display_name'],
                "age": row['age'],
                "eligibility_score": row['total_score'],
                "status": row['status'],
                "days_in_system": row['days_in_system'],
                "scores": {
                    "age": row['age_score'],
                    "onboarding": row['onboarding_score'],
                    "assessment": row['assessment_score'],
                    "engagement": row['engagement_score'],
                    "device": row['device_score']
                }
            })
        
        return {
            "total_screened": len(candidates),
            "eligible_candidates": candidates,
            "summary": {
                "high_priority": len([c for c in candidates if c['status'] == 'Eligible - High Priority']),
                "standard": len([c for c in candidates if c['status'] == 'Eligible - Standard']),
                "needs_support": len([c for c in candidates if c['status'] == 'Needs Support'])
            },
            "screening_criteria": {
                "age_range": f"{age_min}-{age_max}",
                "min_engagement_score": min_engagement_score
            },
            "generated_at": datetime.utcnow().isoformat()
        }
    except Exception as e:
        logger.error(f"Error in batch screening: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# ALL-IN-ONE ENDPOINT
# ============================================================================

@app.get("/api/student/{student_id}/complete-profile")
async def get_complete_student_recommendations(student_id: int):
    """Get complete recommendation profile for a student"""
    print('*'*70,student_id,"*"*70,sep="\n\n")
    try:
        results = {
            "student_id": student_id,
            "generated_at": datetime.utcnow().isoformat()
        }
        
        # Get all recommendations
        try:
            results["dropout_risk"] = dropout_predictor.predict_dropout_risk(student_id)
        except Exception as e:
            results["dropout_risk"] = {"error": str(e)}
        
        try:
            results["cohort_recommendations"] = cohort_recommender.find_optimal_cohort(student_id)
        except Exception as e:
            results["cohort_recommendations"] = {"error": str(e)}
        
        try:
            results["content_recommendations"] = content_personalizer.recommend_content(student_id, 5)
        except Exception as e:
            results["content_recommendations"] = {"error": str(e)}
        
        try:
            results["career_matches"] = career_matcher.match_careers(student_id, 3)
        except Exception as e:
            results["career_matches"] = {"error": str(e)}
        
        return JSONResponse(content=results)
        
    except Exception as e:
        logger.error(f"Error getting complete profile for student {student_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Add these new endpoints to main.py

# ============================================================================
# STUDENT LISTING & SCREENING ENDPOINTS
# ============================================================================

@app.get("/api/students")
async def list_students(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: Optional[str] = Query(None, regex="^(active|inactive|all)$"),
    school_id: Optional[int] = None,
    grade: Optional[int] = None,
    search: Optional[str] = None,
    sort_by: Optional[str] = Query("student_id", regex="^(student_id|name|age|grade|total_points|last_login|enrollment_date)$"),
    sort_order: Optional[str] = Query("asc", regex="^(asc|desc)$")
):
    """
    List all students with pagination, filtering, and sorting
    """
    try:
        result = student_manager.list_students(
            page=page,
            page_size=page_size,
            status=status,
            school_id=school_id,
            grade=grade,
            search=search,
            sort_by=sort_by,
            sort_order=sort_order
        )
        return JSONResponse(content=result)
    except Exception as e:
        logger.error(f"Error listing students: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/students/{student_id}/details")
async def get_student_details(student_id: int):
    """
    Get comprehensive student details including all related data
    """
    try:
        result = student_manager.get_student_details(student_id)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error getting student details for {student_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/students/{student_id}/screening")
async def get_student_screening(student_id: int):
    """
    Get student screening assessment for onboarding
    """
    try:
        result = student_manager.get_screening_assessment(student_id)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error getting screening for student {student_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/students/screening/batch")
async def batch_student_screening(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: Optional[str] = Query(None, regex="^(pending|approved|rejected|all)$"),
    category: Optional[str] = None,
    min_score: Optional[int] = Query(None, ge=0, le=100),
    max_days_in_process: Optional[int] = None
):
    """
    Get batch screening data for all students
    """
    try:
        result = student_manager.get_batch_screening(
            page=page,
            page_size=page_size,
            status=status,
            category=category,
            min_score=min_score,
            max_days_in_process=max_days_in_process
        )
        return JSONResponse(content=result)
    except Exception as e:
        logger.error(f"Error in batch screening: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/schools")
async def list_schools(
    state: Optional[str] = None,
    district: Optional[str] = None,
    is_active: Optional[bool] = True
):
    """
    List all schools with optional filtering
    """
    try:
        result = student_manager.list_schools(state=state, district=district, is_active=is_active)
        return JSONResponse(content=result)
    except Exception as e:
        logger.error(f"Error listing schools: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/students/statistics")
async def get_student_statistics():
    """
    Get overall student statistics for dashboard
    """
    try:
        result = student_manager.get_statistics()
        return JSONResponse(content=result)
    except Exception as e:
        logger.error(f"Error getting statistics: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/students/{student_id}/screening/status")
async def update_screening_status(
    student_id: int,
    status: str = Query(..., regex="^(pending|approved|rejected)$"),
    notes: Optional[str] = None
):
    """
    Update student screening status
    """
    try:
        result = student_manager.update_screening_status(student_id, status, notes)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error updating screening status for {student_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))
if __name__ == "__main__":
    import uvicorn
    
    port = int(os.getenv("PORT", 8000))
    
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=port,
        reload=True,
        log_level="info"
    )
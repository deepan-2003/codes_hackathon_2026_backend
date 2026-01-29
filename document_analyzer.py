# main.py
from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from azure.ai.formrecognizer import DocumentAnalysisClient
from azure.core.credentials import AzureKeyCredential
from databricks import sql
import json
import logging
from datetime import datetime, timedelta
from typing import Optional
import os
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(title="Magic Bus Onboarding System")

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Azure Document Intelligence
AZURE_ENDPOINT = os.getenv("AZURE_ENDPOINT", "https://hack4hope-docintelligence.cognitiveservices.azure.com/")
AZURE_API_KEY = os.getenv("AZURE_API_KEY", "4zrAP3cwBTykNKm0Nq9ftx7Jhad4O7FLNjoCYhhXDZ4IGBZO1MRBJQQJ99CAACqBBLyXJ3w3AAALACOGjbKr")

# Databricks Connection
DATABRICKS_SERVER = os.getenv("DATABRICKS_SERVER", "adb-7405616962374519.19.azuredatabricks.net")
DATABRICKS_HTTP_PATH = os.getenv("DATABRICKS_HTTP_PATH", "/sql/1.0/warehouses/8f5a9850fb0fd35e")
DATABRICKS_TOKEN = os.getenv("DATABRICKS_TOKEN", "dapi96cc7ed1750c9963b01afc1889406abb-2")

def get_azure_client():
    """Initialize Azure Document Analysis Client"""
    return DocumentAnalysisClient(
        endpoint=AZURE_ENDPOINT,
        credential=AzureKeyCredential(AZURE_API_KEY)
    )

def get_databricks_connection():
    """Initialize Databricks connection"""
    return sql.connect(
        server_hostname=DATABRICKS_SERVER,
        http_path=DATABRICKS_HTTP_PATH,
        access_token=DATABRICKS_TOKEN
    )

def extract_student_data_from_document(file_content: bytes) -> dict:
    """
    Extract student information from document using Azure Document Intelligence
    """
    try:
        client = get_azure_client()
        poller = client.begin_analyze_document("prebuilt-read", file_content)
        result = poller.result()
        print(result)
        extracted_text = result.content if result.content else ""
        
        # Parse extracted text to structured data
        student_data = parse_student_information(extracted_text)
        
        return {
            "success": True,
            "raw_text": extracted_text,
            "parsed_data": student_data
        }
    except Exception as e:
        logger.error(f"Document analysis error: {str(e)}")
        return {
            "success": False,
            "error": str(e)
        }

def parse_student_information(text: str) -> dict:
    """
    Parse extracted text to structured student data
    This is a basic parser - enhance based on your document format
    """
    # Simulate parsing - in production, use NLP/regex patterns
    print(text)
    student_data = {
        "display_name": extract_field(text, "name"),
        "email": extract_field(text, "email"),
        "age": extract_age(text),
        "date_of_birth": extract_dob(text),
        "phone": extract_field(text, "phone"),
        "school_name": extract_field(text, "school"),
        "preferred_language": "English",
        "device_access": "mobile",
        "enrollment_date": datetime.now().date().isoformat(),
        "onboarding_completed": False,
        "is_active": True
    }
    return student_data

def extract_field(text: str, field_name: str) -> Optional[str]:
    """Extract specific field from text"""
    lines = text.split('\n')
    for line in lines:
        if field_name.lower() in line.lower():
            parts = line.split(':')
            if len(parts) > 1:
                return parts[1].strip()
    return None

def extract_age(text: str) -> Optional[int]:
    """Extract age from text"""
    import re
    match = re.search(r'age[:\s]+(\d+)', text, re.IGNORECASE)
    if match:
        return int(match.group(1))
    return None

def extract_dob(text: str) -> Optional[str]:
    """Extract date of birth from text"""
    import re
    match = re.search(r'(\d{1,2}[-/]\d{1,2}[-/]\d{2,4})', text)
    if match:
        return match.group(1)
    return None

def insert_student_data(student_data: dict) -> dict:
    """
    Insert student data into postgres_apac.base_data.students table
    NOTE: Commented out for simulation - uncomment to enable
    """
    try:
        # Uncomment below to enable actual database insertion
        """
        connection = get_databricks_connection()
        cursor = connection.cursor()
        
        insert_query = '''
        INSERT INTO postgres_apac.base_data.students (
            display_name, email, age, date_of_birth, phone,
            school_id, preferred_language, device_access,
            enrollment_date, onboarding_completed, is_active,
            created_at, student_code, current_level, total_points
        ) VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
        )
        '''
        
        values = (
            student_data.get('display_name'),
            student_data.get('email'),
            student_data.get('age'),
            student_data.get('date_of_birth'),
            student_data.get('phone'),
            1,  # school_id - default
            student_data.get('preferred_language'),
            student_data.get('device_access'),
            student_data.get('enrollment_date'),
            student_data.get('onboarding_completed'),
            student_data.get('is_active'),
            datetime.now().isoformat(),
            f"STU{datetime.now().timestamp()}",  # student_code
            1,  # current_level
            0   # total_points
        )
        
        cursor.execute(insert_query, values)
        connection.commit()
        cursor.close()
        connection.close()
        """
        
        logger.info(f"Student data prepared for insertion: {student_data}")
        return {
            "success": True,
            "message": "Student data processed successfully",
            "data": student_data
        }
    except Exception as e:
        logger.error(f"Database insertion error: {str(e)}")
        return {
            "success": False,
            "error": str(e)
        }

@app.post("/api/onboarding/upload-document")
async def upload_onboarding_document(file: UploadFile = File(...)):
    """
    Upload and process student onboarding document
    """
    if not file:
        raise HTTPException(status_code=400, detail="No file provided")
    
    allowed_types = ["image/jpeg", "image/png", "application/pdf"]
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail="Invalid file type")
    
    try:
        file_content = await file.read()
        
        # Extract data from document
        extraction_result = extract_student_data_from_document(file_content)
        
        if not extraction_result["success"]:
            raise HTTPException(status_code=500, detail=extraction_result["error"])
        
        # Insert into database
        insertion_result = insert_student_data(extraction_result["parsed_data"])
        
        if not insertion_result["success"]:
            raise HTTPException(status_code=500, detail=insertion_result["error"])
        
        return JSONResponse(
            status_code=200,
            content={
                "success": True,
                "message": "Document processed successfully",
                "extracted_data": extraction_result["parsed_data"],
                "insertion_status": insertion_result
            }
        )
    except Exception as e:
        logger.error(f"Error processing document: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/onboarding/bulk-upload")
async def bulk_upload_documents(files: list[UploadFile] = File(...)):
    """
    Upload multiple onboarding documents
    """
    results = []
    
    for file in files:
        try:
            file_content = await file.read()
            extraction_result = extract_student_data_from_document(file_content)
            
            if extraction_result["success"]:
                insertion_result = insert_student_data(extraction_result["parsed_data"])
                results.append({
                    "filename": file.filename,
                    "success": True,
                    "data": extraction_result["parsed_data"]
                })
            else:
                results.append({
                    "filename": file.filename,
                    "success": False,
                    "error": extraction_result["error"]
                })
        except Exception as e:
            results.append({
                "filename": file.filename,
                "success": False,
                "error": str(e)
            })
    
    return JSONResponse(
        status_code=200,
        content={
            "total_files": len(files),
            "successful": sum(1 for r in results if r["success"]),
            "failed": sum(1 for r in results if not r["success"]),
            "results": results
        }
    )

@app.get("/api/onboarding/kpi-metrics")
async def get_onboarding_kpi_metrics():
    """
    Get onboarding KPI metrics from database
    """
    try:
        # Uncomment below to enable actual database queries
        """
        connection = get_databricks_connection()
        cursor = connection.cursor()
        
        query = '''
        SELECT
          DATE_TRUNC('month', s.created_at)::date as month,
          COUNT(DISTINCT s.student_id) as total_enrolled,
          COUNT(DISTINCT CASE WHEN s.onboarding_completed = true THEN s.student_id END) as onboarding_completed,
          ROUND(
            COUNT(DISTINCT CASE WHEN s.onboarding_completed = true THEN s.student_id END)::numeric /
            COUNT(DISTINCT s.student_id) * 100, 2
          ) as completion_rate,
          ROUND(
            AVG(EXTRACT(DAY FROM (CASE WHEN s.onboarding_completed = true 
                THEN (SELECT MAX(created_at) FROM postgres_apac.base_data.student_progress 
                      WHERE student_id = s.student_id) 
                ELSE NULL END) - s.created_at)), 2
          ) as avg_onboarding_days
        FROM postgres_apac.base_data.students s
        WHERE s.is_active = true
        GROUP BY DATE_TRUNC('month', s.created_at)
        ORDER BY month DESC
        LIMIT 12
        '''
        
        cursor.execute(query)
        results = cursor.fetchall()
        cursor.close()
        connection.close()
        """
        
        # Simulated data for demo
        results = [
            {
                "month": "2024-01-01",
                "total_enrolled": 150,
                "onboarding_completed": 120,
                "completion_rate": 80.0,
                "avg_onboarding_days": 45
            },
            {
                "month": "2024-02-01",
                "total_enrolled": 180,
                "onboarding_completed": 162,
                "completion_rate": 90.0,
                "avg_onboarding_days": 42
            },
            {
                "month": "2024-03-01",
                "total_enrolled": 200,
                "onboarding_completed": 190,
                "completion_rate": 95.0,
                "avg_onboarding_days": 38
            }
        ]
        
        return JSONResponse(
            status_code=200,
            content={
                "success": True,
                "data": results
            }
        )
    except Exception as e:
        logger.error(f"Error fetching KPI metrics: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/onboarding/dropout-risk")
async def get_dropout_risk_analysis():
    """
    Analyze dropout risk for students
    """
    try:
        # Simulated data for demo
        dropout_data = [
            {
                "risk_level": "High",
                "count": 25,
                "percentage": 12.5,
                "avg_days_inactive": 15
            },
            {
                "risk_level": "Medium",
                "count": 45,
                "percentage": 22.5,
                "avg_days_inactive": 8
            },
            {
                "risk_level": "Low",
                "count": 130,
                "percentage": 65.0,
                "avg_days_inactive": 2
            }
        ]
        
        return JSONResponse(
            status_code=200,
            content={
                "success": True,
                "data": dropout_data
            }
        )
    except Exception as e:
        logger.error(f"Error fetching dropout risk: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/onboarding/engagement-metrics")
async def get_engagement_metrics():
    """
    Get student engagement metrics during onboarding
    """
    try:
        # Simulated data for demo
        engagement_data = {
            "total_students": 200,
            "active_students": 185,
            "engagement_rate": 92.5,
            "avg_login_streak": 8,
            "avg_modules_completed": 3.5,
            "avg_quiz_attempts": 2.8,
            "avg_points_earned": 450
        }
        
        return JSONResponse(
            status_code=200,
            content={
                "success": True,
                "data": engagement_data
            }
        )
    except Exception as e:
        logger.error(f"Error fetching engagement metrics: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "Magic Bus Onboarding System"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
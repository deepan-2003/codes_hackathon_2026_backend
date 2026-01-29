"""
Magic Bus Recommendation Engine with File-Based Caching
Complete single-file implementation with JSON cache storage
"""

import os
import json
import hashlib
import logging
import threading
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Callable
from functools import wraps
from pathlib import Path
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from databricks import sql

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ============================================================================
# FILE-BASED CACHE SYSTEM
# ============================================================================

class FileCache:
    """
    File-based JSON cache with TTL support
    Stores cache entries as JSON files in a directory
    """
    
    # TTL Presets (in seconds)
    TTL_SHORT = 60           # 1 minute
    TTL_MEDIUM = 300         # 5 minutes
    TTL_LONG = 900           # 15 minutes
    TTL_EXTENDED = 3600      # 1 hour
    TTL_DAY = 86400          # 24 hours
    
    # Cache key prefixes
    PREFIX_STUDENT = "student_"
    PREFIX_STUDENTS_LIST = "students_list_"
    PREFIX_SCREENING = "screening_"
    PREFIX_STATISTICS = "statistics_"
    PREFIX_SCHOOLS = "schools_"
    PREFIX_DROPOUT = "dropout_"
    PREFIX_CAREER = "career_"
    PREFIX_CONTENT = "content_"
    PREFIX_COHORT = "cohort_"
    PREFIX_ROADMAP = "roadmap_"
    PREFIX_RESUME = "resume_"
    
    def __init__(self, cache_dir: str = "./cache", max_entries: int = 10000):
        """
        Initialize file cache
        
        Args:
            cache_dir: Directory to store cache files
            max_entries: Maximum number of cache entries before cleanup
        """
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.max_entries = max_entries
        self._lock = threading.RLock()
        self._stats = {
            "hits": 0,
            "misses": 0,
            "sets": 0,
            "deletes": 0,
            "errors": 0
        }
        
        # Index file for faster lookups
        self.index_file = self.cache_dir / "_index.json"
        self._index = self._load_index()
        
        # Cleanup on startup
        self._cleanup_expired()
        
        logger.info(f"FileCache initialized at {self.cache_dir}")
    
    def _load_index(self) -> Dict:
        """Load cache index from file"""
        try:
            if self.index_file.exists():
                with open(self.index_file, 'r') as f:
                    return json.load(f)
        except Exception as e:
            logger.error(f"Error loading cache index: {e}")
        return {"entries": {}, "created_at": datetime.utcnow().isoformat()}
    
    def _save_index(self):
        """Save cache index to file"""
        try:
            with open(self.index_file, 'w') as f:
                json.dump(self._index, f, indent=2, default=str)
        except Exception as e:
            logger.error(f"Error saving cache index: {e}")
    
    def _get_cache_path(self, key: str) -> Path:
        """Get file path for cache key"""
        # Create safe filename from key
        safe_key = hashlib.md5(key.encode()).hexdigest()
        return self.cache_dir / f"{safe_key}.json"
    
    @staticmethod
    def generate_key(*args, **kwargs) -> str:
        """Generate cache key from arguments"""
        key_parts = [str(arg) for arg in args if arg is not None]
        key_parts.extend([f"{k}={v}" for k, v in sorted(kwargs.items()) if v is not None])
        key_string = "_".join(key_parts) if key_parts else "default"
        return key_string
    
    def get(self, key: str) -> Optional[Any]:
        """
        Get value from cache
        
        Args:
            key: Cache key
            
        Returns:
            Cached value or None if not found/expired
        """
        with self._lock:
            try:
                # Check index first
                if key not in self._index.get("entries", {}):
                    self._stats["misses"] += 1
                    return None
                
                entry_info = self._index["entries"][key]
                expires_at = datetime.fromisoformat(entry_info["expires_at"])
                
                # Check if expired
                if datetime.utcnow() > expires_at:
                    self._delete_entry(key)
                    self._stats["misses"] += 1
                    return None
                
                # Read from file
                cache_path = self._get_cache_path(key)
                if not cache_path.exists():
                    self._delete_entry(key)
                    self._stats["misses"] += 1
                    return None
                
                with open(cache_path, 'r') as f:
                    data = json.load(f)
                
                # Add cache metadata
                data["_cached"] = True
                data["_cache_key"] = key
                data["_cached_at"] = entry_info.get("created_at")
                data["_expires_at"] = entry_info.get("expires_at")
                
                self._stats["hits"] += 1
                logger.debug(f"Cache HIT: {key}")
                return data
                
            except Exception as e:
                logger.error(f"Cache GET error for {key}: {e}")
                self._stats["errors"] += 1
                self._stats["misses"] += 1
                return None
    
    def set(self, key: str, value: Any, ttl: int = TTL_MEDIUM) -> bool:
        """
        Set value in cache
        
        Args:
            key: Cache key
            value: Value to cache (must be JSON serializable)
            ttl: Time to live in seconds
            
        Returns:
            True if successful
        """
        with self._lock:
            try:
                # Check if cleanup needed
                if len(self._index.get("entries", {})) >= self.max_entries:
                    self._cleanup_expired()
                    self._cleanup_oldest(self.max_entries // 10)  # Remove 10% oldest
                
                cache_path = self._get_cache_path(key)
                now = datetime.utcnow()
                expires_at = now + timedelta(seconds=ttl)
                
                # Prepare data
                cache_data = value.copy() if isinstance(value, dict) else {"value": value}
                cache_data["_cached_at"] = now.isoformat()
                
                # Write to file
                with open(cache_path, 'w') as f:
                    json.dump(cache_data, f, indent=2, default=str)
                
                # Update index
                if "entries" not in self._index:
                    self._index["entries"] = {}
                    
                self._index["entries"][key] = {
                    "created_at": now.isoformat(),
                    "expires_at": expires_at.isoformat(),
                    "ttl": ttl,
                    "file": str(cache_path.name)
                }
                self._save_index()
                
                self._stats["sets"] += 1
                logger.debug(f"Cache SET: {key} (TTL: {ttl}s)")
                return True
                
            except Exception as e:
                logger.error(f"Cache SET error for {key}: {e}")
                self._stats["errors"] += 1
                return False
    
    def delete(self, key: str) -> bool:
        """Delete key from cache"""
        with self._lock:
            return self._delete_entry(key)
    
    def _delete_entry(self, key: str) -> bool:
        """Internal delete method"""
        try:
            # Remove file
            cache_path = self._get_cache_path(key)
            if cache_path.exists():
                cache_path.unlink()
            
            # Remove from index
            if key in self._index.get("entries", {}):
                del self._index["entries"][key]
                self._save_index()
            
            self._stats["deletes"] += 1
            return True
            
        except Exception as e:
            logger.error(f"Cache DELETE error for {key}: {e}")
            self._stats["errors"] += 1
            return False
    
    def delete_pattern(self, pattern: str) -> int:
        """Delete all keys matching pattern"""
        with self._lock:
            count = 0
            keys_to_delete = [
                k for k in self._index.get("entries", {}).keys()
                if pattern in k
            ]
            for key in keys_to_delete:
                if self._delete_entry(key):
                    count += 1
            return count
    
    def exists(self, key: str) -> bool:
        """Check if key exists and is not expired"""
        with self._lock:
            if key not in self._index.get("entries", {}):
                return False
            
            entry_info = self._index["entries"][key]
            expires_at = datetime.fromisoformat(entry_info["expires_at"])
            
            if datetime.utcnow() > expires_at:
                self._delete_entry(key)
                return False
            
            return True
    
    def clear(self) -> bool:
        """Clear all cache"""
        with self._lock:
            try:
                # Remove all cache files
                for cache_file in self.cache_dir.glob("*.json"):
                    if cache_file.name != "_index.json":
                        cache_file.unlink()
                
                # Reset index
                self._index = {"entries": {}, "created_at": datetime.utcnow().isoformat()}
                self._save_index()
                
                logger.info("Cache cleared")
                return True
                
            except Exception as e:
                logger.error(f"Cache CLEAR error: {e}")
                return False
    
    def _cleanup_expired(self) -> int:
        """Remove expired entries"""
        count = 0
        now = datetime.utcnow()
        
        keys_to_delete = []
        for key, info in self._index.get("entries", {}).items():
            try:
                expires_at = datetime.fromisoformat(info["expires_at"])
                if now > expires_at:
                    keys_to_delete.append(key)
            except:
                keys_to_delete.append(key)
        
        for key in keys_to_delete:
            if self._delete_entry(key):
                count += 1
        
        if count > 0:
            logger.info(f"Cleaned up {count} expired cache entries")
        
        return count
    
    def _cleanup_oldest(self, count: int) -> int:
        """Remove oldest entries"""
        entries = self._index.get("entries", {})
        if len(entries) <= count:
            return 0
        
        # Sort by created_at
        sorted_entries = sorted(
            entries.items(),
            key=lambda x: x[1].get("created_at", "")
        )
        
        removed = 0
        for key, _ in sorted_entries[:count]:
            if self._delete_entry(key):
                removed += 1
        
        return removed
    
    def get_stats(self) -> Dict:
        """Get cache statistics"""
        with self._lock:
            total_entries = len(self._index.get("entries", {}))
            total_hits = self._stats["hits"]
            total_misses = self._stats["misses"]
            hit_rate = round(total_hits / max(total_hits + total_misses, 1) * 100, 2)
            
            # Calculate cache size
            cache_size = sum(
                f.stat().st_size for f in self.cache_dir.glob("*.json")
                if f.exists()
            )
            
            return {
                "backend": "file",
                "cache_dir": str(self.cache_dir),
                "total_entries": total_entries,
                "max_entries": self.max_entries,
                "cache_size_bytes": cache_size,
                "cache_size_mb": round(cache_size / (1024 * 1024), 2),
                "hits": total_hits,
                "misses": total_misses,
                "sets": self._stats["sets"],
                "deletes": self._stats["deletes"],
                "errors": self._stats["errors"],
                "hit_rate": hit_rate
            }
    
    # ========================================================================
    # CONVENIENCE METHODS
    # ========================================================================
    
    def get_student(self, student_id: int) -> Optional[Dict]:
        """Get cached student details"""
        key = f"{self.PREFIX_STUDENT}{student_id}"
        return self.get(key)
    
    def set_student(self, student_id: int, data: Dict, ttl: int = TTL_MEDIUM) -> bool:
        """Cache student details"""
        key = f"{self.PREFIX_STUDENT}{student_id}"
        return self.set(key, data, ttl)
    
    def get_students_list(self, **filters) -> Optional[Dict]:
        """Get cached students list"""
        filter_key = self.generate_key(**filters)
        key = f"{self.PREFIX_STUDENTS_LIST}{filter_key}"
        return self.get(key)
    
    def set_students_list(self, data: Dict, ttl: int = TTL_SHORT, **filters) -> bool:
        """Cache students list"""
        filter_key = self.generate_key(**filters)
        key = f"{self.PREFIX_STUDENTS_LIST}{filter_key}"
        return self.set(key, data, ttl)
    
    def get_screening(self, student_id: int) -> Optional[Dict]:
        """Get cached screening data"""
        key = f"{self.PREFIX_SCREENING}{student_id}"
        return self.get(key)
    
    def set_screening(self, student_id: int, data: Dict, ttl: int = TTL_MEDIUM) -> bool:
        """Cache screening data"""
        key = f"{self.PREFIX_SCREENING}{student_id}"
        return self.set(key, data, ttl)
    
    def get_statistics(self) -> Optional[Dict]:
        """Get cached statistics"""
        key = f"{self.PREFIX_STATISTICS}global"
        return self.get(key)
    
    def set_statistics(self, data: Dict, ttl: int = TTL_LONG) -> bool:
        """Cache statistics"""
        key = f"{self.PREFIX_STATISTICS}global"
        return self.set(key, data, ttl)
    
    def get_schools(self, **filters) -> Optional[Dict]:
        """Get cached schools"""
        filter_key = self.generate_key(**filters)
        key = f"{self.PREFIX_SCHOOLS}{filter_key}"
        return self.get(key)
    
    def set_schools(self, data: Dict, ttl: int = TTL_EXTENDED, **filters) -> bool:
        """Cache schools"""
        filter_key = self.generate_key(**filters)
        key = f"{self.PREFIX_SCHOOLS}{filter_key}"
        return self.set(key, data, ttl)
    
    def get_dropout_risk(self, student_id: int) -> Optional[Dict]:
        """Get cached dropout risk"""
        key = f"{self.PREFIX_DROPOUT}{student_id}"
        return self.get(key)
    
    def set_dropout_risk(self, student_id: int, data: Dict, ttl: int = TTL_MEDIUM) -> bool:
        """Cache dropout risk"""
        key = f"{self.PREFIX_DROPOUT}{student_id}"
        return self.set(key, data, ttl)
    
    def get_career_matches(self, student_id: int) -> Optional[Dict]:
        """Get cached career matches"""
        key = f"{self.PREFIX_CAREER}{student_id}"
        return self.get(key)
    
    def set_career_matches(self, student_id: int, data: Dict, ttl: int = TTL_LONG) -> bool:
        """Cache career matches"""
        key = f"{self.PREFIX_CAREER}{student_id}"
        return self.set(key, data, ttl)
    
    def get_content_recommendations(self, student_id: int) -> Optional[Dict]:
        """Get cached content recommendations"""
        key = f"{self.PREFIX_CONTENT}{student_id}"
        return self.get(key)
    
    def set_content_recommendations(self, student_id: int, data: Dict, ttl: int = TTL_LONG) -> bool:
        """Cache content recommendations"""
        key = f"{self.PREFIX_CONTENT}{student_id}"
        return self.set(key, data, ttl)
    
    def get_cohort_recommendations(self, student_id: int) -> Optional[Dict]:
        """Get cached cohort recommendations"""
        key = f"{self.PREFIX_COHORT}{student_id}"
        return self.get(key)
    
    def set_cohort_recommendations(self, student_id: int, data: Dict, ttl: int = TTL_LONG) -> bool:
        """Cache cohort recommendations"""
        key = f"{self.PREFIX_COHORT}{student_id}"
        return self.set(key, data, ttl)
    
    def get_resume(self, student_id: int) -> Optional[Dict]:
        """Get cached resume"""
        key = f"{self.PREFIX_RESUME}{student_id}"
        return self.get(key)
    
    def set_resume(self, student_id: int, data: Dict, ttl: int = TTL_EXTENDED) -> bool:
        """Cache resume"""
        key = f"{self.PREFIX_RESUME}{student_id}"
        return self.set(key, data, ttl)
    
    def invalidate_student(self, student_id: int) -> int:
        """Invalidate all cache for a student"""
        prefixes = [
            self.PREFIX_STUDENT,
            self.PREFIX_SCREENING,
            self.PREFIX_DROPOUT,
            self.PREFIX_CAREER,
            self.PREFIX_CONTENT,
            self.PREFIX_COHORT,
            self.PREFIX_ROADMAP,
            self.PREFIX_RESUME
        ]
        count = 0
        for prefix in prefixes:
            if self.delete(f"{prefix}{student_id}"):
                count += 1
        return count
    
    def invalidate_students_list(self) -> int:
        """Invalidate all students list cache"""
        return self.delete_pattern(self.PREFIX_STUDENTS_LIST)


# ============================================================================
# DATABRICKS CONNECTION
# ============================================================================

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
        """Execute query and return results"""
        connection = self.get_connection()
        cursor = connection.cursor()
        
        try:
            if params:
                for key, value in params.items():
                    if isinstance(value, str):
                        query = query.replace(f":{key}", f"'{value}'")
                    else:
                        query = query.replace(f":{key}", str(value))
            
            cursor.execute(query)
            columns = [desc[0] for desc in cursor.description]
            results = [dict(zip(columns, row)) for row in cursor.fetchall()]
            return results
            
        except Exception as e:
            logger.error(f"Query error: {e}")
            raise
        finally:
            cursor.close()
            connection.close()


# ============================================================================
# INITIALIZE GLOBAL INSTANCES
# ============================================================================

# Initialize cache
cache = FileCache(cache_dir="./cache", max_entries=10000)

# Initialize database connection
db_conn = DatabricksConnection()


# ============================================================================
# STUDENT MANAGER WITH CACHING
# ============================================================================

class StudentManager:
    """Student data management with file-based caching"""
    
    ONBOARDING_STAGES = [
        {"id": "registration", "name": "Registration", "icon": "📝", "description": "Account creation"},
        {"id": "profile_setup", "name": "Profile Setup", "icon": "👤", "description": "Complete profile"},
        {"id": "initial_assessment", "name": "Initial Assessment", "icon": "📊", "description": "Baseline evaluation"},
        {"id": "orientation", "name": "Orientation", "icon": "🎯", "description": "Platform orientation"},
        {"id": "goal_setting", "name": "Goal Setting", "icon": "🎯", "description": "Set learning goals"},
        {"id": "mentor_assignment", "name": "Mentor Assignment", "icon": "👨‍🏫", "description": "Get assigned mentor"}
    ]
    
    PROGRESSION_STAGES = [
        {"id": "onboarding", "name": "Onboarding", "icon": "🚀", "duration": "1-2 weeks"},
        {"id": "pre_training", "name": "Pre-Training", "icon": "📚", "duration": "2-4 weeks"},
        {"id": "training_cohorts", "name": "Training Cohorts", "icon": "👥", "duration": "8-12 weeks"},
        {"id": "advanced_modules", "name": "Advanced Modules", "icon": "🎓", "duration": "4-6 weeks"},
        {"id": "placement_prep", "name": "Placement Prep", "icon": "📋", "duration": "2-3 weeks"},
        {"id": "placement_sessions", "name": "Placement Sessions", "icon": "🎤", "duration": "1-2 weeks"},
        {"id": "job_fair", "name": "Job Fair", "icon": "🏢", "duration": "1 week"},
        {"id": "placement", "name": "Placement", "icon": "💼", "duration": "Ongoing"},
        {"id": "alumni", "name": "Alumni Network", "icon": "🌟", "duration": "Ongoing"}
    ]
    
    def __init__(self, file_cache: FileCache):
        self.cache = file_cache
    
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
        """List students with caching"""
        
        # Check cache
        cached = self.cache.get_students_list(
            page=page, page_size=page_size, status=status,
            school_id=school_id, grade=grade, search=search,
            sort_by=sort_by, sort_order=sort_order
        )
        if cached:
            logger.info("Cache HIT: students_list")
            return cached
        
        logger.info("Cache MISS: students_list")
        
        # Build query
        conditions = ["1=1"]
        if status and status != "all":
            conditions.append(f"s.is_active = {'true' if status == 'active' else 'false'}")
        if school_id and str(school_id) != "all":
            conditions.append(f"s.school_id = {school_id}")
        if grade and str(grade) != "all":
            conditions.append(f"s.grade = {grade}")
        if search:
            search_escaped = search.replace("'", "''")
            conditions.append(
                f"(LOWER(s.display_name) LIKE LOWER('%{search_escaped}%') "
                f"OR s.student_code LIKE '%{search_escaped}%')"
            )
        
        where_clause = " AND ".join(conditions)
        
        sort_map = {
            "student_id": "s.student_id", "name": "s.display_name",
            "age": "s.age", "grade": "s.grade", "total_points": "s.total_points",
            "last_login": "s.last_login", "enrollment_date": "s.enrollment_date"
        }
        sort_field = sort_map.get(sort_by, "s.student_id")
        
        # Count
        count_query = f"SELECT COUNT(*) as total FROM postgres_apac.base_data.students s WHERE {where_clause}"
        count_result = db_conn.execute_query(count_query)
        total_count = count_result[0]['total'] if count_result else 0
        
        # Main query
        offset = (page - 1) * page_size
        query = f"""
        SELECT 
            s.student_id, s.student_code, s.display_name, s.email, s.age, s.grade,
            s.section, s.enrollment_date, s.is_active, s.onboarding_completed,
            s.total_points, s.current_level, s.login_streak, s.last_login,
            s.preferred_language, s.device_access,
            sch.school_name, sch.district, sch.state,
            DATEDIFF(CURRENT_DATE(), s.enrollment_date) as days_since_enrollment,
            COALESCE(DATEDIFF(CURRENT_DATE(), s.last_login), 999) as days_since_last_login
        FROM postgres_apac.base_data.students s
        LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
        WHERE {where_clause}
        ORDER BY {sort_field} {sort_order.upper()}
        LIMIT {page_size} OFFSET {offset}
        """
        
        results = db_conn.execute_query(query)
        
        students = [{
            "student_id": r['student_id'],
            "student_code": r['student_code'],
            "name": r['display_name'],
            "email": r['email'],
            "age": r['age'],
            "grade": r['grade'],
            "section": r['section'],
            "enrollment_date": str(r['enrollment_date']) if r['enrollment_date'] else None,
            "is_active": r['is_active'],
            "onboarding_completed": r['onboarding_completed'],
            "total_points": r['total_points'],
            "current_level": r['current_level'],
            "login_streak": r['login_streak'],
            "last_login": str(r['last_login']) if r['last_login'] else None,
            "preferred_language": r['preferred_language'],
            "device_access": r['device_access'],
            "school": {"name": r['school_name'], "district": r['district'], "state": r['state']},
            "days_since_enrollment": r['days_since_enrollment'],
            "days_since_last_login": r['days_since_last_login']
        } for r in results]
        
        result = {
            "students": students,
            "pagination": {
                "page": page, "page_size": page_size, "total_count": total_count,
                "total_pages": (total_count + page_size - 1) // page_size,
                "has_next": page * page_size < total_count, "has_previous": page > 1
            },
            "generated_at": datetime.utcnow().isoformat()
        }
        
        # Cache result
        self.cache.set_students_list(
            result, ttl=FileCache.TTL_SHORT,
            page=page, page_size=page_size, status=status,
            school_id=school_id, grade=grade, search=search,
            sort_by=sort_by, sort_order=sort_order
        )
        
        return result
    
    def get_student_details(self, student_id: int) -> Dict:
        """Get student details with caching"""
        
        cached = self.cache.get_student(student_id)
        if cached:
            logger.info(f"Cache HIT: student_{student_id}")
            return cached
        
        logger.info(f"Cache MISS: student_{student_id}")
        
        # Student query
        query = """
        SELECT s.*, sch.school_name, sch.district, sch.state, sch.school_type
        FROM postgres_apac.base_data.students s
        LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
        WHERE s.student_id = :student_id
        """
        results = db_conn.execute_query(query, {"student_id": student_id})
        if not results:
            raise ValueError(f"Student {student_id} not found")
        
        student = results[0]
        
        # Skills
        skills_query = """
        SELECT sk.skill_name, sc.category_name, ss.proficiency_level, ss.proficiency_label, ss.certified
        FROM postgres_apac.base_data.student_skills ss
        JOIN postgres_apac.base_data.skills sk ON ss.skill_id = sk.skill_id
        JOIN postgres_apac.base_data.skill_categories sc ON sk.category_id = sc.category_id
        WHERE ss.student_id = :student_id ORDER BY ss.proficiency_level DESC
        """
        skills = db_conn.execute_query(skills_query, {"student_id": student_id})
        
        # Progress
        progress_query = """
        SELECT lm.module_name, l.lesson_title, sp.status, sp.completion_percentage, sp.points_earned
        FROM postgres_apac.base_data.student_progress sp
        JOIN postgres_apac.base_data.learning_modules lm ON sp.module_id = lm.module_id
        LEFT JOIN postgres_apac.base_data.lessons l ON sp.lesson_id = l.lesson_id
        WHERE sp.student_id = :student_id ORDER BY sp.updated_at DESC LIMIT 20
        """
        progress = db_conn.execute_query(progress_query, {"student_id": student_id})
        
        # Quizzes
        quiz_query = """
        SELECT q.quiz_title, qa.score, qa.passed, qa.completed_at
        FROM postgres_apac.base_data.quiz_attempts qa
        JOIN postgres_apac.base_data.quizzes q ON qa.quiz_id = q.quiz_id
        WHERE qa.student_id = :student_id ORDER BY qa.completed_at DESC LIMIT 20
        """
        quizzes = db_conn.execute_query(quiz_query, {"student_id": student_id})
        
        # Achievements
        ach_query = """
        SELECT a.achievement_name, a.category, a.badge_color, sa.earned_at
        FROM postgres_apac.base_data.student_achievements sa
        JOIN postgres_apac.base_data.achievements a ON sa.achievement_id = a.achievement_id
        WHERE sa.student_id = :student_id ORDER BY sa.earned_at DESC
        """
        achievements = db_conn.execute_query(ach_query, {"student_id": student_id})
        
        # Career interests
        career_query = """
        SELECT cp.pathway_name, cp.industry_sector, ci.confidence_score, ci.is_primary_interest
        FROM postgres_apac.base_data.career_interests ci
        JOIN postgres_apac.base_data.career_pathways cp ON ci.pathway_id = cp.pathway_id
        WHERE ci.student_id = :student_id ORDER BY ci.confidence_score DESC
        """
        careers = db_conn.execute_query(career_query, {"student_id": student_id})
        
        result = {
            "student_id": student_id,
            "personal_info": {
                "student_code": student['student_code'], "name": student['display_name'],
                "email": student['email'], "age": student['age'], "grade": student['grade'],
                "section": student['section'], "preferred_language": student['preferred_language'],
                "device_access": student['device_access']
            },
            "enrollment_info": {
                "enrollment_date": str(student['enrollment_date']) if student['enrollment_date'] else None,
                "is_active": student['is_active'], "onboarding_completed": student['onboarding_completed'],
                "current_level": student['current_level'], "total_points": student['total_points'],
                "login_streak": student['login_streak'],
                "last_login": str(student['last_login']) if student['last_login'] else None
            },
            "school_info": {
                "school_name": student['school_name'], "district": student['district'],
                "state": student['state'], "school_type": student['school_type']
            },
            "skills": [{"name": s['skill_name'], "category": s['category_name'],
                       "proficiency_level": s['proficiency_level'], "proficiency_label": s['proficiency_label'],
                       "certified": s['certified']} for s in skills],
            "learning_progress": [{"module": p['module_name'], "lesson": p['lesson_title'],
                                  "status": p['status'], "completion_percentage": p['completion_percentage'],
                                  "points_earned": p['points_earned']} for p in progress],
            "quiz_history": [{"title": q['quiz_title'], "score": q['score'], "passed": q['passed'],
                            "completed_at": str(q['completed_at']) if q['completed_at'] else None} for q in quizzes],
            "achievements": [{"name": a['achievement_name'], "category": a['category'],
                            "badge_color": a['badge_color'],
                            "earned_at": str(a['earned_at']) if a['earned_at'] else None} for a in achievements],
            "career_interests": [{"pathway": c['pathway_name'], "sector": c['industry_sector'],
                                 "confidence_score": float(c['confidence_score']) if c['confidence_score'] else 0,
                                 "is_primary": c['is_primary_interest']} for c in careers],
            "summary": {
                "total_skills": len(skills),
                "skills_certified": len([s for s in skills if s['certified']]),
                "modules_completed": len(set([p['module_name'] for p in progress if p['status'] == 'completed'])),
                "lessons_completed": len([p for p in progress if p['status'] == 'completed']),
                "total_quiz_attempts": len(quizzes),
                "quiz_pass_rate": (len([q for q in quizzes if q['passed']]) / len(quizzes) * 100) if quizzes else 0,
                "total_achievements": len(achievements)
            },
            "generated_at": datetime.utcnow().isoformat()
        }
        
        self.cache.set_student(student_id, result, ttl=FileCache.TTL_MEDIUM)
        return result
    
    def get_student_screening(self, student_id: int) -> Dict:
        """Get screening assessment with caching"""
        
        cached = self.cache.get_screening(student_id)
        if cached:
            logger.info(f"Cache HIT: screening_{student_id}")
            return cached
        
        logger.info(f"Cache MISS: screening_{student_id}")
        
        query = """
        WITH student_data AS (
            SELECT s.student_id, s.display_name, s.student_code, s.enrollment_date,
                   s.onboarding_completed, s.total_points, s.login_streak, s.last_login,
                   sch.school_name, sch.district, sch.state,
                   DATEDIFF(CURRENT_DATE(), s.enrollment_date) as days_in_program
            FROM postgres_apac.base_data.students s
            LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
            WHERE s.student_id = :student_id
        ),
        progress_summary AS (
            SELECT student_id,
                   COUNT(DISTINCT CASE WHEN status = 'completed' THEN lesson_id END) as lessons_completed,
                   COUNT(DISTINCT CASE WHEN status = 'completed' THEN module_id END) as modules_completed
            FROM postgres_apac.base_data.student_progress WHERE student_id = :student_id GROUP BY student_id
        ),
        quiz_summary AS (
            SELECT student_id, COUNT(*) as total_attempts, AVG(score) as avg_score,
                   SUM(CASE WHEN passed THEN 1 ELSE 0 END) as quizzes_passed
            FROM postgres_apac.base_data.quiz_attempts WHERE student_id = :student_id GROUP BY student_id
        ),
        skill_summary AS (
            SELECT student_id, COUNT(*) as total_skills,
                   SUM(CASE WHEN certified THEN 1 ELSE 0 END) as certified_skills
            FROM postgres_apac.base_data.student_skills WHERE student_id = :student_id GROUP BY student_id
        )
        SELECT sd.*, COALESCE(ps.lessons_completed, 0) as lessons_completed,
               COALESCE(ps.modules_completed, 0) as modules_completed,
               COALESCE(qs.total_attempts, 0) as quiz_attempts,
               COALESCE(qs.avg_score, 0) as avg_quiz_score,
               COALESCE(qs.quizzes_passed, 0) as quizzes_passed,
               COALESCE(ss.total_skills, 0) as total_skills,
               COALESCE(ss.certified_skills, 0) as certified_skills
        FROM student_data sd
        LEFT JOIN progress_summary ps ON sd.student_id = ps.student_id
        LEFT JOIN quiz_summary qs ON sd.student_id = qs.student_id
        LEFT JOIN skill_summary ss ON sd.student_id = ss.student_id
        """
        
        results = db_conn.execute_query(query, {"student_id": student_id})
        if not results:
            raise ValueError(f"Student {student_id} not found")
        
        data = results[0]
        
        # Calculate scores
        scores = {
            "onboarding": 20 if data['onboarding_completed'] else 0,
            "engagement": min(20, (data['login_streak'] or 0) * 2),
            "learning_progress": min(20, (data['lessons_completed'] or 0) * 2),
            "assessment": min(20, (float(data['avg_quiz_score'] or 0) / 5)),
            "skills": min(20, (data['total_skills'] or 0) * 4)
        }
        total_score = sum(scores.values())
        
        # Status
        if total_score >= 80:
            status, status_reason = "approved", "Excellent progress"
        elif total_score >= 60:
            status, status_reason = "approved", "Good progress"
        elif total_score >= 40:
            status, status_reason = "pending", "Needs support"
        else:
            status, status_reason = "pending", "Requires intervention"
        
        # Onboarding stages
        onboarding_stages = {
            "registration": {"completed": True, "name": "Registration", "icon": "📝"},
            "profile_setup": {"completed": True, "name": "Profile Setup", "icon": "👤"},
            "initial_assessment": {"completed": (data['quiz_attempts'] or 0) > 0, "name": "Initial Assessment", "icon": "📊"},
            "orientation": {"completed": data['onboarding_completed'] or False, "name": "Orientation", "icon": "🎯"},
            "goal_setting": {"completed": (data['total_skills'] or 0) > 0, "name": "Goal Setting", "icon": "🎯"},
            "mentor_assignment": {"completed": data['onboarding_completed'] or False, "name": "Mentor Assignment", "icon": "👨‍🏫"}
        }
        
        # Progression stages
        lessons = data['lessons_completed'] or 0
        modules = data['modules_completed'] or 0
        skills = data['total_skills'] or 0
        points = data['total_points'] or 0
        quiz_score = float(data['avg_quiz_score'] or 0)
        
        progression_stages = {
            "onboarding": {"completed": data['onboarding_completed'] or False, "progress": 100 if data['onboarding_completed'] else 50, "status": "completed" if data['onboarding_completed'] else "in_progress", "name": "Onboarding", "icon": "🚀", "duration": "1-2 weeks"},
            "pre_training": {"completed": lessons >= 10, "progress": min(100, (lessons / 10) * 100), "status": "completed" if lessons >= 10 else "in_progress" if lessons > 0 else "pending", "name": "Pre-Training", "icon": "📚", "duration": "2-4 weeks"},
            "training_cohorts": {"completed": modules >= 3 and skills >= 5, "progress": min(100, ((modules / 3) * 50) + ((skills / 5) * 50)), "status": "completed" if modules >= 3 and skills >= 5 else "in_progress" if modules > 0 else "pending", "name": "Training Cohorts", "icon": "👥", "duration": "8-12 weeks"},
            "advanced_modules": {"completed": modules >= 5 and quiz_score >= 70, "progress": min(100, ((modules / 5) * 50) + ((quiz_score / 70) * 50)), "status": "completed" if modules >= 5 and quiz_score >= 70 else "in_progress" if modules >= 3 else "locked", "name": "Advanced Modules", "icon": "🎓", "duration": "4-6 weeks"},
            "placement_prep": {"completed": points >= 500 and skills >= 8, "progress": min(100, ((points / 500) * 50) + ((skills / 8) * 50)), "status": "completed" if points >= 500 and skills >= 8 else "in_progress" if modules >= 5 else "locked", "name": "Placement Prep", "icon": "📋", "duration": "2-3 weeks"},
            "placement_sessions": {"completed": points >= 800, "progress": min(100, (points / 800) * 100), "status": "completed" if points >= 800 else "in_progress" if points >= 500 else "locked", "name": "Placement Sessions", "icon": "🎤", "duration": "1-2 weeks"},
            "job_fair": {"completed": points >= 1000, "progress": min(100, (points / 1000) * 100), "status": "completed" if points >= 1000 else "in_progress" if points >= 800 else "locked", "name": "Job Fair", "icon": "🏢", "duration": "1 week"},
            "placement": {"completed": False, "progress": 0, "status": "locked" if points < 1000 else "in_progress", "name": "Placement", "icon": "💼", "duration": "Ongoing"},
            "alumni": {"completed": False, "progress": 0, "status": "locked", "name": "Alumni Network", "icon": "🌟", "duration": "Ongoing"}
        }
        
        # Recommendations
        recommendations = []
        if not data['onboarding_completed']:
            recommendations.append("Complete onboarding process")
        if (data['login_streak'] or 0) < 5:
            recommendations.append("Improve login consistency")
        if lessons < 5:
            recommendations.append("Complete more lessons")
        if quiz_score < 60:
            recommendations.append("Improve quiz performance")
        if skills < 3:
            recommendations.append("Acquire more skills")
        if not recommendations:
            recommendations.append("Continue current progress")
        
        result = {
            "student_id": student_id,
            "student_name": data['display_name'],
            "student_code": data['student_code'],
            "location": f"{data['district']}, {data['state']}",
            "school": data['school_name'],
            "screening_score": total_score,
            "status": status,
            "status_reason": status_reason,
            "days_in_process": data['days_in_program'],
            "scores": scores,
            "onboarding_stages": onboarding_stages,
            "progression_stages": progression_stages,
            "metrics": {
                "onboarding_completed": data['onboarding_completed'],
                "login_streak": data['login_streak'],
                "lessons_completed": data['lessons_completed'],
                "modules_completed": data['modules_completed'],
                "quiz_attempts": data['quiz_attempts'],
                "avg_quiz_score": float(data['avg_quiz_score'] or 0),
                "total_skills": data['total_skills'],
                "certified_skills": data['certified_skills'],
                "total_points": data['total_points']
            },
            "recommendations": recommendations,
            "generated_at": datetime.utcnow().isoformat()
        }
        
        self.cache.set_screening(student_id, result, ttl=FileCache.TTL_MEDIUM)
        return result
    
    def get_statistics(self) -> Dict:
        """Get statistics with caching"""
        
        cached = self.cache.get_statistics()
        if cached:
            logger.info("Cache HIT: statistics")
            return cached
        
        logger.info("Cache MISS: statistics")
        
        query = """
        SELECT COUNT(*) as total_students,
               COUNT(CASE WHEN is_active THEN 1 END) as active_students,
               COUNT(CASE WHEN onboarding_completed THEN 1 END) as onboarded_students,
               AVG(age) as avg_age, AVG(total_points) as avg_points,
               AVG(login_streak) as avg_login_streak,
               COUNT(DISTINCT school_id) as total_schools
        FROM postgres_apac.base_data.students
        """
        results = db_conn.execute_query(query)
        data = results[0] if results else {}
        
        # Screening distribution
        screening_query = """
        WITH screening_calc AS (
            SELECT s.student_id,
                (CASE WHEN s.onboarding_completed THEN 20 ELSE 0 END +
                 LEAST(20, COALESCE(s.login_streak, 0) * 2) +
                 LEAST(20, COALESCE(prog.lessons_completed, 0) * 2) +
                 LEAST(20, COALESCE(quiz.avg_score, 0) / 5) +
                 LEAST(20, COALESCE(skill.total_skills, 0) * 4)) as score
            FROM postgres_apac.base_data.students s
            LEFT JOIN (SELECT student_id, COUNT(DISTINCT CASE WHEN status = 'completed' THEN lesson_id END) as lessons_completed FROM postgres_apac.base_data.student_progress GROUP BY student_id) prog ON s.student_id = prog.student_id
            LEFT JOIN (SELECT student_id, AVG(score) as avg_score FROM postgres_apac.base_data.quiz_attempts GROUP BY student_id) quiz ON s.student_id = quiz.student_id
            LEFT JOIN (SELECT student_id, COUNT(*) as total_skills FROM postgres_apac.base_data.student_skills WHERE proficiency_level >= 1 GROUP BY student_id) skill ON s.student_id = skill.student_id
            WHERE s.is_active = true
        )
        SELECT COUNT(CASE WHEN score >= 80 THEN 1 END) as high_priority,
               COUNT(CASE WHEN score >= 60 AND score < 80 THEN 1 END) as standard,
               COUNT(CASE WHEN score >= 40 AND score < 60 THEN 1 END) as needs_support,
               COUNT(CASE WHEN score < 40 THEN 1 END) as at_risk
        FROM screening_calc
        """
        screening_results = db_conn.execute_query(screening_query)
        screening_data = screening_results[0] if screening_results else {}
        
        result = {
            "overview": {
                "total_students": data.get('total_students', 0),
                "active_students": data.get('active_students', 0),
                "onboarded_students": data.get('onboarded_students', 0),
                "onboarding_rate": round((data.get('onboarded_students', 0) / max(data.get('total_students', 1), 1)) * 100, 2),
                "avg_age": round(float(data.get('avg_age', 0) or 0), 1),
                "avg_points": round(float(data.get('avg_points', 0) or 0), 0),
                "avg_login_streak": round(float(data.get('avg_login_streak', 0) or 0), 1),
                "total_schools": data.get('total_schools', 0)
            },
            "screening_status": {
                "high_priority": screening_data.get('high_priority', 0),
                "standard": screening_data.get('standard', 0),
                "needs_support": screening_data.get('needs_support', 0),
                "at_risk": screening_data.get('at_risk', 0)
            },
            "generated_at": datetime.utcnow().isoformat()
        }
        
        self.cache.set_statistics(result, ttl=FileCache.TTL_LONG)
        return result
    
    def get_schools(self, state: str = None, district: str = None, is_active: bool = True) -> Dict:
        """Get schools with caching"""
        
        cached = self.cache.get_schools(state=state, district=district, is_active=is_active)
        if cached:
            logger.info("Cache HIT: schools")
            return cached
        
        logger.info("Cache MISS: schools")
        
        conditions = []
        if is_active is not None:
            conditions.append(f"is_active = {str(is_active).lower()}")
        if state:
            conditions.append(f"state = '{state}'")
        if district:
            conditions.append(f"district = '{district}'")
        
        where_clause = " AND ".join(conditions) if conditions else "1=1"
        
        query = f"""
        SELECT school_id, school_name, school_type, state, district, pincode,
               primary_language, student_capacity, has_computer_lab, internet_connectivity, is_active,
               (SELECT COUNT(*) FROM postgres_apac.base_data.students WHERE school_id = s.school_id) as student_count
        FROM postgres_apac.base_data.schools s WHERE {where_clause} ORDER BY school_name
        """
        results = db_conn.execute_query(query)
        
        schools = [{"school_id": r['school_id'], "name": r['school_name'], "type": r['school_type'],
                   "state": r['state'], "district": r['district'], "pincode": r['pincode'],
                   "primary_language": r['primary_language'], "student_capacity": r['student_capacity'],
                   "student_count": r['student_count'], "has_computer_lab": r['has_computer_lab'],
                   "internet_connectivity": r['internet_connectivity'], "is_active": r['is_active']} for r in results]
        
        states = sorted(list(set([s['state'] for s in schools if s['state']])))
        districts = sorted(list(set([s['district'] for s in schools if s['district']])))
        
        result = {
            "schools": schools,
            "total_count": len(schools),
            "filters": {"states": states, "districts": districts},
            "generated_at": datetime.utcnow().isoformat()
        }
        
        self.cache.set_schools(result, ttl=FileCache.TTL_EXTENDED, state=state, district=district, is_active=is_active)
        return result


# ============================================================================
# DROPOUT PREDICTOR WITH CACHING
# ============================================================================

class DropoutPredictor:
    """Dropout risk prediction with caching"""
    
    def __init__(self, file_cache: FileCache):
        self.cache = file_cache
    
    def predict_dropout_risk(self, student_id: int) -> Dict:
        """Predict dropout risk with caching"""
        
        cached = self.cache.get_dropout_risk(student_id)
        if cached:
            logger.info(f"Cache HIT: dropout_{student_id}")
            return cached
        
        logger.info(f"Cache MISS: dropout_{student_id}")
        
        query = """
        WITH student_metrics AS (
            SELECT s.student_id, s.display_name, s.enrollment_date, s.last_login,
                   s.login_streak, s.onboarding_completed, s.total_points,
                   COALESCE(DATEDIFF(CURRENT_TIMESTAMP(), s.last_login), 999) as days_since_last_login,
                   COUNT(DISTINCT sp.lesson_id) as lessons_started,
                   COUNT(DISTINCT CASE WHEN sp.status = 'completed' THEN sp.lesson_id END) as lessons_completed,
                   COALESCE(AVG(sp.completion_percentage), 0) as avg_completion_pct,
                   COUNT(DISTINCT qa.attempt_id) as total_quiz_attempts,
                   COALESCE(AVG(qa.score), 0) as avg_quiz_score,
                   COUNT(DISTINCT us.session_id) as total_sessions,
                   COALESCE(AVG(us.duration_minutes), 0) as avg_session_duration
            FROM postgres_apac.base_data.students s
            LEFT JOIN postgres_apac.base_data.student_progress sp ON s.student_id = sp.student_id
            LEFT JOIN postgres_apac.base_data.quiz_attempts qa ON s.student_id = qa.student_id
            LEFT JOIN postgres_apac.base_data.user_sessions us ON s.student_id = us.student_id
            WHERE s.student_id = :student_id
            GROUP BY s.student_id, s.display_name, s.enrollment_date, s.last_login, s.login_streak, s.onboarding_completed, s.total_points
        )
        SELECT *, CASE WHEN lessons_started > 0 THEN ROUND((lessons_completed / lessons_started) * 100, 2) ELSE 0 END as completion_rate
        FROM student_metrics
        """
        
        results = db_conn.execute_query(query, {"student_id": student_id})
        if not results:
            raise ValueError(f"Student {student_id} not found")
        
        data = results[0]
        
        risk_score = 0
        risk_factors = []
        recommendations = []
        
        # Login activity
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
        
        # Login streak
        if data['login_streak'] == 0:
            risk_score += 15
            risk_factors.append("Zero login streak")
            recommendations.append("Implement daily challenge")
        elif data['login_streak'] < 3:
            risk_score += 10
            risk_factors.append("Low login consistency")
        
        # Completion rate
        completion_rate = float(data['completion_rate'] or 0)
        if completion_rate < 30:
            risk_score += 20
            risk_factors.append(f"Low completion rate: {completion_rate:.1f}%")
            recommendations.append("Assign shorter, easier modules")
        elif completion_rate < 60:
            risk_score += 10
        
        # Quiz performance
        avg_quiz_score = float(data['avg_quiz_score'] or 0)
        if avg_quiz_score < 50 and data['total_quiz_attempts'] > 0:
            risk_score += 15
            risk_factors.append(f"Poor quiz performance: {avg_quiz_score:.1f}%")
            recommendations.append("Provide additional learning support")
        elif avg_quiz_score < 70 and data['total_quiz_attempts'] > 0:
            risk_score += 8
        
        # Onboarding
        if not data['onboarding_completed']:
            risk_score += 10
            risk_factors.append("Onboarding not completed")
            recommendations.append("Assign onboarding buddy/mentor")
        
        if not recommendations:
            recommendations.append("Continue current engagement strategy")
        
        # Risk level
        if risk_score >= 70:
            risk_level, priority = "Critical Risk", 1
        elif risk_score >= 50:
            risk_level, priority = "High Risk", 2
        elif risk_score >= 30:
            risk_level, priority = "Medium Risk", 3
        else:
            risk_level, priority = "Low Risk", 4
        
        result = {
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
        
        self.cache.set_dropout_risk(student_id, result, ttl=FileCache.TTL_MEDIUM)
        return result


# ============================================================================
# CAREER MATCHER WITH CACHING
# ============================================================================

class CareerMatcher:
    """Career matching with caching"""
    
    def __init__(self, file_cache: FileCache):
        self.cache = file_cache
    
    def match_careers(self, student_id: int, top_n: int = 5) -> Dict:
        """Match careers with caching"""
        
        cached = self.cache.get_career_matches(student_id)
        if cached:
            logger.info(f"Cache HIT: career_{student_id}")
            return cached
        
        logger.info(f"Cache MISS: career_{student_id}")
        
        query = """
        WITH student_skills AS (
            SELECT ss.student_id, ss.skill_id, sk.skill_name, ss.proficiency_level
            FROM postgres_apac.base_data.student_skills ss
            JOIN postgres_apac.base_data.skills sk ON ss.skill_id = sk.skill_id
            WHERE ss.student_id = :student_id AND ss.proficiency_level >= 2
        ),
        career_requirements AS (
            SELECT cp.pathway_id, cp.pathway_name, cp.industry_sector, cp.description,
                   cp.entry_salary_range, cp.job_availability, cp.growth_potential,
                   cp.education_required, cp.related_modules,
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
        SELECT *,
            CASE WHEN total_required_skills > 0 THEN ROUND((matched_skills / total_required_skills * 100), 2) ELSE 0 END as match_percentage,
            (COALESCE(matched_skills * 20, 0) + CASE WHEN job_availability = 'High' THEN 20 ELSE 10 END + CASE WHEN growth_potential = 'High' THEN 15 ELSE 5 END) as match_score
        FROM career_requirements
        ORDER BY match_score DESC, match_percentage DESC
        LIMIT :top_n
        """
        
        careers = db_conn.execute_query(query, {"student_id": student_id, "top_n": top_n})
        
        matches = [{
            "pathway_id": c['pathway_id'],
            "pathway_name": c['pathway_name'],
            "industry_sector": c['industry_sector'],
            "match_score": float(c['match_score']),
            "match_percentage": float(c['match_percentage']),
            "description": c['description'],
            "salary_range": c['entry_salary_range'],
            "job_availability": c['job_availability'],
            "growth_potential": c['growth_potential'],
            "education_required": c['education_required'],
            "skills_matched": c['matched_skills'],
            "total_skills_required": c['total_required_skills'],
            "skill_gaps": c['skill_gaps'] or [],
            "recommended_modules": c['related_modules'].split(", ") if c['related_modules'] else []
        } for c in careers]
        
        result = {
            "student_id": student_id,
            "career_matches": matches,
            "total_matches": len(matches),
            "generated_at": datetime.utcnow().isoformat()
        }
        
        self.cache.set_career_matches(student_id, result, ttl=FileCache.TTL_LONG)
        return result


# ============================================================================
# CONTENT PERSONALIZER WITH CACHING
# ============================================================================

class ContentPersonalizer:
    """Content recommendations with caching"""
    
    def __init__(self, file_cache: FileCache):
        self.cache = file_cache
    
    def recommend_content(self, student_id: int, limit: int = 10) -> Dict:
        """Recommend content with caching"""
        
        cached = self.cache.get_content_recommendations(student_id)
        if cached:
            logger.info(f"Cache HIT: content_{student_id}")
            return cached
        
        logger.info(f"Cache MISS: content_{student_id}")
        
        query = """
        WITH student_profile AS (
            SELECT s.student_id, s.preferred_language, s.grade, COALESCE(AVG(ss.proficiency_level), 1) as avg_proficiency
            FROM postgres_apac.base_data.students s
            LEFT JOIN postgres_apac.base_data.student_skills ss ON s.student_id = ss.student_id
            WHERE s.student_id = :student_id GROUP BY s.student_id, s.preferred_language, s.grade
        ),
        relevant_modules AS (
            SELECT lm.module_id, lm.module_name, lm.category, lm.difficulty_level,
                   lm.estimated_hours, lm.total_lessons, lm.description,
                   (CASE WHEN lm.difficulty_level = 'Beginner' AND sp.avg_proficiency < 2 THEN 30
                         WHEN lm.difficulty_level = 'Intermediate' AND sp.avg_proficiency BETWEEN 2 AND 3 THEN 30
                         WHEN lm.difficulty_level = 'Advanced' AND sp.avg_proficiency > 3 THEN 30
                         ELSE 10 END +
                    CASE WHEN lm.is_mandatory THEN 20 ELSE 0 END) as relevance_score
            FROM postgres_apac.base_data.learning_modules lm
            CROSS JOIN student_profile sp
            WHERE lm.is_active = true
            AND NOT EXISTS (SELECT 1 FROM postgres_apac.base_data.student_progress prog
                           WHERE prog.student_id = :student_id AND prog.module_id = lm.module_id AND prog.status = 'completed')
        )
        SELECT *, ROW_NUMBER() OVER (ORDER BY relevance_score DESC, estimated_hours ASC) as rank
        FROM relevant_modules ORDER BY relevance_score DESC LIMIT :limit
        """
        
        modules = db_conn.execute_query(query, {"student_id": student_id, "limit": limit})
        
        recommendations = [{
            "content_id": m['module_id'],
            "content_type": "module",
            "title": m['module_name'],
            "category": m['category'],
            "difficulty_level": m['difficulty_level'],
            "estimated_hours": float(m['estimated_hours'] or 0),
            "total_lessons": m['total_lessons'],
            "description": m['description'],
            "relevance_score": float(m['relevance_score']),
            "rank": m['rank']
        } for m in modules]
        
        result = {
            "student_id": student_id,
            "recommended_content": recommendations,
            "total_recommendations": len(recommendations),
            "generated_at": datetime.utcnow().isoformat()
        }
        
        self.cache.set_content_recommendations(student_id, result, ttl=FileCache.TTL_LONG)
        return result


# ============================================================================
# COHORT RECOMMENDER WITH CACHING
# ============================================================================

class CohortRecommender:
    """Cohort recommendations with caching"""
    
    def __init__(self, file_cache: FileCache):
        self.cache = file_cache
    
    def find_optimal_cohort(self, student_id: int) -> Dict:
        """Find optimal cohort with caching"""
        
        cached = self.cache.get_cohort_recommendations(student_id)
        if cached:
            logger.info(f"Cache HIT: cohort_{student_id}")
            return cached
        
        logger.info(f"Cache MISS: cohort_{student_id}")
        
        # Get student profile
        student_query = """
        SELECT s.student_id, s.age, s.grade, s.preferred_language, s.login_streak,
               sch.state, sch.district, COALESCE(AVG(ss.proficiency_level), 0) as avg_skill_level,
               CASE WHEN s.login_streak > 7 THEN 'High' WHEN s.login_streak > 3 THEN 'Medium' ELSE 'Low' END as engagement_level
        FROM postgres_apac.base_data.students s
        LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
        LEFT JOIN postgres_apac.base_data.student_skills ss ON s.student_id = ss.student_id
        WHERE s.student_id = :student_id
        GROUP BY s.student_id, s.age, s.grade, s.preferred_language, s.login_streak, sch.state, sch.district
        """
        student_results = db_conn.execute_query(student_query, {"student_id": student_id})
        if not student_results:
            raise ValueError(f"Student {student_id} not found")
        
        student = student_results[0]
        
        # Find cohorts
        cohort_query = """
        WITH student_profiles AS (
            SELECT s.student_id, s.age, s.preferred_language, s.login_streak, sch.state, sch.district,
                   COALESCE(AVG(ss.proficiency_level), 0) as avg_skill_level,
                   CASE WHEN s.login_streak > 7 THEN 'High' WHEN s.login_streak > 3 THEN 'Medium' ELSE 'Low' END as engagement_level
            FROM postgres_apac.base_data.students s
            LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
            LEFT JOIN postgres_apac.base_data.student_skills ss ON s.student_id = ss.student_id
            WHERE s.is_active = true AND s.student_id != :student_id
            GROUP BY s.student_id, s.age, s.preferred_language, s.login_streak, sch.state, sch.district
        )
        SELECT state, district, preferred_language, engagement_level,
               COUNT(*) as cohort_size, ROUND(AVG(avg_skill_level), 2) as avg_skill_level,
               MIN(age) as min_age, MAX(age) as max_age,
               (CASE WHEN preferred_language = :language THEN 30 ELSE 0 END +
                CASE WHEN state = :state THEN 20 ELSE 0 END +
                CASE WHEN engagement_level = :engagement THEN 25 ELSE 0 END +
                CASE WHEN ABS(AVG(avg_skill_level) - :skill_level) < 1 THEN 25 ELSE 
                     CASE WHEN ABS(AVG(avg_skill_level) - :skill_level) < 2 THEN 15 ELSE 0 END END) as match_score
        FROM student_profiles
        GROUP BY state, district, preferred_language, engagement_level
        HAVING COUNT(*) >= 5 AND COUNT(*) <= 25
        ORDER BY match_score DESC LIMIT 5
        """
        
        cohorts = db_conn.execute_query(cohort_query, {
            "student_id": student_id,
            "language": student['preferred_language'],
            "state": student['state'] or "",
            "engagement": student['engagement_level'],
            "skill_level": float(student['avg_skill_level'] or 0)
        })
        
        recommendations = [{
            "rank": idx + 1,
            "cohort_id": f"COHORT_{c['state']}_{c['preferred_language']}_{c['engagement_level']}".replace(" ", "_"),
            "cohort_name": f"{c['state']} - {c['preferred_language']} - {c['engagement_level']} Engagement",
            "match_score": float(c['match_score']),
            "cohort_size": c['cohort_size'],
            "avg_skill_level": float(c['avg_skill_level']),
            "language": c['preferred_language'],
            "region": f"{c['district']}, {c['state']}",
            "engagement_level": c['engagement_level'],
            "age_range": f"{c['min_age']}-{c['max_age']}",
            "recommended_start_date": (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d")
        } for idx, c in enumerate(cohorts)]
        
        result = {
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
        
        self.cache.set_cohort_recommendations(student_id, result, ttl=FileCache.TTL_LONG)
        return result


# ============================================================================
# RESUME BUILDER WITH CACHING
# ============================================================================

class ResumeBuilder:
    """Resume generation with caching"""
    
    def __init__(self, file_cache: FileCache):
        self.cache = file_cache
    
    def generate_resume(self, student_id: int) -> Dict:
        """Generate resume with caching"""
        
        cached = self.cache.get_resume(student_id)
        if cached:
            logger.info(f"Cache HIT: resume_{student_id}")
            return cached
        
        logger.info(f"Cache MISS: resume_{student_id}")
        
        # Get student data
        query = """
        SELECT s.student_id, s.display_name, s.email, s.age, s.grade, s.preferred_language,
               s.total_points, s.current_level, sch.school_name, sch.district, sch.state
        FROM postgres_apac.base_data.students s
        LEFT JOIN postgres_apac.base_data.schools sch ON s.school_id = sch.school_id
        WHERE s.student_id = :student_id
        """
        results = db_conn.execute_query(query, {"student_id": student_id})
        if not results:
            raise ValueError(f"Student {student_id} not found")
        
        data = results[0]
        
        # Skills
        skills_query = """
        SELECT sk.skill_name, sc.category_name, ss.proficiency_level, ss.proficiency_label, ss.certified
        FROM postgres_apac.base_data.student_skills ss
        JOIN postgres_apac.base_data.skills sk ON ss.skill_id = sk.skill_id
        JOIN postgres_apac.base_data.skill_categories sc ON sk.category_id = sc.category_id
        WHERE ss.student_id = :student_id AND ss.proficiency_level >= 2 ORDER BY ss.proficiency_level DESC
        """
        skills = db_conn.execute_query(skills_query, {"student_id": student_id})
        
        # Achievements
        ach_query = """
        SELECT a.achievement_name, a.category, a.badge_color, sa.earned_at
        FROM postgres_apac.base_data.student_achievements sa
        JOIN postgres_apac.base_data.achievements a ON sa.achievement_id = a.achievement_id
        WHERE sa.student_id = :student_id ORDER BY sa.earned_at DESC
        """
        achievements = db_conn.execute_query(ach_query, {"student_id": student_id})
        
        # Modules completed
        modules_query = """
        SELECT lm.module_name, lm.category, sp.completed_at
        FROM postgres_apac.base_data.student_progress sp
        JOIN postgres_apac.base_data.learning_modules lm ON sp.module_id = lm.module_id
        WHERE sp.student_id = :student_id AND sp.status = 'completed' ORDER BY sp.completed_at DESC
        """
        modules = db_conn.execute_query(modules_query, {"student_id": student_id})
        
        # Format skills by category
        skills_by_category = {}
        for s in skills:
            cat = s['category_name']
            if cat not in skills_by_category:
                skills_by_category[cat] = []
            skills_by_category[cat].append({
                "name": s['skill_name'],
                "proficiency": s['proficiency_label'],
                "certified": s['certified']
            })
        
        skill_list = ', '.join([s['skill_name'] for s in skills[:3]]) if skills else "various skills"
        summary = f"Motivated young professional with demonstrated competency in {skill_list}. Completed comprehensive training through Magic Bus program, earning {len(achievements)} achievements."
        
        result = {
            "student_id": student_id,
            "personal_info": {
                "full_name": data['display_name'],
                "email": data['email'],
                "location": f"{data['district']}, {data['state']}",
                "age": data['age'],
                "preferred_language": data['preferred_language']
            },
            "professional_summary": summary,
            "skills": [{"category": cat, "skills": sk} for cat, sk in skills_by_category.items()],
            "education": [{
                "institution": data['school_name'] or "Magic Bus Training Program",
                "level": f"Grade {data['grade']}" if data['grade'] else "Vocational Training",
                "location": f"{data['district']}, {data['state']}",
                "achievements": f"Level: {data['current_level']}, Points: {data['total_points']}"
            }],
            "certifications": [f"{m['module_name']} - {m['category']}" for m in modules[:10]],
            "achievements": [{"title": a['achievement_name'], "category": a['category'], "badge": a['badge_color'],
                            "date": str(a['earned_at']).split('T')[0] if a['earned_at'] else None} for a in achievements[:15]],
            "training_modules_completed": len(modules),
            "generated_at": datetime.utcnow().isoformat()
        }
        
        self.cache.set_resume(student_id, result, ttl=FileCache.TTL_EXTENDED)
        return result


# ============================================================================
# INITIALIZE MANAGERS
# ============================================================================

student_manager = StudentManager(cache)
dropout_predictor = DropoutPredictor(cache)
career_matcher = CareerMatcher(cache)
content_personalizer = ContentPersonalizer(cache)
cohort_recommender = CohortRecommender(cache)
resume_builder = ResumeBuilder(cache)


# ============================================================================
# FASTAPI APPLICATION
# ============================================================================

app = FastAPI(
    title="Magic Bus Recommendation Engine",
    description="AI-Powered recommendation system with file-based caching",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================================
# HEALTH & INFO ENDPOINTS
# ============================================================================

@app.get("/")
async def root():
    return {
        "service": "Magic Bus Recommendation Engine",
        "version": "1.0.0",
        "status": "operational",
        "cache_backend": "file",
        "timestamp": datetime.utcnow().isoformat()
    }


@app.get("/health")
async def health_check():
    try:
        test_query = "SELECT 1 as test"
        db_conn.execute_query(test_query)
        return {
            "status": "healthy",
            "database": "connected",
            "cache": cache.get_stats(),
            "timestamp": datetime.utcnow().isoformat()
        }
    except Exception as e:
        return JSONResponse(status_code=503, content={"status": "unhealthy", "error": str(e)})


# ============================================================================
# CACHE MANAGEMENT ENDPOINTS
# ============================================================================

@app.get("/api/cache/stats")
async def get_cache_stats():
    return {"stats": cache.get_stats(), "timestamp": datetime.utcnow().isoformat()}


@app.post("/api/cache/clear")
async def clear_cache():
    cache.clear()
    return {"success": True, "message": "Cache cleared", "timestamp": datetime.utcnow().isoformat()}


@app.post("/api/cache/invalidate/student/{student_id}")
async def invalidate_student_cache(student_id: int):
    count = cache.invalidate_student(student_id)
    return {"success": True, "student_id": student_id, "keys_invalidated": count}


@app.post("/api/cache/invalidate/students")
async def invalidate_students_list():
    count = cache.invalidate_students_list()
    return {"success": True, "keys_invalidated": count}


# ============================================================================
# STUDENT ENDPOINTS
# ============================================================================

@app.get("/api/students")
async def list_students(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: Optional[str] = None,
    school_id: Optional[int] = None,
    grade: Optional[int] = None,
    search: Optional[str] = None,
    sort_by: Optional[str] = "student_id",
    sort_order: Optional[str] = "asc"
):
    try:
        result = student_manager.list_students(page, page_size, status, school_id, grade, search, sort_by, sort_order)
        return JSONResponse(content=result)
    except Exception as e:
        logger.error(f"Error listing students: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/students/{student_id}/details")
async def get_student_details(student_id: int):
    try:
        result = student_manager.get_student_details(student_id)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/students/{student_id}/screening")
async def get_student_screening(student_id: int):
    try:
        result = student_manager.get_student_screening(student_id)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/students/statistics")
async def get_statistics():
    try:
        result = student_manager.get_statistics()
        return JSONResponse(content=result)
    except Exception as e:
        logger.error(f"Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/schools")
async def get_schools(state: Optional[str] = None, district: Optional[str] = None, is_active: Optional[bool] = True):
    try:
        result = student_manager.get_schools(state, district, is_active)
        return JSONResponse(content=result)
    except Exception as e:
        logger.error(f"Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# RECOMMENDATION ENDPOINTS
# ============================================================================

@app.get("/api/dropout-risk/{student_id}")
async def predict_dropout_risk(student_id: int):
    try:
        result = dropout_predictor.predict_dropout_risk(student_id)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/career-match/{student_id}")
async def match_careers(student_id: int, top_n: int = Query(5, ge=1, le=20)):
    try:
        result = career_matcher.match_careers(student_id, top_n)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/content-recommend/{student_id}")
async def recommend_content(student_id: int, limit: int = Query(10, ge=1, le=50)):
    try:
        result = content_personalizer.recommend_content(student_id, limit)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/cohort-recommend/{student_id}")
async def recommend_cohort(student_id: int):
    try:
        result = cohort_recommender.find_optimal_cohort(student_id)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/resume/{student_id}")
async def generate_resume(student_id: int):
    try:
        result = resume_builder.generate_resume(student_id)
        return JSONResponse(content=result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/student/{student_id}/complete-profile")
async def get_complete_profile(student_id: int):
    """Get complete recommendation profile"""
    try:
        results = {"student_id": student_id, "generated_at": datetime.utcnow().isoformat()}
        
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
        logger.error(f"Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# RUN SERVER
# ============================================================================

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
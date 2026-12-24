"""
Public job application endpoints
"""

from fastapi import APIRouter, HTTPException, Depends, status
from typing import Optional
from pydantic import BaseModel

from job_application_db import JobApplicationDatabase
from auth_endpoints import get_current_user

# Initialize job application database
job_application_db = JobApplicationDatabase()

# Create router
application_router = APIRouter(prefix="/applications", tags=["Job Applications"])

class JobApplicationRequest(BaseModel):
    job_id: str
    cover_letter: Optional[str] = None

@application_router.post("/apply")
async def apply_for_job(
    application_request: JobApplicationRequest,
    current_user: dict = Depends(get_current_user)
):
    """Apply for a job"""
    try:
        user_id = current_user["user_id"]
        application_id = await job_application_db.apply_for_job(
            application_request.job_id,
            user_id,
            application_request.cover_letter
        )
        
        return {
            "message": "Application submitted successfully",
            "application_id": application_id
        }
        
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to submit application: {str(e)}"
        )
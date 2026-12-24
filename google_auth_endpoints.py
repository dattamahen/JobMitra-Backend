import logging

logger = logging.getLogger(__name__)

import asyncio
import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from auth_schemas import UserResponse
from response_helpers import build_user_response
from google_auth import GoogleAuthService
from auth_db import create_user, get_user_by_email, update_user_profile
from datetime import datetime
from config import settings

router = APIRouter()
google_auth = GoogleAuthService()


async def _fire_failure_email(email: str, name: str, reason: str) -> None:
    try:
        from email_service import email_service
        await asyncio.to_thread(email_service.send_auth_failure_email, email, name, "google", reason)
    except Exception as ex:
        logger.warning("Could not send failure notification: %s", ex)


async def _fire_new_user_emails(first_name: str, last_name: str, email: str) -> None:
    """Send welcome + admin notification for a newly created Google user."""
    from email_service import email_service
    user_name = f"{first_name} {last_name}"
    results = await asyncio.gather(
        asyncio.to_thread(email_service.send_welcome_email, email, user_name),
        asyncio.to_thread(email_service.send_new_user_admin_notification, first_name, last_name, email, "Google", "candidate"),
        return_exceptions=True,
    )
    for i, r in enumerate(results):
        if isinstance(r, Exception):
            logger.error("new_user email task %d failed: %s", i, r)


class GoogleSignInRequest(BaseModel):
    credential: str

class GoogleSignInResponse(BaseModel):
    access_token: str
    token_type: str
    user: UserResponse

@router.post("/google-signin", response_model=GoogleSignInResponse)
async def google_signin(request: GoogleSignInRequest):
    """Handle Google Sign-In"""
    google_user_info = None
    try:
        google_user_info = google_auth.verify_google_token(request.credential)
        if not google_user_info:
            _fire_failure_email('unknown', '', 'Invalid Google token')
            raise HTTPException(status_code=400, detail="Invalid Google token")

        existing_user = await get_user_by_email(google_user_info['email'])

        if existing_user:
            await update_user_profile(existing_user['user_id'], {
                'first_name': google_user_info['first_name'],
                'last_name': google_user_info['last_name'],
                'last_active': datetime.utcnow(),
                'google_id': google_user_info['google_id'],
                'profile_picture': google_user_info.get('picture', ''),
                'is_verified': google_user_info.get('email_verified', False)
            })
            user = existing_user
        else:
            user = await create_user({
                'email': google_user_info['email'],
                'first_name': google_user_info['first_name'],
                'last_name': google_user_info['last_name'],
                'user_type': 'candidate',
                'google_id': google_user_info['google_id'],
                'profile_picture': google_user_info.get('picture', ''),
                'is_verified': google_user_info.get('email_verified', False)
            })
            await _fire_new_user_emails(
                google_user_info['first_name'],
                google_user_info['last_name'],
                google_user_info['email']
            )

        jwt_token = google_auth.create_jwt_token({
            'user_id': user['user_id'],
            'email': user['email']
        })

        return GoogleSignInResponse(
            access_token=jwt_token,
            token_type="bearer",
            user=build_user_response(user)
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Google sign-in error: %s", e, exc_info=True)
        email = (google_user_info or {}).get('email', 'unknown')
        name = f"{(google_user_info or {}).get('first_name', '')} {(google_user_info or {}).get('last_name', '')}".strip()
        await _fire_failure_email(email, name, str(e))
        raise HTTPException(status_code=500, detail="Authentication failed")


class GoogleSignInCodeRequest(BaseModel):
    code: str
    redirect_uri: str

@router.post("/google-signin-code", response_model=GoogleSignInResponse)
async def google_signin_code(request: GoogleSignInCodeRequest):
    """Exchange Android OAuth authorization code for tokens and sign in"""
    google_user_info = None
    try:
        async with httpx.AsyncClient() as client:
            token_response = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": request.code,
                    "client_id": settings.GOOGLE_ANDROID_CLIENT_ID,
                    "redirect_uri": request.redirect_uri,
                    "grant_type": "authorization_code",
                }
            )
            if token_response.status_code != 200:
                logger.error("Token exchange failed: %s", token_response.text)
                raise HTTPException(status_code=400, detail="Failed to exchange authorization code")

            token_data = token_response.json()
            id_token_str = token_data.get("id_token")
            if not id_token_str:
                raise HTTPException(status_code=400, detail="No ID token in response")

        google_user_info = google_auth.verify_google_token(id_token_str)
        if not google_user_info:
            raise HTTPException(status_code=400, detail="Invalid Google token")

        existing_user = await get_user_by_email(google_user_info['email'])
        if existing_user:
            await update_user_profile(existing_user['user_id'], {
                'first_name': google_user_info['first_name'],
                'last_name': google_user_info['last_name'],
                'last_active': datetime.utcnow(),
                'google_id': google_user_info['google_id'],
                'profile_picture': google_user_info.get('picture', ''),
                'is_verified': google_user_info.get('email_verified', False)
            })
            user = existing_user
        else:
            user = await create_user({
                'email': google_user_info['email'],
                'first_name': google_user_info['first_name'],
                'last_name': google_user_info['last_name'],
                'user_type': 'candidate',
                'google_id': google_user_info['google_id'],
                'profile_picture': google_user_info.get('picture', ''),
                'is_verified': google_user_info.get('email_verified', False)
            })
            await _fire_new_user_emails(
                google_user_info['first_name'],
                google_user_info['last_name'],
                google_user_info['email']
            )

        jwt_token = google_auth.create_jwt_token({'user_id': user['user_id'], 'email': user['email']})

        return GoogleSignInResponse(
            access_token=jwt_token,
            token_type="bearer",
            user=build_user_response(user)
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Google sign-in code exchange error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Authentication failed")

"""
Interview Prompts Endpoints
Uses file-based prompt_manager with strict JSON output enforcement.
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import List, Optional
from multi_llm_service import MultiLLMService
from prompt_manager import prompt_manager
from api_contracts import InterviewQuestionResponse
from auth_endpoints import get_current_user
from credits_endpoints import _check_and_deduct
from db import db
from activity_tracker import log_user_activity
import logging
import json
import re
import uuid
from datetime import datetime

router = APIRouter()
logger = logging.getLogger(__name__)
llm_service = MultiLLMService()


class UserProfileRequest(BaseModel):
	role: str
	experience_years: int
	skills: List[str]
	user_id: Optional[str] = None
	ai_provider: Optional[str] = "gemini"
	generate_questions: Optional[bool] = True
	interview_type: Optional[str] = "technical"
	job_title: Optional[str] = None
	job_description: Optional[str] = None
	job_skills_required: Optional[List[str]] = None


def _experience_label(years: int) -> str:
	if years <= 1: return "Entry-level (0-1 years) — focus on fundamentals and learning"
	if years <= 4: return "Mid-level (2-4 years) — focus on independent execution and ownership"
	if years <= 8: return "Senior (5-8 years) — focus on leadership, strategy, and cross-functional impact"
	return "Principal/Expert (9+ years) — focus on organizational influence and domain mastery"


def _build_question_prompt(system_prompt: str, user_details: dict, interview_type: str = "technical") -> str:
	"""Build a prompt combining the JSON system prompt with dynamic candidate context."""
	skills = user_details.get("skills", [])
	skills_str = ", ".join(skills) if skills else "General professional skills"
	experience_years = user_details.get("experience_years", 0)

	job_context = ""
	if user_details.get("job_title"):
		job_skills = ", ".join(user_details.get("job_skills_required") or [])
		job_context = f"""

Target Job Context:
- Job Title: {user_details["job_title"]}
- Job Required Skills: {job_skills or "Not specified"}
- Job Description: {str(user_details.get("job_description") or "")[:400]}

Focus questions specifically on the skills and responsibilities of this job."""

	return f"""{system_prompt}

Candidate Profile:
- Role: {user_details.get("role", "Professional")}
- Experience Level: {_experience_label(experience_years)} ({experience_years} years)
- Skills to focus on: {skills_str}
- Interview Type: {interview_type}{job_context}

QUESTION STRUCTURE ENFORCEMENT:
- You MUST follow the Tier 1 / Tier 2 / Tier 3 breakdown defined above — do not skip any tier
- Tier 1 questions must be SHORT and SPECIFIC — single concept, answerable in 1-2 sentences
- Tier 2 questions must be PRACTICAL — require a real example or step-by-step answer
- Tier 3 questions must be STRATEGIC — require thinking beyond day-to-day execution
- Total questions: 17-20. Do NOT generate fewer than 17.

SKILL INTERPRETATION:
- Treat each skill at face value based on its plain English meaning
- 'Event Coordination' = organizing events (logistics, scheduling) — NOT software events
- 'Python' = the programming language — NOT the snake
- If role and skills seem mismatched, trust the SKILLS over the role title

USER EXPERIENCE GOAL:
- Questions should make the candidate feel: 'I need to prepare more for this'
- Mix confidence-building (Tier 1) with challenging (Tier 2) and thought-provoking (Tier 3)
- The overall experience should feel like a real, well-structured interview — not a quiz

STRICT OUTPUT RULES:
- Return ONLY a valid JSON object
- Format: {{"questions": ["question 1", "question 2", ...]}}
- Each question must be a single, concise string
- No markdown, no numbering, no explanations, no extra text
- Start your response with {{ and end with }}"""


def _parse_questions(content: str) -> List[str]:
	"""Parse LLM response into a clean list of question strings."""
	content = content.strip()

	# Strategy 1: Direct JSON parse
	try:
		content_clean = re.sub(r"^```(?:json)?\s*", "", content)
		content_clean = re.sub(r"\s*```$", "", content_clean).strip()
		data = json.loads(content_clean)
		questions = data.get("questions", [])
		if questions and isinstance(questions, list):
			return [q.get("question", str(q)) if isinstance(q, dict) else str(q) for q in questions]
	except (json.JSONDecodeError, AttributeError):
		pass

	# Strategy 2: Extract JSON object from mixed content
	try:
		match = re.search(r"\{[\s\S]*\"questions\"\s*:\s*\[[\s\S]*\][\s\S]*\}", content)
		if match:
			data = json.loads(match.group())
			questions = data.get("questions", [])
			if questions:
				return [q.get("question", str(q)) if isinstance(q, dict) else str(q) for q in questions]
	except (json.JSONDecodeError, AttributeError):
		pass

	# Strategy 3: Parse numbered list (1. Question\n2. Question)
	numbered = re.findall(r"^\s*\d+[\.\)]\s*(.+)", content, re.MULTILINE)
	if len(numbered) >= 3:
		return [q.strip().strip('"').strip("*") for q in numbered]

	# Strategy 4: Split by double newlines for paragraph-style questions
	paragraphs = [p.strip() for p in content.split("\n\n") if p.strip() and "?" in p]
	if len(paragraphs) >= 3:
		return paragraphs

	logger.warning("All parsing strategies failed, returning raw content")
	return [content]


@router.post("/get-interview-prompt")
async def get_interview_prompt(user_profile: UserProfileRequest):
	"""Get smart interview prompt based on user profile and generate questions"""
	try:
		prompt_category = "behavioral_interview_questions" if user_profile.interview_type == "behavioral" else "interview_questions"

		variant = prompt_manager.get_random(
			prompt_category,
			user_id=user_profile.user_id,
		)

		if user_profile.generate_questions:
			user_details = {
				"role": user_profile.role,
				"experience_years": user_profile.experience_years,
				"skills": user_profile.skills,
				"job_title": user_profile.job_title,
				"job_description": user_profile.job_description,
				"job_skills_required": user_profile.job_skills_required,
			}

			final_prompt = _build_question_prompt(
				variant.get("system_prompt", ""),
				user_details,
				user_profile.interview_type,
			)

			ai_response = await llm_service.generate(final_prompt, user_profile.ai_provider or "gemini")
			questions = _parse_questions(ai_response.get("content", ""))

			return InterviewQuestionResponse(
				session_id=str(uuid.uuid4()),
				questions=questions,
				question_count=len(questions),
				provider=ai_response["provider"],
				model=ai_response["model"],
				prompt_variant=variant.get("id", ""),
				prompt_style=variant.get("style"),
			).model_dump()
		else:
			return {
				"prompt": variant.get("system_prompt", ""),
				"prompt_variant": variant.get("id"),
				"style": variant.get("style"),
			}

	except Exception as e:
		logger.error("Error in get_interview_prompt: %s", e)
		raise HTTPException(status_code=500, detail="Failed to get interview prompt")


class StartFromJdRequest(BaseModel):
	job_id: str
	job_source: str  # "jobs" | "internal_jobs"
	job_title: str
	company: Optional[str] = None
	job_description: Optional[str] = None
	job_skills_required: Optional[List[str]] = None
	interview_type: Optional[str] = "technical"


@router.post("/mock-interview/start-from-jd")
async def start_interview_from_jd(
	req: StartFromJdRequest,
	current_user: dict = Depends(get_current_user),
):
	"""Start a JD-aware mock interview session. Credit-gated. Saves session with jd_based=True."""
	user_id = current_user["user_id"]
	try:
		await _check_and_deduct(user_id, "mock_interview")
	except HTTPException:
		raise

	try:
		variant = prompt_manager.get_random("interview_questions", user_id=user_id)
		user_details = {
			"role": current_user.get("current_job_title") or req.job_title,
			"experience_years": int(current_user.get("experience_years") or 0),
			"skills": current_user.get("skills") or [],
			"job_title": req.job_title,
			"job_description": req.job_description,
			"job_skills_required": req.job_skills_required,
		}
		final_prompt = _build_question_prompt(
			variant.get("system_prompt", ""),
			user_details,
			req.interview_type,
		)
		ai_response = await llm_service.generate(final_prompt, "gemini")
		questions = _parse_questions(ai_response.get("content", ""))

		session_id = str(uuid.uuid4())
		session = {
			"session_id": session_id,
			"user_id": user_id,
			"jd_based": True,
			"job_id": req.job_id,
			"job_source": req.job_source,
			"job_title": req.job_title,
			"company": req.company or "",
			"interview_type": req.interview_type,
			"questions": questions,
			"status": "in_progress",
			"created_at": datetime.utcnow(),
		}
		await db.database["mock_interview_sessions"].insert_one(session)

		await log_user_activity(
			user_id, "mock_interview",
			f"Started JD-based mock interview for {req.job_title}",
			{"session_id": session_id, "job_id": req.job_id, "job_source": req.job_source},
		)

		return {
			"session_id": session_id,
			"questions": questions,
			"question_count": len(questions),
			"jd_based": True,
			"job_title": req.job_title,
			"provider": ai_response["provider"],
			"model": ai_response["model"],
		}
	except HTTPException:
		raise
	except Exception as e:
		logger.error("Error in start_interview_from_jd: %s", e)
		raise HTTPException(status_code=500, detail="Failed to start JD-based interview")


@router.get("/interview-prompts")
async def list_interview_prompts():
	"""List all available interview prompt variants"""
	categories = prompt_manager.list_categories()
	result = {}
	for cat in categories:
		result[cat] = prompt_manager.list_variants(cat)
	return {"prompts": result}

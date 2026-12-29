import logging
from fastapi import APIRouter, Depends, HTTPException
from app.middleware.auth import get_current_user
from app.models.schemas import UserCreate, UserUpdate, UserProfile, SkillTeach
from app.services import user_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/users", tags=["Users"])

@router.post("/", response_model=UserProfile, status_code=201)
async def create_profile(payload: UserCreate, user=Depends(get_current_user)):
    existing = await user_service.get_user_profile(user["uid"])
    if existing:
        raise HTTPException(409, "Profile already exists")
    return await user_service.create_user_profile(user["uid"], user.get("email",""), payload)

@router.get("/me", response_model=UserProfile)
async def get_my_profile(user=Depends(get_current_user)):
    prof = await user_service.get_user_profile(user["uid"])
    if not prof:
        raise HTTPException(404, "Profile not found")
    return prof

@router.put("/me", response_model=UserProfile)
async def update_profile(payload: UserUpdate, user=Depends(get_current_user)):
    prof = await user_service.update_user_profile(user["uid"], payload)
    if not prof:
        raise HTTPException(404, "Profile not found")
    return prof

@router.get("/{uid}", response_model=UserProfile)
async def get_profile(uid: str, user=Depends(get_current_user)):
    prof = await user_service.get_user_profile(uid)
    if not prof:
        raise HTTPException(404, "User not found")
    return prof

@router.post("/me/skills/teach", response_model=UserProfile)
async def add_teach(skill: SkillTeach, user=Depends(get_current_user)):
    name = skill.skill.strip()
    if not name:
        raise HTTPException(400, "Skill name cannot be empty")
    return await user_service.add_teach_skill(user["uid"], {"skill": name, "level": skill.level})

@router.delete("/me/skills/teach/{skill_name}", response_model=UserProfile)
async def remove_teach(skill_name: str, user=Depends(get_current_user)):
    return await user_service.remove_teach_skill(user["uid"], skill_name)

@router.post("/me/skills/learn", response_model=UserProfile)
async def add_learn(body: dict, user=Depends(get_current_user)):
    skill = str(body.get("skill", "")).strip()
    if not skill:
        raise HTTPException(400, "Skill name cannot be empty")
    return await user_service.add_learn_skill(user["uid"], skill)

@router.delete("/me/skills/learn/{skill}", response_model=UserProfile)
async def remove_learn(skill: str, user=Depends(get_current_user)):
    return await user_service.remove_learn_skill(user["uid"], skill)

@router.get("/", response_model=list[UserProfile])
async def list_users(
    user=Depends(get_current_user),
    search: str = "",
    limit: int = 100,
    offset: int = 0,
):
    users_list = await user_service.get_all_users(limit=limit, offset=offset)
    if search:
        q = search.lower()
        users_list = [u for u in users_list if
            q in (u.display_name or "").lower() or
            q in (u.college or "").lower() or
            any(q in (s.skill if hasattr(s,"skill") else str(s)).lower() for s in u.skills_teach) or
            any(q in str(s).lower() for s in u.skills_learn)]
    return users_list

@router.get("/feed/activity")
async def get_activity_feed(user=Depends(get_current_user)):
    """Get recent platform activity feed"""
    from app.firebase import get_firestore
    from google.cloud.firestore_v1 import Query
    db = get_firestore()
    results = []
    try:
        snaps = list(db.collection("users").order_by("createdAt", direction=Query.DESCENDING).limit(5).stream())
        for snap in snaps:
            if snap.id == user["uid"]:
                continue
            d = snap.to_dict() or {}
            results.append({"icon": "🎉", "text": f"{d.get('displayName', 'Someone')} joined SkillSwap", "time": ""})
    except Exception as e:
        logger.warning("Failed to load recent users for activity feed: %s", e)
    try:
        snaps = list(db.collection("matches").where("status", "==", "accepted").limit(5).stream())
        uids = set()
        match_pairs = []
        for snap in snaps:
            parts = (snap.to_dict() or {}).get("participants", [])
            if len(parts) >= 2:
                uids.update([parts[0], parts[1]])
                match_pairs.append((parts[0], parts[1]))
        name_map = {}
        if uids:
            refs = [db.collection("users").document(u) for u in uids]
            for doc in db.get_all(refs):
                if doc.exists:
                    name_map[doc.id] = (doc.to_dict() or {}).get("displayName", "Someone")
        for p0, p1 in match_pairs:
            results.append({
                "icon": "🤝",
                "text": f"{name_map.get(p0, 'Someone')} and {name_map.get(p1, 'Someone')} connected",
                "time": "",
            })
    except Exception as e:
        logger.warning("Failed to load recent matches for activity feed: %s", e)
    return results[:8]
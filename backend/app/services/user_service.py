from google.cloud.firestore_v1 import SERVER_TIMESTAMP, ArrayUnion
from app.firebase import get_firestore
from app.models.schemas import UserCreate, UserUpdate, UserProfile, SkillTeach


def _fs():
    return get_firestore()


def _to_profile(uid: str, d: dict) -> UserProfile:
    teach_raw = d.get("skillsTeach", [])
    teach = []
    for s in teach_raw:
        if isinstance(s, dict):
            teach.append(SkillTeach(skill=s.get("skill",""), level=s.get("level","Intermediate")))
        else:
            teach.append(SkillTeach(skill=str(s), level="Intermediate"))
    return UserProfile(
        uid=uid,
        display_name=d.get("displayName",""),
        email=d.get("email",""),
        college=d.get("college",""),
        bio=d.get("bio",""),
        photo_url=d.get("photoURL"),
        skills_teach=teach,
        skills_learn=d.get("skillsLearn",[]),
        rating=d.get("rating",0.0),
        rating_count=d.get("ratingCount",0),
        sessions_count=d.get("sessionsCount",0),
        badges=d.get("badges",[]),
    )


async def create_user_profile(uid: str, email: str, payload: UserCreate) -> UserProfile:
    doc = {
        "displayName": payload.display_name, "email": email,
        "college": payload.college, "bio": payload.bio, "photoURL": None,
        "skillsTeach": [], "skillsLearn": [],
        "rating": 0.0, "ratingCount": 0, "sessionsCount": 0,
        "badges": [], "createdAt": SERVER_TIMESTAMP,
    }
    _fs().collection("users").document(uid).set(doc)
    return _to_profile(uid, doc)


async def get_user_profile(uid: str) -> UserProfile | None:
    snap = _fs().collection("users").document(uid).get()
    if not snap.exists:
        return None
    return _to_profile(uid, snap.to_dict())


async def update_user_profile(uid: str, payload: UserUpdate) -> UserProfile | None:
    ref = _fs().collection("users").document(uid)
    snap = ref.get()
    if not snap.exists:
        return None
    upd = {}
    if payload.display_name is not None: upd["displayName"] = payload.display_name
    if payload.college is not None:      upd["college"] = payload.college
    if payload.bio is not None:          upd["bio"] = payload.bio
    if payload.photo_url is not None:
        # Guard against excessively large base64 strings
        if len(payload.photo_url) <= 200_000:
            upd["photoURL"] = payload.photo_url
    if payload.skills_teach is not None: upd["skillsTeach"] = [s.model_dump() for s in payload.skills_teach]
    if payload.skills_learn is not None: upd["skillsLearn"] = payload.skills_learn
    if upd:
        upd["updatedAt"] = SERVER_TIMESTAMP
        ref.update(upd)
    snap = ref.get()
    return _to_profile(uid, snap.to_dict())


async def add_teach_skill(uid: str, skill: dict) -> UserProfile:
    ref = _fs().collection("users").document(uid)
    snap = ref.get()
    existing = (snap.to_dict() or {}).get("skillsTeach", []) if snap.exists else []
    target_name = skill.get("skill", "").strip().lower()
    # Replace level if skill already exists (case-insensitive), otherwise append
    updated = [
        s for s in existing
        if (s.get("skill", "") if isinstance(s, dict) else str(s)).strip().lower() != target_name
    ]
    updated.append(skill)
    ref.update({"skillsTeach": updated})
    return await get_user_profile(uid)


async def remove_teach_skill(uid: str, skill_name: str) -> UserProfile:
    ref = _fs().collection("users").document(uid)
    snap = ref.get()
    target = skill_name.strip().lower()
    raw = (snap.to_dict() or {}).get("skillsTeach", []) if snap.exists else []
    skills = [
        s for s in raw
        if (s.get("skill", "") if isinstance(s, dict) else str(s)).strip().lower() != target
    ]
    ref.update({"skillsTeach": skills})
    return await get_user_profile(uid)


async def add_learn_skill(uid: str, skill: str) -> UserProfile:
    ref = _fs().collection("users").document(uid)
    snap = ref.get()
    existing = (snap.to_dict() or {}).get("skillsLearn", []) if snap.exists else []
    if skill.strip().lower() not in {str(s).strip().lower() for s in existing}:
        ref.update({"skillsLearn": ArrayUnion([skill.strip()])})
    return await get_user_profile(uid)


async def remove_learn_skill(uid: str, skill: str) -> UserProfile:
    ref = _fs().collection("users").document(uid)
    snap = ref.get()
    target = skill.strip().lower()
    raw = (snap.to_dict() or {}).get("skillsLearn", []) if snap.exists else []
    skills = [s for s in raw if str(s).strip().lower() != target]
    ref.update({"skillsLearn": skills})
    return await get_user_profile(uid)


async def get_all_users(limit: int = 100, offset: int = 0) -> list[UserProfile]:
    safe_limit = max(1, min(limit, 200))
    safe_offset = max(0, offset)
    query = _fs().collection("users").limit(safe_limit)
    if safe_offset:
        query = query.offset(safe_offset)
    return [_to_profile(s.id, s.to_dict() or {}) for s in query.stream()]

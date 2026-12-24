from google.cloud import firestore
from google.cloud.firestore_v1 import SERVER_TIMESTAMP, ArrayUnion, Increment
from app.firebase import get_firestore
from app.models.schemas import ReviewCreate, ReviewOut


def _fs():
    return get_firestore()


BADGE_RULES = [
    {"id": "quick_starter",   "min_sessions": 1},
    {"id": "verified_mentor", "min_sessions": 10},
    {"id": "grand_mentor",    "min_sessions": 20},
    {"id": "legend",          "min_sessions": 50},
]
RATING_BADGE = {"id": "top_rated", "min_rating": 4.8, "min_count": 5}


def _award_badges(profile: dict) -> list[str]:
    earned = set(profile.get("badges", []))
    new_badges = []
    sessions = profile.get("sessionsCount", 0)
    for rule in BADGE_RULES:
        if rule["id"] not in earned and sessions >= rule["min_sessions"]:
            new_badges.append(rule["id"])
    rating = profile.get("rating", 0)
    count  = profile.get("ratingCount", 0)
    if (RATING_BADGE["id"] not in earned
            and rating >= RATING_BADGE["min_rating"]
            and count  >= RATING_BADGE["min_count"]):
        new_badges.append(RATING_BADGE["id"])
    return new_badges


def _update_badges(uid: str):
    ref  = _fs().collection("users").document(uid)
    snap = ref.get()
    if snap.exists:
        new_b = _award_badges(snap.to_dict() or {})
        if new_b:
            ref.update({"badges": ArrayUnion(new_b)})


async def submit_review(uid: str, payload: ReviewCreate) -> ReviewOut:
    db = _fs()

    if payload.to_uid == uid:
        raise ValueError("Cannot review yourself.")

    # Duplicate guard
    existing = (db.collection("reviews")
                .where("sessionId", "==", payload.session_id)
                .where("fromUid", "==", uid)
                .limit(1).stream())
    if any(True for _ in existing):
        raise ValueError("Already reviewed this session.")

    # Participant guard — both reviewer and recipient must be in this session
    sess_ref = db.collection("sessions").document(payload.session_id)
    sess_snap = sess_ref.get()
    if not sess_snap.exists:
        raise PermissionError("Session not found.")
    participants = (sess_snap.to_dict() or {}).get("participants", [])
    if uid not in participants:
        raise PermissionError("Not a participant of this session.")
    if payload.to_uid not in participants:
        raise PermissionError("Recipient is not a participant of this session.")

    rec_ref = db.collection("users").document(payload.to_uid)
    from_ref = db.collection("users").document(uid)
    rev_ref = db.collection("reviews").document()

    @firestore.transactional
    def _commit_review(transaction):
        # All reads first
        s_snap = sess_ref.get(transaction=transaction)
        r_snap = rec_ref.get(transaction=transaction)
        f_snap = from_ref.get(transaction=transaction)

        doc = {
            "fromUid": uid, "toUid": payload.to_uid,
            "sessionId": payload.session_id,
            "rating": payload.rating, "text": payload.text.strip(),
            "createdAt": SERVER_TIMESTAMP,
        }
        transaction.set(rev_ref, doc)

        already_counted = (s_snap.to_dict() or {}).get("sessionCounted", False) if s_snap.exists else True

        if r_snap.exists:
            rd = r_snap.to_dict() or {}
            oc = rd.get("ratingCount", 0)
            nc = oc + 1
            nr = round(((rd.get("rating", 0) * oc) + payload.rating) / nc, 2)
            rec_upd = {"rating": nr, "ratingCount": nc}
            if not already_counted:
                rec_upd["sessionsCount"] = Increment(1)
            transaction.update(rec_ref, rec_upd)

        if f_snap.exists and not already_counted:
            transaction.update(from_ref, {"sessionsCount": Increment(1)})

        if not already_counted:
            transaction.update(sess_ref, {"sessionCounted": True})

        return (f_snap.to_dict() or {}).get("displayName", "") if f_snap.exists else ""

    from_name = _commit_review(db.transaction())

    # Award badges after transaction commits
    _update_badges(payload.to_uid)
    _update_badges(uid)

    return ReviewOut(
        review_id=rev_ref.id,
        from_uid=uid, from_name=from_name,
        to_uid=payload.to_uid,
        session_id=payload.session_id,
        rating=payload.rating, text=payload.text.strip(),
        created_at="just now",
    )


async def get_reviews_for_user(uid: str) -> list[ReviewOut]:
    db = _fs()
    snaps = list(db.collection("reviews")
                 .where("toUid", "==", uid)
                 .order_by("createdAt", direction="DESCENDING")
                 .limit(20).stream())
    from_uids = {(s.to_dict() or {}).get("fromUid") for s in snaps if (s.to_dict() or {}).get("fromUid")}
    name_map = {}
    if from_uids:
        refs = [db.collection("users").document(fuid) for fuid in from_uids]
        for doc in db.get_all(refs):
            if doc.exists:
                name_map[doc.id] = (doc.to_dict() or {}).get("displayName", "")

    results = []
    for snap in snaps:
        d = snap.to_dict() or {}
        ts = d.get("createdAt")
        fuid = d.get("fromUid", "")
        results.append(ReviewOut(
            review_id=snap.id,
            from_uid=fuid, from_name=name_map.get(fuid, ""),
            to_uid=d.get("toUid", ""), session_id=d.get("sessionId", ""),
            rating=d.get("rating", 0), text=d.get("text", ""),
            created_at=ts.isoformat() if hasattr(ts, "isoformat") else (str(ts) if ts else ""),
        ))
    return results

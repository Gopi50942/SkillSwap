import time
from app.firebase import get_rtdb
from app.models.schemas import ChatMessage, MessageOut


def get_chat_id_for(uid1: str, uid2: str) -> str:
    return "__".join(sorted([uid1, uid2]))


def _is_participant(chat_id: str, uid: str, members: dict | None = None) -> bool:
    if isinstance(members, dict) and members:
        return members.get(uid) is True
    parts = chat_id.split("__")
    return len(parts) == 2 and uid in parts


async def send_message(uid: str, payload: ChatMessage) -> MessageOut:
    rdb = get_rtdb()
    members = rdb.reference(f"chats/{payload.chat_id}/members").get()
    if not _is_participant(payload.chat_id, uid, members):
        raise PermissionError("Not a participant of this chat.")

    clean_text = payload.text.strip()
    msg = {
        "senderUid": uid,
        "text": clean_text,
        "timestamp": int(time.time() * 1000),
    }
    msg_ref = rdb.reference(f"chats/{payload.chat_id}/messages").push(msg)
    rdb.reference(f"chats/{payload.chat_id}/meta").update({
        "lastMessage":   clean_text[:60],
        "lastSender":    uid,
        "lastTimestamp": msg["timestamp"],
    })
    # Increment unread count for the other participant
    part_list = list(members.keys()) if isinstance(members, dict) and members else payload.chat_id.split("__")
    other_uid = next((p for p in part_list if p != uid), None)
    if other_uid:
        unread_ref = rdb.reference(f"chats/{payload.chat_id}/unread/{other_uid}")
        current = unread_ref.get() or 0
        unread_ref.set(current + 1)

    return MessageOut(
        msg_id=msg_ref.key,
        sender_uid=uid,
        text=clean_text,
        timestamp=msg["timestamp"],
    )


async def get_messages(uid: str, chat_id: str, limit: int = 50) -> list[MessageOut]:
    rdb = get_rtdb()
    members = rdb.reference(f"chats/{chat_id}/members").get()
    if not _is_participant(chat_id, uid, members):
        raise PermissionError("Not a participant of this chat.")

    snap = (rdb.reference(f"chats/{chat_id}/messages")
            .order_by_child("timestamp")
            .limit_to_last(limit)
            .get())
    if not snap:
        return []
    results = [
        MessageOut(
            msg_id=k,
            sender_uid=v.get("senderUid", ""),
            text=v.get("text", ""),
            timestamp=v.get("timestamp", 0),
        )
        for k, v in snap.items()
    ]
    results.sort(key=lambda m: m.timestamp)
    return results


async def create_chat(uid1: str, uid2: str, name1: str, name2: str):
    rdb = get_rtdb()
    chat_id = get_chat_id_for(uid1, uid2)
    ref = rdb.reference(f"chats/{chat_id}")
    if not ref.get():
        ref.set({
            "members": {
                uid1: True,
                uid2: True,
            },
            "names": {
                uid1: name1,
                uid2: name2,
            },
            "meta": {
                "lastMessage": "",
                "lastSender": "",
                "lastTimestamp": int(time.time() * 1000),
            },
            "typing": {
                uid1: False,
                uid2: False,
            },
            "unread": {
                uid1: 0,
                uid2: 0,
            },
        })
    # Keep per-user chat index in sync (avoids full RTDB scans)
    rdb.reference(f"userChats/{uid1}/{chat_id}").set(True)
    rdb.reference(f"userChats/{uid2}/{chat_id}").set(True)
    return chat_id


def _format_chat_row(chat_id: str, chat: dict, uid: str):
    members = chat.get("members", {})
    if not isinstance(members, dict) or uid not in members:
        return None
    other_uid = next((k for k in members if k != uid), None)
    if not other_uid:
        return None
    names = chat.get("names", {})
    meta = chat.get("meta", {})
    unread = chat.get("unread", {})
    return {
        "chat_id": chat_id,
        "partner_uid": other_uid,
        "partner_name": names.get(other_uid, "User"),
        "last_message": meta.get("lastMessage", ""),
        "last_sender": meta.get("lastSender", ""),
        "last_time": meta.get("lastTimestamp", 0),
        "unread": unread.get(uid, 0),
        "partner_unread": unread.get(other_uid, 0),
    }


async def get_user_chats(uid: str):
    rdb = get_rtdb()
    result = []

    # Fast path: use userChats/{uid} index
    index = rdb.reference(f"userChats/{uid}").get()
    if isinstance(index, dict) and index:
        for chat_id in index.keys():
            chat = rdb.reference(f"chats/{chat_id}").get()
            if not isinstance(chat, dict):
                continue
            row = _format_chat_row(chat_id, chat, uid)
            if row:
                result.append(row)
        result.sort(key=lambda x: x["last_time"], reverse=True)
        return result

    # Fallback for legacy chats created before userChats index: scan once & backfill
    chats = rdb.reference("chats").get()
    if not chats or not isinstance(chats, dict):
        return []

    backfill = {}
    for chat_id, chat in chats.items():
        if not isinstance(chat, dict):
            continue
        row = _format_chat_row(chat_id, chat, uid)
        if row:
            result.append(row)
            backfill[chat_id] = True

    if backfill:
        rdb.reference(f"userChats/{uid}").update(backfill)

    result.sort(key=lambda x: x["last_time"], reverse=True)
    return result


async def mark_read(chat_id: str, uid: str):
    rdb = get_rtdb()
    members = rdb.reference(f"chats/{chat_id}/members").get()
    if not _is_participant(chat_id, uid, members):
        raise PermissionError("Not a participant of this chat.")
    rdb.reference(f"chats/{chat_id}/unread/{uid}").set(0)
    return True

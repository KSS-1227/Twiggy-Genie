import asyncio
import hashlib
from uuid import UUID, uuid4

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.types import Answer, Chat
from app.agent.workflow import Turn
from app.api.events import emit, frame, queued, reserve, response, sink
from app.models import Conversation, Message
from app.services.identity import DB, Bearer, Current

router = APIRouter(prefix="/api", tags=["Genie"])


async def owned(db, uid, cid):
    row = await db.scalar(
        sa.select(Conversation).where(
            Conversation.id == cid, Conversation.user_id == uid
        )
    )
    if row is None:
        raise HTTPException(404)
    return row


async def lock(db, uid):
    if not await db.scalar(
        sa.select(
            sa.func.pg_try_advisory_xact_lock(sa.cast(uid.int % (2**63), sa.BigInteger))
        )
    ):
        raise HTTPException(409, headers={"Retry-After": "1"})


async def create(db, uid):
    row = Conversation(user_id=uid, state={})
    db.add(row)
    await db.flush()
    return row


def info(row):
    return {
        "conversation_id": row.id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


@router.post("/conversations", status_code=201)
async def new(user: Current, db: DB):
    async with db.begin():
        return info(await create(db, user.user_id))


@router.get("/conversations")
async def conversations(user: Current, db: DB, offset: int = Query(0, ge=0)):
    rows = await db.scalars(
        sa.select(Conversation)
        .where(Conversation.user_id == user.user_id)
        .order_by(Conversation.updated_at.desc(), Conversation.id)
        .offset(offset)
        .limit(50)
    )
    return [info(r) for r in rows]


@router.get("/conversations/{conversation_id}/messages")
async def messages(
    conversation_id: UUID, user: Current, db: DB, offset: int = Query(0, ge=0)
):
    await owned(db, user.user_id, conversation_id)
    rows = await db.scalars(
        sa.select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc(), Message.id)
        .offset(offset)
        .limit(50)
    )
    return [
        {
            "role": r.role,
            "content": r.content,
            "created_at": r.created_at,
            "reply": (r.tool_metadata or {}).get("answer")
            if r.role == "assistant"
            else None,
        }
        for r in reversed(rows.all())
    ]


@router.delete("/conversations/{conversation_id}", status_code=204)
async def remove(conversation_id: UUID, user: Current, db: DB):
    async with db.begin():
        await lock(db, user.user_id)
        row = await owned(db, user.user_id, conversation_id)
        await db.execute(
            sa.delete(Message).where(Message.conversation_id == conversation_id)
        )
        await db.delete(row)
    return Response(status_code=204)


@router.post("/chat")
async def chat(
    payload: Chat, request: Request, user: Current, token: Bearer, db: DB
) -> Answer:
    uid = user.user_id
    arrived = request.state.received_at
    key = hashlib.sha256(f"{uid}:{payload.client_message_id}".encode()).hexdigest()
    async with db.begin():
        await lock(db, uid)
        row = (
            await owned(db, uid, payload.conversation_id)
            if payload.conversation_id
            else None
        )
        prior = await db.scalar(
            sa.select(Message.tool_metadata)
            .join(Conversation)
            .where(
                Conversation.user_id == uid,
                Message.role == "assistant",
                Message.tool_metadata["key"].astext == key,
            )
        )
        if prior:
            answer = Answer.model_validate(prior["answer"])
            if row and answer.conversation_id != row.id:
                raise HTTPException(409)
            return answer
        # An early FK insert holds a key-share lock against the MCP cart owner.
        if row is None:
            row = Conversation(id=uuid4(), user_id=uid, state={})
            db.add(row)
        emit("conversation_started", {"conversation_id": str(row.id)})
        return await Turn(request, row, user, token, key, payload, db, arrived).run()


@router.post("/chat/stream")
async def stream_chat(
    payload: Chat, request: Request, user: Current, token: Bearer, db: DB
):
    release = reserve(request.app, user.user_id)
    queue = asyncio.Queue()
    seq = 0

    def publish(kind, data):
        nonlocal seq
        seq += 1
        queue.put_nowait(frame(f"{payload.client_message_id}:{seq}", kind, data))

    async def produce():
        context = sink.set(publish)
        try:
            async with AsyncSession(
                request.app.state.engine, expire_on_commit=False
            ) as session:
                answer = await chat(payload, request, user, token, session)
            data = answer.model_dump(mode="json")
            if seq == 0:
                publish(
                    "conversation_started",
                    {"conversation_id": str(answer.conversation_id)},
                )
            for field, event in [
                ("recommendations", "recommendations"),
                ("cart", "cart_updated"),
                ("order_preview", "order_preview"),
                ("clarification", "clarification"),
            ]:
                if data.get(field):
                    publish(event, data[field])
            if answer.response_type == "ORDER_PLACED":
                publish("order_created", data["order_status"])
            publish("text_delta", {"text": answer.message})
            publish("completed", data)
        except Exception:  # noqa: BLE001 - keep internal errors out of stream
            publish(
                "error",
                {
                    "message": "Could not complete the request. Retry with the same message ID."
                },
            )
        finally:
            sink.reset(context)
            queue.put_nowait(None)
            release()

    # Finish a started transaction even when the HTTP reader disconnects.
    task = asyncio.create_task(produce())
    tasks = request.app.state.stream_tasks
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return response(queued(queue))

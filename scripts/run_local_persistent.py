"""Local persistent session runner proof using SQLite + aiosqlite DatabaseSessionService."""

from __future__ import annotations

import argparse
import asyncio
import logging
from pathlib import Path

from dotenv import load_dotenv
from google.adk.events import Event, EventActions
from google.adk.memory import InMemoryMemoryService
from google.adk.runners import Runner
from google.adk.sessions import DatabaseSessionService
from google.genai import types

from app.agent import app, root_agent

DEFAULT_DB_URL = "sqlite+aiosqlite:///family_planner_sessions.db"
DEFAULT_USER_ID = "local_parent"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("run_local_persistent")


async def run_persistent_session_demo(
    db_url: str = DEFAULT_DB_URL,
    user_id: str = DEFAULT_USER_ID,
    session_id: str = "demo-persistent-session",
    prompt: str | None = None,
    use_in_memory_bank: bool = False,
) -> None:
    """Demonstrate durable SQLite session persistence across service restarts."""
    load_dotenv()

    logger.info("Opening DatabaseSessionService Step 1 with url=%s", db_url)
    service_one = DatabaseSessionService(db_url=db_url)
    try:
        existing = await service_one.get_session(
            app_name=app.name,
            user_id=user_id,
            session_id=session_id,
        )
        if existing is None:
            session = await service_one.create_session(
                app_name=app.name,
                user_id=user_id,
                session_id=session_id,
                state={
                    "user:home_hub": "Alexandria, VA",
                    "user:max_drive_minutes": 45,
                },
            )
            logger.info("Created new persistent session id=%s", session.id)
        else:
            session = existing
            logger.info(
                "Resumed existing persistent session id=%s with %d prior event(s)",
                session.id,
                len(session.events),
            )

        if prompt:
            memory_service = InMemoryMemoryService() if use_in_memory_bank else None
            runner = Runner(
                app=app,
                session_service=service_one,
                memory_service=memory_service,
            )
            user_message = types.Content(
                role="user",
                parts=[types.Part.from_text(text=prompt)],
            )
            reply_chunks: list[str] = []
            async for event in runner.run_async(
                user_id=user_id,
                session_id=session.id,
                new_message=user_message,
            ):
                if event.content and event.content.parts:
                    for part in event.content.parts:
                        if part.text and not part.thought:
                            reply_chunks.append(part.text)
            await runner.close()
            logger.info(
                "Completed live agent turn (%d text chunk(s)): %s",
                len(reply_chunks),
                " ".join(reply_chunks)[:240],
            )
        else:
            # Deterministic local persistence proof (works even offline without model calls).
            synthetic_event = Event(
                author=root_agent.name,
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part.from_text(
                            text="Saved Alexandria, VA hub and 45-minute drive limit."
                        )
                    ],
                ),
                actions=EventActions(
                    state_delta={"last_verified_mode": "sqlite_aiosqlite_persistent"}
                ),
            )
            await service_one.append_event(session=session, event=synthetic_event)
            logger.info("Appended durable checkpoint event to SQLite session store.")
    finally:
        await service_one.close()

    # Re-open a fresh DatabaseSessionService instance to prove disk durability.
    logger.info("Re-opening fresh DatabaseSessionService Step 2 to verify persistence")
    service_two = DatabaseSessionService(db_url=db_url)
    try:
        reloaded = await service_two.get_session(
            app_name=app.name,
            user_id=user_id,
            session_id=session_id,
        )
        if reloaded is None:
            raise RuntimeError(f"Expected persisted session '{session_id}' on reload.")

        db_file = db_url.removeprefix("sqlite+aiosqlite:///")
        logger.info(
            "Verified persistent session '%s' (db_exists=%s, events=%d, state=%s)",
            reloaded.id,
            Path(db_file).exists(),
            len(reloaded.events),
            dict(reloaded.state),
        )
    finally:
        await service_two.close()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run local SQLite-backed persistent session proof for family-activity-planner."
    )
    parser.add_argument(
        "--db-url",
        default=DEFAULT_DB_URL,
        help=f"Async SQLAlchemy database URL (default: {DEFAULT_DB_URL}).",
    )
    parser.add_argument(
        "--session-id",
        default="demo-persistent-session",
        help="Session ID to create or resume across restarts.",
    )
    parser.add_argument(
        "--prompt",
        default=None,
        help="Optional live user prompt to run through Runner + DatabaseSessionService.",
    )
    parser.add_argument(
        "--with-memory-bank",
        action="store_true",
        help="Attach InMemoryMemoryService to exercise PreloadMemoryTool + add_session_to_memory.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    cli_args = _parse_args()
    asyncio.run(
        run_persistent_session_demo(
            db_url=cli_args.db_url,
            session_id=cli_args.session_id,
            prompt=cli_args.prompt,
            use_in_memory_bank=cli_args.with_memory_bank,
        )
    )

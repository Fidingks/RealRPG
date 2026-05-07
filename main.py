import asyncio
import time

import function as func
from wechat_ilink import ensure_login, iter_incoming_messages


async def process_message(message: dict):
    try:
        uid = message["sender_id"]
        user_msg = message["text"]
        print(f"Sender: {uid} Content: {user_msg} Time: {time.time()}")

        if user_msg.startswith("#"):
            await func.write_work_log(uid, user_msg, message.get("create_time_ms"))
        else:
            await func.private_chat(user_msg, uid)
    except Exception as e:
        print(f"发生错误：{e}")


async def receive_message():
    await ensure_login(force_refresh=False)
    async for message in iter_incoming_messages():
        await process_message(message)


asyncio.run(receive_message())

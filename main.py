import asyncio
import websockets
import json
import time
import re
import function as func
async def process_message(message_str):
    try:
        # 字段
        message = json.loads(message_str)
        uid = message["data"][0]["StrTalker"]
        msg_type = message["data"][0]["Type"]
        isSelf = message["data"][0]["IsSender"]
        self_id = message["wxid"] 
        user_msg =  message["data"][0]["StrContent"]
        send_by_me = message["data"][0]["IsSender"] == "1"
         # 0 1文字 2 3图片 34语音 47表情包 43视频 49转发
        Type = message["data"][0]["Type"]
        # Status = message["data"][0]["Status"]
        # room message
        if "Sender" in  message["data"][0]:
            room_id = message["data"][0]["StrTalker"]
            sender = message["data"][0]["Sender"]
            if not send_by_me  and (user_msg.startswith("@A 机器人") or user_msg.startswith("@AAA就牛牛嘛") or user_msg.startswith("@a阿毛") or user_msg.startswith("@阿毛")):
                await func.room_chat(user_msg, uid, room_id)
        # private message
        else:
            
            if Type == "1":
                print(f"Sender: {uid} Content: {user_msg} Time: {time.time()}")
                if uid == "wxid_6uj28bul7xqc22" or "wxid_x4l6rvpn4kd129" :
                    
                    if isSelf == "0":
                        if user_msg.startswith("#"):
                                await func.write_work_log(message)
                        elif not send_by_me:
                                await func.private_chat(user_msg, uid)
                elif not send_by_me:
                    await func.private_chat(user_msg, uid)

   
    except Exception as e:  # 捕获所有异常
            print(f"发生错误：{e}")
    except:
        print("Error")
        pass


async def receive_message():
    # 调试模式：模拟消息
    # test_message = {
    #     "data": [{
    #         "StrTalker": "wxid_6uj28bul7xqc22",  # 发送者ID
    #         "Type": "1",  # 消息类型：1为文字消息
    #         "IsSender": "0",  # 不是自己发送的
    #         "StrContent": "你是谁",  # 消息内容
    #         "CreateTime": "1717171717"
    #     }],
    #     "wxid": "wxid_6uj28bul7xqc22"  # 接收者ID
    # }
    
    # # 将消息转换为JSON字符串
    # message_str = json.dumps(test_message)
    # print(f"测试消息: {message_str}")
    # await process_message(message_str)
    

    url = "ws://127.0.0.1:8080/ws/generalMsg"  # WebSocket 服务器的URL
    async with websockets.connect(url) as websocket:
        while True:
            message = await websocket.recv()  # 接收消息
            #print(f"Received message: {message}")
            await process_message(message)
            
            

# 运行异步任务
asyncio.get_event_loop().run_until_complete(receive_message())
# asyncio.run(receive_message())

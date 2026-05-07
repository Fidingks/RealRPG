import requests
from datetime import timedelta, datetime 
import base64
import os
import asyncio
import websockets
import json
import re
from life import Life
import time
import aiohttp
import ssl 


def require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


# config info and prompt
messages=[
            {
                "role": "system",
                "content": "you are a helpful assistant"
            },    
        ]
API_KEY = require_env("REALRPG_API_KEY")
BASE_URL = os.getenv("REALRPG_BASE_URL", "https://api.deepseek.com")
context_timeout = 60 * 60 * 10  # 上下文超时时间
scheduler_timeout = 60 * 60 * 1  # 定时任务调度间隔
context_max_length = 7  # 上下文最大长度 算上机器人的回复
MODEL = os.getenv("REALRPG_MODEL", "deepseek-chat")

# 发送消息函数
async def send_txt_msg(wxid, content, atlist=None):
    url = "http://127.0.0.1:8080/api/sendtxtmsg"
    payload = {
        "wxid": wxid,
        "content": content,
        "atlist": atlist if atlist else []
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(url, json=payload) as response:
            if response.status == 200:
                return await response.json()
            else:
                return {"error": response.status, "message": await response.text()}
            

async def send_txt_msg2(wxid, content, atlist=None):
    url = "https://musitool.site/api/sendtxtmsg"
    payload = {
        "wxid": wxid,
        "content": content,
        "atlist": atlist if atlist else []
    }
    
    # 使用简化的SSL配置
    connector = aiohttp.TCPConnector(
        verify_ssl=False,
        force_close=True,
        enable_cleanup_closed=True
    )
    
    async with aiohttp.ClientSession(connector=connector) as session:
        async with session.post(url, json=payload) as response:
            if response.status == 1000:
                return await response.json()
            else:
                return {"error": response.status, "message": await response.text()}
           
def read_last_lines(filename, num_lines):
    with open(filename, 'r', encoding='utf-8') as file:
        lines = file.readlines()
        return lines[-num_lines:]
    
# 记录工作信息并回复
async def write_work_log(message):
    wxid = message["data"][0]["StrTalker"]
    content = message["data"][0]["StrContent"]
    life = Life()
    if wxid == "wxid_6uj28bul7xqc22":
        life = Life()
    elif wxid == "wxid_o0egznhpo9j022":
        life = Life(db_path="Data/life_lyy.db")
    
    if content == "#删除":
        await life.delete_latest_entry()
        await send_txt_msg(wxid, "ok")
    else:    
        timestamp = message["data"][0]["CreateTime"]
        print(len(content))
        if len(content) <= 1000:
            # 去掉开头的#
            content = content[1:]
            
            # 尝试解析类型、内容和时长
            parts = content.split(" ")
            
            # 检查至少有类型、内容和时长三个部分
            if len(parts) < 3 or not parts[-1].isdigit():
                await send_txt_msg(wxid, "格式错误：需要包含时长字段！\n正确格式：#类型 内容 时长\n例如：#运动 跑步 30")
                return
            
            type_ = parts[0]
            duration = int(parts[-1])
            # 内容是中间所有部分（不包括类型和时长）
            content = " ".join(parts[1:-1])
            
            # 调用插入函数
            await life.insert_life_entry(type_, content, duration)
            
            last_ten_lines = await life.get_latest_entries()
            print(last_ten_lines)
            today = int(time.time()) + 100
            yesterday = int(today - 60*60*36)
            history = ''
            for i in range(0, 9):
                line = last_ten_lines[9 - i]
                if line[1] < today and line[1] > yesterday:
                    date_time = datetime.fromtimestamp(line[1]).strftime("%m.%d ")
                    # 包含时长在输出中
                    duration_str = f" [{line[6]}分钟]" if len(line) > 4 else ""
                    record = str(line[0]) + f". {date_time}" + f"{line[2]} " + f"{line[3]}{duration_str}\n"
                    history += record
            
            # 在确认消息中显示时长
            history += f"最新一条：{type_} + {content} + {duration}分钟"
            await send_txt_msg(wxid, f"已成功记入\n最近记录\n{history}")

def add_context(role, old_msg, new_msg):
    # print("正在拼接上下文")
    # 使用切片操作创建old_msg的浅拷贝
    new_context = old_msg[:]
    new_context.append({"role": role, "content": new_msg})
    last_update_time = time.time()
        
    if len(new_context) > context_max_length:
        new_context.pop(1)
    return new_context

async def room_chat(msg, from_wxid, room_wxid):
    with open('room.json', 'r',encoding="utf-8") as file:
        room_info = json.load(file)
    # print(f"{from_wxid}在群聊{room_wxid}中@了你")
    msg = msg.split("\u2005")[-1]
    if room_wxid not in room_info:
        room_info[room_wxid] = {"created_time":time.time()}
    # else:
    if from_wxid not in room_info[room_wxid]:
        room_info[room_wxid][from_wxid]={'last_interaction':time.time(),'context':add_context("user",messages,msg)}

    elif from_wxid in room_info[room_wxid] and time.time() - room_info[room_wxid][from_wxid]["last_interaction"]<= context_timeout:
        room_info[room_wxid][from_wxid]={'last_interaction':time.time(),'context':add_context("user",room_info[room_wxid][from_wxid]["context"],msg)}

    else:
        room_info[room_wxid][from_wxid] = {"last_interaction":time.time(),"context":add_context("user",messages,msg)}
        
    reply_from_bot = await fetch_open_ai_reply(MODEL,room_info[room_wxid][from_wxid]["context"],API_KEY,BASE_URL)
    room_info[room_wxid][from_wxid] = {"last_interaction":time.time(),"context":add_context("assistant",room_info[room_wxid][from_wxid]["context"],reply_from_bot)}
    with open('room.json', 'w',encoding="utf-8") as file:
        json.dump(room_info, file,ensure_ascii=False, indent=4)  
    await send_txt_msg(wxid=room_wxid, content= reply_from_bot, atlist=None)     

async def private_chat(msg, uid):
    with open('data/user.json','r',encoding="utf-8") as file:
            user_info = json.load(file)
    if uid not in user_info:
        # print("用户第一次请求")
        user_info[uid]={'last_interaction':time.time(),'context':add_context("user", messages, msg)}
    elif uid in user_info and time.time() - user_info[uid]['last_interaction'] <= context_timeout:
        # print("私信用户未超时请求")
        user_info[uid]={'context':add_context("user",user_info[uid]['context'],msg)}
    else:
        # print("私信请求超过上下文保存时间")
        user_info[uid]={'last_interaction':time.time(),'context':add_context("user", messages,msg)} 
    # if (uid == "wxid_6uj28bul7xqc22"):
    #     reply_from_bot = await fetch_open_ai_reply("jjmfc",user_info[uid]['context'],API_KEY,BASE_URL)
    # else:
    reply_from_bot = await fetch_open_ai_reply(MODEL,user_info[uid]['context'],API_KEY,BASE_URL)
    user_info[uid]={"last_interaction":time.time(),"context":add_context("assistant",user_info[uid]["context"],reply_from_bot)}
    with open('data/user.json', 'w',encoding="utf-8") as file:
        json.dump(user_info, file,ensure_ascii=False, indent=4)
    await send_txt_msg(wxid=uid, content= reply_from_bot, atlist=None)

# private message response
async def fetch_open_ai_reply(model,user_msg,key,base_url):
    url = base_url + '/chat/completions'
    #print(f"正在连接到: {url}")
    payload = json.dumps({
        "model":model,
        "messages":user_msg,
        "stream": False
    })
    headers = {
        'Accept': 'application/json',
        'Authorization': f"Bearer {key}",
        'Content-Type': 'application/json'
    }
    
    try:
        # 设置连接器选项，简化SSL配置
        connector = aiohttp.TCPConnector(
            verify_ssl=False,  # 禁用SSL验证
            force_close=True,  # 强制关闭连接
            enable_cleanup_closed=True  # 清理关闭的连接
        )
        
        timeout = aiohttp.ClientTimeout(total=90)  # 设置30秒超时
        
        async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
            #print("正在发送请求...")
            async with session.post(url, headers=headers, json=json.loads(payload), proxy=None) as response:
                #print(f"服务器响应状态: {response.status}")
                if response.status == 200:
                    data = await response.json()
                    return data["choices"][0]["message"]["content"]
                else:
                    error_text = await response.text()
                    print(f"API请求失败: {response.status} - {error_text}")
                    return f"抱歉，服务暂时不可用 (错误码: {response.status})"
                    
    except aiohttp.ClientConnectorError as e:
        print(f"连接错误: {str(e)}")
        return "抱歉，无法连接到服务器，请检查网络连接"
    except asyncio.TimeoutError:
        print("请求超时")
        return "抱歉，请求超时，请稍后再试"
    except Exception as e:
        print(f"发生未知错误: {str(e)}")
        return "抱歉，服务出现异常，请稍后再试"
    


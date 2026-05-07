import aiohttp
import asyncio
async def test_connection():
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get("https://www.baidu.com") as response:
                if response.status == 200:
                    print("111")
                else:
                    print("000")
    except Exception as e:
        print(f"fail {str(e)}")

asyncio.run(test_connection())
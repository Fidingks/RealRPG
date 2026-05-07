import asyncio

from wechat_ilink import ensure_login


async def main():
    await ensure_login(force_refresh=True)


if __name__ == "__main__":
    asyncio.run(main())

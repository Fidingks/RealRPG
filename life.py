import asyncio
import aiosqlite
import time
from datetime import datetime, timedelta
import logging
import aiofiles
import re

class Life:
    def __init__(self, db_path='Data/life_fdx.db'):
        self.db_path = db_path

    async def create_table(self):
        """创建life表"""
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute('''
                CREATE TABLE IF NOT EXISTS life (
                    id INTEGER PRIMARY KEY, 
                    add_time INTEGER,
                    type TEXT,
                    content TEXT,
                    media TEXT DEFAULT NULL,
                    status INTEGER DEFAULT 1
                );
            ''')
            await conn.commit()


    async def execute_query(self, query, params=()):
        """执行查询操作"""
        async with aiosqlite.connect(self.db_path) as conn:
            async with conn.execute(query, params) as cursor:
                rows = await cursor.fetchall()
        return rows

    async def execute_commit(self, query, params=()):
        """执行带提交的操作"""
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute(query, params)
            await conn.commit()

    async def insert_life_entry(self, type_: str, content: str, duration: int = 30):
        """插入一条记录"""
        try:
            timestamp = int(time.time())
            await self.execute_commit('''
                INSERT INTO life (type, content, add_time, duration) VALUES (?, ?, ?, ?)
            ''', (type_, content, timestamp, duration))
        except Exception as e:
            print(e)

    async def query_all_data(self):
        """查询所有记录"""
        rows = await self.execute_query('SELECT * FROM life')
        print(rows)
        return rows

    async def display_all_data(self):
        """展示所有记录"""
        rows = await self.query_all_data()
        for row in rows:
            print(row)

    async def get_latest_entries(self):
        """返回最近的十条记录，按时间排序"""
        try:
            query = '''
                SELECT * FROM life
                ORDER BY add_time DESC
                LIMIT 10
            '''
            rows = await self.execute_query(query)
            print(rows)
            return rows
        except Exception as e:
            print(e)
            return False
        
    async def delete_latest_entry(self):
        """删除最近的一条记录"""
        try:
            # 查询最新的一条记录
            query = '''
                SELECT id FROM life
                ORDER BY add_time DESC
                LIMIT 1
            '''
            rows = await self.execute_query(query)
            
            if rows:
                # 获取最新记录的 ID
                latest_entry_id = rows[0][0]
                
                # 删除该记录
                await self.execute_commit('''
                    DELETE FROM life WHERE id = ?
                ''', (latest_entry_id,))
                
                print(f"Deleted latest entry with id {latest_entry_id}.")
         
        except Exception as e:
            print(e)

    
    async def query_today_data(self, timestamp):
        """查询指定时间戳当天的所有数据"""
        # 将时间戳转换为datetime对象
        dt = datetime.fromtimestamp(timestamp)
        
        # 获取当天的起始时间和结束时间
        start_of_day = datetime(dt.year, dt.month, dt.day)
        end_of_day = start_of_day + timedelta(days=1)

        # 将日期转换为时间戳，用于SQL查询
        start_timestamp = int(start_of_day.timestamp())
        end_timestamp = int(end_of_day.timestamp())

        # 查询数据库
        async with aiosqlite.connect(self.db_path) as conn:
            cursor = await conn.execute('''
                SELECT * FROM life 
                WHERE add_time BETWEEN ? AND ?
            ''', (start_timestamp, end_timestamp))

            # 获取查询结果
            rows = await cursor.fetchall()

        # 将结果返回，通常是一个列表
        return rows

# lif = Life()
# a = asyncio.run(lif.get_latest_entries())
# print(a[0][1])
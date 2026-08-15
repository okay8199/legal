import os 
import sys 
import asyncio
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.agents.workflow import workflow

async def test():
    rs=await workflow.run('劳务合同')
    print(rs['response'])

asyncio.run(test())
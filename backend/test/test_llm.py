import os 
import sys 
import asyncio
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))


from app.llm.model_client import get_llm

async def test_deepseek():
    llm=get_llm()
    rs=await llm.ainvoke('hello world')
    content = rs.content if hasattr(rs, 'content') else str(rs)
    # Windows console GBK 编码下输出 emoji 会报错
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    print(content)

asyncio.run(test_deepseek())
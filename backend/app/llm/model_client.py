from langchain_openai import ChatOpenAI
from app.config import settings

_llm = None

# 每个 provider 绑定自己的 base_url + 默认模型，切换 provider 时地址和模型一起换
PROVIDER_CONFIG = {
    'deepseek': {
        'base_url': 'https://api.deepseek.com/v1',
        'model': 'deepseek-chat',
    },
    'zhipu': {
        'base_url': 'https://open.bigmodel.cn/api/paas/v4/',
        'model': 'glm-4-flash',
    },
    'openai': {
        'base_url': None,   # None = 使用 OpenAI 官方默认地址
        'model': 'gpt-4o',
    },
}

def get_llm():
    global _llm
    if _llm is None:
        _llm = _init_llm()
    return _llm

def _init_llm():
    cfg = PROVIDER_CONFIG.get(settings.LLM_PROVIDER)
    if cfg is None:
        raise ValueError(f"不支持这个服务商：{settings.LLM_PROVIDER}")

    # 模型名：优先用显式配置的 LLM_MODEL，未设置则回落到该 provider 的默认模型
    model = settings.LLM_MODEL or cfg['model']

    kwargs = {
        'model': model,
        'openai_api_key': settings.LLM_API_KEY,
        'temperature': settings.LLM_TEMPERATURE,
        'max_tokens': settings.LLM_MAX_TOKENS,
    }
    # 仅在 provider 显式指定了 base_url 时才传入，避免 None 覆盖默认地址
    if cfg.get('base_url'):
        kwargs['openai_api_base'] = cfg['base_url']

    return ChatOpenAI(**kwargs)


class LLMClient:
    def __init__(self):
        self.llm = get_llm()

    async def generate(self, prompt: str) -> str:
        resp = await self.llm.ainvoke(prompt)
        return resp.content

    async def stream(self, prompt: str):
        # 必须是真正的异步生成器（astream + yield）：写成 `async for` 而不 yield 的话，
        # 调用方拿到的只是一个协程对象，流式输出根本用不了
        async for chunk in self.llm.astream(prompt):
            yield chunk.content

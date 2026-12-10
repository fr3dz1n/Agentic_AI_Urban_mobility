"""test_llm.py: Minimal 1-call smoke test for your Cloud .env configuration."""
from llm_config import get_crew_llm, get_max_rpm

llm = get_crew_llm(temperature=0.1)
print(
    f"{type(llm).__name__} | model={llm.model} | base_url={getattr(llm, 'base_url', None)} | max_rpm={get_max_rpm()}"
)
print("Reply:", llm.call("Reply with OK"))

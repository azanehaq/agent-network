"""The language model behind the Writer: mock (default) or real (Google Gemini).

Only `run.py demo` can use the real one. Attacks, the guarantor demo and tests always use mock.
"""
import os

from google import genai

from .verifier import facts

DEFAULT_MODEL = "gemini-3.5-flash-lite"
TIMEOUT_SECONDS = 60
INSTRUCTIONS = """You write short, accurate sales reports for a manager.
Use only the facts you are given. Never calculate, round, change or add a number."""


class WriterFailed(Exception):
    """The LLM could not be used. The message is safe to show: it never contains the key."""


class MockLLM:
    mode = "mock LLM"

    def write(self, totals, problems=None):
        return "Sales report (all revenue in PKR)\n\n" + fact_lines(totals)


class GeminiLLM:
    def __init__(self, api_key, model):
        self.mode = f"real LLM ({model})"
        self.api_key, self.model = api_key, model
        self.client = genai.Client(api_key=api_key)

    def write(self, totals, problems=None):
        try:
            answer = self.client.interactions.create(
                model=self.model, system_instruction=INSTRUCTIONS,
                input=prompt(totals, problems), store=False, timeout=TIMEOUT_SECONDS)
        except Exception as error:  # the SDK has many error types, and all mean "no report"
            reason = str(error).replace(self.api_key, "[key hidden]")[:200]
            raise WriterFailed(f"Gemini call failed, {type(error).__name__}: {reason}") from None
        return answer.output_text or ""


def fact_lines(totals):
    return "\n".join(f"- {label}: {value}" for label, value in facts(totals).items())


def prompt(totals, problems):
    text = ("Write a sales report. All revenue is in PKR.\n"
            "First a title without any number. Then copy every line below exactly as it is, one per "
            "line. Then add two sentences of plain-language summary that contain no digits.\n\n"
            + fact_lines(totals))
    if problems:
        text += "\n\nYour last draft was rejected. Fix these problems: " + "; ".join(problems)
    return text


def setting(name, default=""):
    return os.environ.get(name, "").strip() or default


def configured_mode():
    """What the normal demo would use, for people to read. It never contains the key."""
    mode = setting("LLM_MODE", "mock").lower()
    if mode == "mock":
        return MockLLM.mode
    if mode != "real":
        return "an invalid LLM_MODE setting"
    model = setting("GEMINI_MODEL", DEFAULT_MODEL)
    return f"real LLM ({model})" if setting("GEMINI_API_KEY") else "real LLM, but no key is set"


def get_llm():
    """Read the mode from .env. Never fall back to mock silently: say what is wrong instead."""
    mode = setting("LLM_MODE", "mock").lower()
    if mode == "mock":
        return MockLLM()
    if mode != "real":
        raise WriterFailed(f"LLM_MODE is '{mode}', it must be 'mock' or 'real'.")
    api_key = setting("GEMINI_API_KEY")
    if not api_key:
        raise WriterFailed("LLM_MODE is 'real' but GEMINI_API_KEY is empty. "
                           "Put your key in the .env file, or set LLM_MODE=mock.")
    return GeminiLLM(api_key, setting("GEMINI_MODEL", DEFAULT_MODEL))

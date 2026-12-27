"""Who writes the report text. Mock is the default; a real provider arrives in Phase C."""
from .verifier import facts


class MockWriter:
    mode = "mock"

    def write(self, totals):
        lines = [f"- {label}: {value}" for label, value in facts(totals).items()]
        return "Sales report (all revenue in PKR)\n\n" + "\n".join(lines)


def get_writer():
    return MockWriter()

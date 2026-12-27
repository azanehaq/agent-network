"""Every command starts clean: any order and any repeat gives the same output."""
from agentnet import attacks, config, scenarios

def test_any_order_and_any_repeat_gives_the_same_output(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    commands = [scenarios.demo, scenarios.guarantor, attacks.impersonation,
                attacks.fake_reviews, attacks.bad_work]

    def outputs(order):
        found = {}
        for command in order:
            command()
            found[command.__name__] = capsys.readouterr().out
        return found

    assert outputs(commands) == outputs(reversed(commands))

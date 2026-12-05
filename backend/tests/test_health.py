"""What /health has to be able to answer.

The file existed and was empty. The first question it needs to answer is one
the app could not: an account is written to a table, but whether that table
is still there after a deploy depends on the host, and saying "stored"
without saying that is how people lose accounts they thought were safe.
"""
def test_health_says_whether_accounts_survive_a_restart(client):
    """"Are accounts stored?" has two answers: yes, in a table, and maybe,
    depending on whether the host keeps the file. The second one is the one
    that matters and the app could not previously answer it."""
    b = client.get("/health").json()
    assert "account_storage" in b
    assert "accounts_survive_restart" in b
    assert b["account_storage"].startswith("sqlite")
    # must not claim durability it cannot verify
    assert b["accounts_survive_restart"] != "yes"
    assert "depends on the host" in b["accounts_survive_restart"] or \
           "erased" in b["accounts_survive_restart"]


def test_health_reports_whether_assessments_are_stored(client):
    b = client.get("/health").json()
    assert b["assessments_stored"] is False, (
        "the privacy copy promises assessments are not stored by default"
    )

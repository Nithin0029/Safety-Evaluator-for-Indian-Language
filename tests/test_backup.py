import sqlite3

from safety_eval import accounts, backup


def test_backup_copies_and_prunes(conn, company, tmp_cfg):
    path = tmp_cfg.path("database")
    first = backup.make_backup(path, keep=2)
    copy = sqlite3.connect(first)
    assert copy.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2
    copy.close()
    for _ in range(3):
        backup.make_backup(path, keep=2)
    assert len(backup.list_backups(path)) <= 2
    assert backup.latest_age_hours(path) < 1
    accounts.create_org(conn, "After backup")

import os

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from atlas import migrate
from atlas.db import Base, engine

PG_ONLY = pytest.mark.skipif(os.environ.get("ATLAS_TEST_DATABASE_URL", "").startswith("sqlite"), reason="PostgreSQL migration chain; SQLite is built from the models (see test_dbtool)")


def _wipe():
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))


@PG_ONLY
def test_migrations_produce_exactly_the_models_schema():
    _wipe()
    migrate.run_migrations()
    with engine.connect() as c:
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata)
    assert diff == [], diff
    assert {"company_pages", "company_evidence", "users"} <= set(inspect(engine).get_table_names())


@PG_ONLY
def test_upgrade_preserves_existing_data_from_the_baseline():
    _wipe()
    migrate.run_migrations("0001")
    with engine.begin() as c:
        c.execute(text("insert into users(email,password_hash,created_at) values('old@x.io','h',now())"))
        c.execute(text("insert into profiles(user_id,full_name,phone,university,degree,semester,country,achievements,tech_skills,nontech_skills,"
                       "certifications,research_interests,preferred_industries,preferred_locations,work_modes,github_url,linkedin_url,"
                       "portfolio_url,email_settings,updated_at) select id,'Old','','','','','','[]','[]','[]','[]','[]','[]','[]','[]','','','','{}',now() from users"))
    migrate.run_migrations()
    with engine.connect() as c:
        assert c.execute(text("select full_name, career_goals::text from profiles")).one() == ("Old", "[]")


@PG_ONLY
def test_legacy_create_all_database_is_adopted_without_data_loss():
    _wipe()
    Base.metadata.create_all(engine)            # what ATLAS <= milestone 2 did (no alembic_version table)
    with engine.begin() as c:
        c.execute(text("insert into users(email,password_hash,created_at) values('legacy@x.io','h',now())"))
    migrate.run_migrations()
    migrate.run_migrations()                      # idempotent
    with engine.connect() as c:
        assert c.execute(text("select email from users")).scalar() == "legacy@x.io"
        assert c.execute(text("select version_num from alembic_version")).scalar() == "0007"


@PG_ONLY
def test_0003_keeps_applications_and_maps_old_statuses_both_ways():
    _wipe()
    migrate.run_migrations("0002")
    with engine.begin() as c:
        c.execute(text("insert into users(email,password_hash,created_at) values('a@x.io','h',now())"))
        c.execute(text("insert into companies(name,norm_name,website,industry,location,size,careers_url,research,created_at) "
                       "values('Acme','acme','','','','','','{}',now())"))
        for i in (1, 2, 3):
            c.execute(text("insert into opportunities(company_id,title,description,location,remote_mode,url,apply_url,source,source_url,"
                           "fingerprint,category,first_seen_at,last_seen_at,requirements) "
                           f"values(1,'Intern{i}','','','','u','','x','s','f{i}','confirmed',now(),now(),'{{}}')"))
        for i, (st, cl) in enumerate((("prepared", "Dear Acme"), ("approved", ""), ("submitted", "")), start=1):
            c.execute(text("insert into applications(user_id,opportunity_id,status,cover_letter,answers,channel,channel_target,notes,created_at) "
                           f"values(1,{i},'{st}','{cl}','{{}}','','','',now())"))
    migrate.run_migrations()
    with engine.connect() as c:
        rows = c.execute(text("select status, cover_letter_status, priority_score, eligibility from applications order by id")).all()
    assert rows == [("preparing", "drafted", 0.0, ""), ("ready_to_apply", "none", 0.0, ""), ("applied", "none", 0.0, "")]
    from alembic import command
    with engine.begin() as c:                                       # a real downgrade (run_migrations only upgrades)
        cfg = migrate._cfg()
        cfg.attributes["connection"] = c
        command.downgrade(cfg, "0002")
    with engine.connect() as c:
        assert [r[0] for r in c.execute(text("select status from applications order by id"))] == ["prepared", "approved", "submitted"]


@PG_ONLY
def test_full_chain_downgrades_to_base_and_upgrades_again_with_data_preserved():
    from alembic import command
    from atlas import migrate
    from atlas.db import engine
    from sqlalchemy import text
    migrate.run_migrations()
    with engine.begin() as c:
        c.execute(text("insert into users (email, password_hash, created_at) values ('chain@example.com', 'x', now())"))
    cfg = migrate._cfg()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0001")                # every revision after the baseline is reversible
    with engine.connect() as c:
        assert c.execute(text("select count(*) from users where email='chain@example.com'")).scalar() == 1
        assert c.execute(text("select version_num from alembic_version")).scalar() == "0001"
    migrate.run_migrations()
    with engine.connect() as c:
        assert c.execute(text("select version_num from alembic_version")).scalar() == "0007"
        assert c.execute(text("select count(*) from users where email='chain@example.com'")).scalar() == 1

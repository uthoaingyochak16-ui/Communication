-- OFFLINE partitioning for a database that is still SMALL (under ~50 million
-- rows per table). It copies each table in one transaction, needs twice the
-- disk and stops the app for the whole copy, so it REFUSES to run on bigger
-- tables. For hundreds of millions / billions of rows follow SCALING-2B.md
-- (online, batched migration with a different partition key).
--
--   psql "$DATABASE_URL" -v parts=16 -f scripts/partition_big_tables.sql
--
-- Each table keeps the same name, columns, primary key and indexes; the
-- application does not change. Foreign keys to a partitioned table are
-- supported because every primary key contains the partition key (id).

\set ON_ERROR_STOP on
\if :{?parts} \else \set parts 16 \endif

SELECT GREATEST(
  (SELECT reltuples FROM pg_class WHERE relname = 'customers'),
  (SELECT reltuples FROM pg_class WHERE relname = 'registrations'),
  (SELECT reltuples FROM pg_class WHERE relname = 'tasks')) > 50000000 AS too_big \gset
\if :too_big
  \echo 'Refusing: a table has more than 50 million rows. Use the online plan in SCALING-2B.md.'
  \quit
\endif

BEGIN;

-- ── customers (hash on id) ───────────────────────────────────────────────
ALTER TABLE customers RENAME TO customers_old;
CREATE TABLE customers (LIKE customers_old INCLUDING DEFAULTS INCLUDING CONSTRAINTS)
  PARTITION BY HASH (id);
SELECT format('CREATE TABLE customers_p%s PARTITION OF customers FOR VALUES WITH (MODULUS %s, REMAINDER %s);', i, :parts, i)
FROM generate_series(0, :parts - 1) i \gexec
INSERT INTO customers SELECT * FROM customers_old;
ALTER TABLE customers ADD PRIMARY KEY (id);

-- ── registrations (hash on id) ──────────────────────────────────────────
ALTER TABLE registrations RENAME TO registrations_old;
CREATE TABLE registrations (LIKE registrations_old INCLUDING DEFAULTS INCLUDING CONSTRAINTS)
  PARTITION BY HASH (id);
SELECT format('CREATE TABLE registrations_p%s PARTITION OF registrations FOR VALUES WITH (MODULUS %s, REMAINDER %s);', i, :parts, i)
FROM generate_series(0, :parts - 1) i \gexec
INSERT INTO registrations SELECT * FROM registrations_old;
ALTER TABLE registrations ADD PRIMARY KEY (id);

-- ── tasks (hash on id) ───────────────────────────────────────────────────
ALTER TABLE tasks RENAME TO tasks_old;
CREATE TABLE tasks (LIKE tasks_old INCLUDING DEFAULTS INCLUDING CONSTRAINTS)
  PARTITION BY HASH (id);
SELECT format('CREATE TABLE tasks_p%s PARTITION OF tasks FOR VALUES WITH (MODULUS %s, REMAINDER %s);', i, :parts, i)
FROM generate_series(0, :parts - 1) i \gexec
INSERT INTO tasks SELECT * FROM tasks_old;
ALTER TABLE tasks ADD PRIMARY KEY (id);

COMMIT;

-- After COMMIT: re-run `alembic upgrade head` (creates every index again on
-- the partitioned tables — IF NOT EXISTS), move the id sequences with
--   ALTER SEQUENCE tasks_id_seq OWNED BY tasks.id;  (same for registrations)
-- re-create the foreign keys that pointed at the *_old tables, ANALYZE, and
-- drop customers_old / registrations_old / tasks_old when all checks pass.
-- Note: registrations.reg_id stays unique per partition only; the app
-- generates unique IDs, so this is safe.

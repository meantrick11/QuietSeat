\set ON_ERROR_STOP on
BEGIN;
\ir 01_schema.sql
\ir 02_constraints.sql
COMMIT;

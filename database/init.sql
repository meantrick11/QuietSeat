\set ON_ERROR_STOP on
BEGIN;
\ir 01_schema.sql
\ir 02_constraints.sql
\ir 05_functions.sql
\ir 04_views.sql
\ir 06_triggers.sql
COMMIT;
